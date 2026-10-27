import asyncio
import json
import math
from datetime import datetime, timezone
from sqlalchemy import delete, select
from app.core.config import get_settings
from app.core.logging import log_event
from app.integrations.ai import ProviderError
from app.shared.applications.models import ApplicationCV, JobApplication
from app.shared.auth.models import User
from app.modules.cv_workspace.collection.profile import CVProfile, extract_profile
from app.modules.cv_workspace.collection.worker import PROFILE_ERRORS
from app.modules.jobs.models import Job
from app.modules.cv_workspace.screening.analysis import EMAIL, SENSITIVE, extract_contact, score_cv
from app.modules.cv_workspace.screening.embeddings import EmbeddingError
from app.modules.cv_workspace.screening.models import (
    CVVectorDocument,
    CVVectorChunk,
    SemanticSearch,
    SemanticMatch,
    ScoringBatch,
    ScoringItem,
)
from app.modules.cv_workspace.screening.service import ACTIVE, ELIGIBLE, current_matches, match_read


class ScreeningStopped(Exception):
    pass


def source_chunks(cv):
    sources = []
    for section in cv.sections or []:
        text = "\n".join(line for line in section["text"].splitlines() if not SENSITIVE.search(line))
        sources.append((section["location"], EMAIL.sub("[contact omitted]", text)))
    for key in ["skills", "education", "experience", "projects", "certifications"]:
        value = (cv.profile or {}).get(key)
        if isinstance(value, list):
            value = "; ".join(fact.get("value", "") for fact in value if isinstance(fact, dict))
        if isinstance(value, str) and value.strip():
            value = "\n".join(line for line in value.splitlines() if not SENSITIVE.search(line))
            sources.append(("Summary: " + key, EMAIL.sub("[contact omitted]", value)))
    if sum(len(text) for _, text in sources) > 80000:
        raise ValueError("CV exceeds the 80,000-character semantic indexing limit")
    chunks = []
    for location, text in sources:
        for start in range(0, len(text), 900):
            part = text[start : start + 1000].strip()
            if len(part) >= 15:
                chunks.append({"location": location[:150], "text": part})
    if not chunks or len(chunks) > 96:
        raise ValueError("CV has no searchable content or exceeds the 96-chunk indexing limit")
    return chunks


def coverage(db, document_id, vectors, requirements, threshold):
    if db.bind.dialect.name == "postgresql":
        expressions = [
            (1 - CVVectorChunk.embedding.cosine_distance(vector)).label("s" + str(index))
            for index, vector in enumerate(vectors)
        ]
        rows = db.execute(
            select(CVVectorChunk.location, CVVectorChunk.text, *expressions).where(
                CVVectorChunk.document_id == document_id
            )
        ).all()
    else:
        rows = []
        for chunk in db.scalars(select(CVVectorChunk).where(CVVectorChunk.document_id == document_id)):
            norm = math.sqrt(sum(value * value for value in chunk.embedding))
            scores = [
                sum(a * b for a, b in zip(chunk.embedding, vector))
                / max(norm * math.sqrt(sum(value * value for value in vector)), 1e-12)
                for vector in vectors
            ]
            rows.append((chunk.location, chunk.text, *scores))
    if not rows:
        raise ValueError("CV vector index is empty")
    results = []
    for index, requirement in enumerate(requirements):
        row = max(rows, key=lambda value: value[index + 2])
        score = round(max(0, min(1, float(row[index + 2]))), 4)
        results.append(
            {
                "requirement": requirement,
                "similarity": score,
                "possible_match": score >= threshold,
                "location": row[0],
                "quote": row[1][:1000],
            }
        )
    return round(sum(row["similarity"] for row in results) / len(results), 4), results


class ScreeningWorker:
    def __init__(self, sessions, embeddings, providers, settings=None):
        self.sessions, self.embeddings, self.providers = sessions, embeddings, providers
        self.settings = settings or get_settings()

    def recover(self):
        with self.sessions() as db:
            for search in db.scalars(select(SemanticSearch).where(SemanticSearch.status == "running")):
                db.scalar(select(Job.id).where(Job.id == search.job_id).with_for_update())
                db.refresh(search, with_for_update=True)
                if search.status != "running":
                    continue
                search.status = "queued"
                for item in db.scalars(
                    select(SemanticMatch).where(SemanticMatch.search_id == search.id, SemanticMatch.status == "running")
                ):
                    item.status = "queued"
            for batch in db.scalars(select(ScoringBatch).where(ScoringBatch.status == "running")):
                db.scalar(select(Job.id).where(Job.id == batch.job_id).with_for_update())
                db.refresh(batch, with_for_update=True)
                if batch.status != "running":
                    continue
                batch.status = "queued"
                for item in db.scalars(
                    select(ScoringItem).where(ScoringItem.batch_id == batch.id, ScoringItem.status == "running")
                ):
                    item.status = "failed" if item.attempts >= batch.max_attempts else "queued"
                    item.error_message = (
                        "Worker stopped at the attempt limit; retry this CV" if item.status == "failed" else None
                    )
            db.commit()

    def check(self, kind, run_id, item_id=None):
        with self.sessions() as db:
            run = db.get(SemanticSearch if kind == "search" else ScoringBatch, run_id)
            job = db.get(Job, run.job_id) if run else None
            if (
                not run
                or run.status not in ACTIVE
                or not job
                or job.current_version != run.job_version
                or job.approved_version != job.current_version
            ):
                raise ScreeningStopped()
            if item_id:
                item = db.get(SemanticMatch if kind == "search" else ScoringItem, item_id)
                cv = db.get(ApplicationCV, item.cv_id) if item else None
                if not item or item.status != "running" or not cv or cv.screening_revision != item.cv_revision:
                    raise ScreeningStopped()
            if kind == "score":
                current = current_matches(db, job, [item.cv_id]).get(item.cv_id) if item_id else None
                if item_id and (
                    not current
                    or not match_read(current[0], current[1], current[2], job)["eligible"]
                    or (item.match_snapshot.get("match_id") and str(current[0].id) != item.match_snapshot["match_id"])
                ):
                    raise ScreeningStopped()

    async def monitored(self, kind, run_id, item_id, awaitable):
        task = asyncio.create_task(awaitable)
        try:
            while not task.done():
                await asyncio.wait({task}, timeout=0.5)
                await asyncio.to_thread(self.check, kind, run_id, item_id)
            return await task
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def claim_search(self):
        with self.sessions() as db:
            row = db.execute(
                select(SemanticSearch.id, SemanticSearch.job_id)
                .where(SemanticSearch.status.in_(ACTIVE))
                .order_by(SemanticSearch.created_at, SemanticSearch.id)
                .limit(1)
            ).first()
            if not row:
                return None
            db.scalar(select(Job.id).where(Job.id == row.job_id).with_for_update())
            search = db.scalar(select(SemanticSearch).where(SemanticSearch.id == row.id).with_for_update())
            if not search or search.status not in ACTIVE:
                return None
            search.status, search.stage = "running", "embedding_requirements"
            db.commit()
            return search.id

    def prepare_search(self, search_id, signature=None, vectors=None):
        with self.sessions() as db:
            search = db.get(SemanticSearch, search_id)
            if not search or search.status != "running":
                raise ScreeningStopped()
            if signature:
                search.model_signature, search.query_vectors = signature, vectors
                db.commit()
            return {
                "requirements": search.requirements,
                "model": search.embedding_model,
                "signature": search.model_signature,
                "vectors": search.query_vectors,
            }

    def next_match(self, search_id):
        with self.sessions() as db:
            search = db.get(SemanticSearch, search_id)
            if not search or search.status != "running":
                return None
            job = db.scalar(select(Job).where(Job.id == search.job_id).with_for_update())
            db.refresh(search, with_for_update=True)
            if search.status != "running":
                return None
            if not job or job.current_version != search.job_version or job.approved_version != job.current_version:
                self.fail_search(db, search, "Job changed; approve the latest version and run search again")
                db.commit()
                return None
            item = db.scalar(
                select(SemanticMatch)
                .where(SemanticMatch.search_id == search.id, SemanticMatch.status == "queued")
                .order_by(SemanticMatch.created_at, SemanticMatch.id)
                .with_for_update()
                .limit(1)
            )
            if not item:
                items = db.scalars(select(SemanticMatch).where(SemanticMatch.search_id == search.id)).all()
                if any(item.status in ACTIVE for item in items):
                    return None
                failed = sum(item.status == "failed" for item in items)
                search.status = "failed" if failed == len(items) else "completed_with_errors" if failed else "completed"
                search.progress, search.stage, search.completed_at = 100, "complete", datetime.now(timezone.utc)
                db.commit()
                return None
            cv = db.get(ApplicationCV, item.cv_id)
            if not cv or cv.screening_revision != item.cv_revision:
                item.status, item.error_message = "failed", "CV content changed; rerun semantic search"
                db.commit()
                return None
            item.status, search.stage = "running", "indexing_cvs"
            doc = db.scalar(select(CVVectorDocument).where(CVVectorDocument.cv_id == cv.id))
            cached = doc and doc.cv_revision == cv.screening_revision and doc.model_signature == search.model_signature
            try:
                chunks = None if cached else source_chunks(cv)
            except ValueError as exc:
                item.status, item.error_message = "failed", str(exc)
                db.commit()
                return None
            state = {
                "search_id": search.id,
                "item_id": item.id,
                "cv_id": cv.id,
                "revision": cv.screening_revision,
                "job_id": search.job_id,
                "signature": search.model_signature,
                "vectors": search.query_vectors,
                "requirements": search.requirements,
                "match_threshold": search.match_threshold,
                "close_threshold": search.close_threshold,
                "document_id": doc.id if cached else None,
                "chunks": chunks,
            }
            db.commit()
            return state

    def fail_search(self, db, search, error):
        search.status, search.stage, search.error_message, search.completed_at = (
            "failed",
            "failed",
            error,
            datetime.now(timezone.utc),
        )
        for item in db.scalars(
            select(SemanticMatch).where(SemanticMatch.search_id == search.id, SemanticMatch.status.in_(ACTIVE))
        ):
            item.status, item.error_message = "failed", error

    def fail_running_search(self, run_id, error):
        with self.sessions() as db:
            job_id = db.scalar(select(SemanticSearch.job_id).where(SemanticSearch.id == run_id))
            if not job_id:
                return
            db.scalar(select(Job.id).where(Job.id == job_id).with_for_update())
            search = db.scalar(select(SemanticSearch).where(SemanticSearch.id == run_id).with_for_update())
            if search and search.status in ACTIVE:
                self.fail_search(db, search, error)
                db.commit()

    def save_match(self, state, vectors=None, error=None):
        with self.sessions() as db:
            job = db.scalar(select(Job).where(Job.id == state["job_id"]).with_for_update())
            search = db.scalar(select(SemanticSearch).where(SemanticSearch.id == state["search_id"]).with_for_update())
            item = db.scalar(select(SemanticMatch).where(SemanticMatch.id == state["item_id"]).with_for_update())
            cv = db.scalar(select(ApplicationCV).where(ApplicationCV.id == state["cv_id"]).with_for_update())
            if not search or search.status != "running" or not item or item.status != "running" or not cv:
                return
            if (
                job.current_version != search.job_version
                or job.approved_version != job.current_version
                or cv.screening_revision != item.cv_revision
            ):
                error = "Job or CV changed; run semantic search again"
            if not error:
                document_id = state["document_id"]
                if vectors is not None:
                    old = db.scalar(select(CVVectorDocument).where(CVVectorDocument.cv_id == cv.id))
                    if old:
                        db.delete(old)
                        db.flush()
                    doc = CVVectorDocument(
                        cv_id=cv.id,
                        job_id=job.id,
                        cv_revision=cv.screening_revision,
                        model_signature=state["signature"],
                    )
                    db.add(doc)
                    db.flush()
                    document_id = doc.id
                    for chunk, vector in zip(state["chunks"], vectors):
                        db.add(
                            CVVectorChunk(
                                document_id=doc.id, location=chunk["location"], text=chunk["text"], embedding=vector
                            )
                        )
                    db.flush()
                score, evidence = coverage(
                    db, document_id, state["vectors"], state["requirements"], state["close_threshold"]
                )
                item.status, item.similarity, item.coverage = "ready", score, evidence
                item.label = (
                    "matching"
                    if score >= state["match_threshold"]
                    else "close" if score >= state["close_threshold"] else "unmatched"
                )
            else:
                item.status, item.error_message = "failed", error
            db.flush()
            items = db.scalars(select(SemanticMatch).where(SemanticMatch.search_id == search.id)).all()
            search.progress = round(sum(item.status not in ACTIVE for item in items) / max(len(items), 1) * 100)
            db.commit()

    async def search_one(self):
        run_id = await asyncio.to_thread(self.claim_search)
        if not run_id:
            return False
        state = None
        try:
            await asyncio.to_thread(self.check, "search", run_id)
            preparation = await asyncio.to_thread(self.prepare_search, run_id)
            if preparation["model"] != self.settings.cv_embedding_model:
                raise EmbeddingError("Embedding configuration changed; start a new semantic search")
            if not preparation["vectors"]:
                signature = await self.monitored("search", run_id, None, self.embeddings.signature())
                vectors = await self.monitored(
                    "search", run_id, None, self.embeddings.embed(preparation["requirements"], query=True)
                )
                await asyncio.to_thread(self.prepare_search, run_id, signature, vectors)
            state = await asyncio.to_thread(self.next_match, run_id)
            if state:
                vectors = None
                if state["chunks"]:
                    vectors = []
                    for start in range(0, len(state["chunks"]), 8):
                        part = await self.monitored(
                            "search",
                            run_id,
                            state["item_id"],
                            self.embeddings.embed([chunk["text"] for chunk in state["chunks"][start : start + 8]]),
                        )
                        vectors.extend(part)
                await asyncio.to_thread(self.save_match, state, vectors)
        except ScreeningStopped:
            if state:
                await asyncio.to_thread(self.save_match, state, error="Job or CV changed; run semantic search again")
            else:
                await asyncio.to_thread(self.fail_running_search, run_id, "Job changed; run semantic search again")
        except Exception as exc:
            error = (
                str(exc)
                if isinstance(exc, (EmbeddingError, ValueError))
                else "Semantic search could not complete; retry"
            )
            if state:
                await asyncio.to_thread(self.save_match, state, error=error)
            else:
                await asyncio.to_thread(self.fail_running_search, run_id, error)
            log_event("WORKFLOW", "semantic_search_failed", error_type=type(exc).__name__)
        return True

    def claim_score(self):
        with self.sessions() as db:
            row = db.execute(
                select(ScoringBatch.id, ScoringBatch.job_id)
                .where(ScoringBatch.status.in_(ACTIVE))
                .order_by(ScoringBatch.created_at, ScoringBatch.id)
                .limit(1)
            ).first()
            if not row:
                return None
            db.scalar(select(Job.id).where(Job.id == row.job_id).with_for_update())
            batch = db.scalar(select(ScoringBatch).where(ScoringBatch.id == row.id).with_for_update())
            if not batch or batch.status not in ACTIVE:
                return None
            batch.status = "running"
            item = db.scalar(
                select(ScoringItem)
                .where(ScoringItem.batch_id == batch.id, ScoringItem.status == "queued")
                .order_by(ScoringItem.created_at, ScoringItem.id)
                .with_for_update()
                .limit(1)
            )
            if not item:
                items = db.scalars(select(ScoringItem).where(ScoringItem.batch_id == batch.id)).all()
                if any(item.status in ACTIVE for item in items):
                    return None
                failed = sum(item.status == "failed" for item in items)
                batch.status = "failed" if failed == len(items) else "completed_with_errors" if failed else "completed"
                batch.completed_at = datetime.now(timezone.utc)
                db.commit()
                return None
            cv = db.get(ApplicationCV, item.cv_id)
            item.status, item.stage = "running", "preparing"
            state = {
                "batch_id": batch.id,
                "item_id": item.id,
                "cv_id": item.cv_id,
                "job_id": batch.job_id,
                "job": batch.job_snapshot,
                "weights": batch.weights,
                "provider": batch.provider,
                "model": batch.model,
                "timeout_seconds": batch.timeout_seconds,
                "max_attempts": batch.max_attempts,
                "attempts": item.attempts,
                "sections": cv.sections if cv else None,
                "profile": cv.profile if cv else None,
                "contact": cv.screening_contact if cv else None,
            }
            db.commit()
            return state

    def score_progress(self, state, stage, attempt=False):
        self.check("score", state["batch_id"], state["item_id"])
        with self.sessions() as db:
            item = db.scalar(select(ScoringItem).where(ScoringItem.id == state["item_id"]).with_for_update())
            if not item or item.status != "running":
                raise ScreeningStopped()
            item.stage = stage
            if attempt:
                item.attempts += 1
            db.commit()

    def finish_score(self, state, result=None, contact=None, error=None):
        with self.sessions() as db:
            job = db.scalar(select(Job).where(Job.id == state["job_id"]).with_for_update())
            batch = db.scalar(select(ScoringBatch).where(ScoringBatch.id == state["batch_id"]).with_for_update())
            item = db.scalar(select(ScoringItem).where(ScoringItem.id == state["item_id"]).with_for_update())
            cv = db.scalar(select(ApplicationCV).where(ApplicationCV.id == state["cv_id"]).with_for_update())
            if not job or not batch or batch.status != "running" or not item or item.status != "running" or not cv:
                return
            current = current_matches(db, job).get(item.cv_id)
            if (
                job.current_version != batch.job_version
                or job.approved_version != job.current_version
                or cv.screening_revision != item.cv_revision
                or not current
                or not match_read(current[0], current[1], current[2], job)["eligible"]
                or (item.match_snapshot.get("match_id") and str(current[0].id) != item.match_snapshot["match_id"])
            ):
                error = "Job, CV or semantic results changed; select candidates again"
            item.status, item.stage, item.error_message = (
                ("failed", "failed", error) if error else ("ready", "complete", None)
            )
            if not error:
                item.result = result
                if not cv.screening_contact or cv.screening_contact.get("source") != "interviewer":
                    if (
                        cv.application_id
                        and (application := db.get(JobApplication, cv.application_id))
                        and (user := db.get(User, application.user_id))
                    ):
                        if not contact.get("name"):
                            contact["name"] = user.full_name
                            contact["source"] = "cv_and_account"
                        if not contact.get("email"):
                            contact["email"] = user.email
                            contact["source"] = "cv_and_account"
                    cv.screening_contact = contact
            db.commit()

    async def analyze_score(self, state):
        async with asyncio.timeout(state["timeout_seconds"]):
            profile = state["profile"]
            if not profile:
                await asyncio.to_thread(self.score_progress, state, "summarizing")
                profile = await extract_profile(
                    self.providers, state["provider"], state["model"], state["sections"], state["timeout_seconds"]
                )
            profile = {
                key: (
                    value
                    if isinstance(value := profile.get(key), str)
                    else (
                        "; ".join(fact.get("value", "") for fact in value if isinstance(fact, dict))
                        if isinstance(value, list)
                        else None
                    )
                )
                for key in CVProfile.model_fields
            }
            if not profile["personal_info"] and state["profile"] and isinstance(state["profile"].get("contact"), list):
                profile["personal_info"] = "; ".join(fact.get("value", "") for fact in state["profile"]["contact"])
            await asyncio.to_thread(self.score_progress, state, "contact")
            contact = await extract_contact(
                self.providers, state["provider"], state["model"], state["sections"], profile, state["timeout_seconds"]
            )
            await asyncio.to_thread(self.score_progress, state, "scoring")
            result = await score_cv(
                self.providers,
                state["provider"],
                state["model"],
                state["job"],
                state["sections"],
                contact,
                profile,
                state["weights"],
                state["timeout_seconds"],
            )
            result.update(
                {
                    "profile": profile,
                    "provider": state["provider"],
                    "model": state["model"],
                    "scored_at": datetime.now(timezone.utc).isoformat(),
                }
            )
            return result, contact

    async def score_one(self):
        state = await asyncio.to_thread(self.claim_score)
        if not state:
            return False
        error = "Scoring attempt limit reached"
        for attempt in range(state["attempts"], state["max_attempts"]):
            try:
                await asyncio.to_thread(self.score_progress, state, "preparing", True)
                result, contact = await self.monitored(
                    "score", state["batch_id"], state["item_id"], self.analyze_score(state)
                )
                await asyncio.to_thread(self.finish_score, state, result=result, contact=contact)
                return True
            except ScreeningStopped:
                await asyncio.to_thread(
                    self.finish_score, state, error="Job, CV or semantic results changed; select candidates again"
                )
                return True
            except ProviderError as exc:
                error = PROFILE_ERRORS.get(
                    exc.code, "Scoring provider could not complete; retry or choose another model"
                )
                if not exc.retryable:
                    break
                delay = min(
                    max(
                        self.settings.ai_retry_base_seconds, exc.retry_after or (30 if exc.code == "rate_limit" else 0)
                    ),
                    self.settings.ai_retry_max_seconds,
                )
            except TimeoutError:
                error, delay = (
                    f"Scoring did not finish within {state['timeout_seconds']} seconds per CV attempt",
                    self.settings.ai_retry_base_seconds,
                )
            except ValueError:
                error, delay = (
                    "AI scoring or contact output could not be validated against the original CV; retry or choose another model",
                    self.settings.ai_retry_base_seconds,
                )
            except Exception as exc:
                error = "Scoring could not complete; retry this CV"
                log_event("WORKFLOW", "cv_scoring_failed", error_type=type(exc).__name__)
                break
            if attempt + 1 < state["max_attempts"]:
                try:
                    await asyncio.to_thread(self.score_progress, state, "retry_wait")
                    await self.monitored("score", state["batch_id"], state["item_id"], asyncio.sleep(delay))
                except ScreeningStopped:
                    await asyncio.to_thread(
                        self.finish_score, state, error="Job, CV or semantic results changed; select candidates again"
                    )
                    return True
        await asyncio.to_thread(self.finish_score, state, error=error)
        return True

    async def run_one(self):
        search = await self.search_one()
        score = await self.score_one()
        return search or score

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        while not stop.is_set():
            try:
                if await self.run_one():
                    continue
            except Exception as exc:
                log_event("WORKFLOW", "screening_worker_failed", error_type=type(exc).__name__)
                await asyncio.to_thread(self.recover)
            try:
                await asyncio.wait_for(stop.wait(), 1)
            except TimeoutError:
                pass
