from uuid import UUID
from datetime import datetime, timezone
from sqlalchemy import select
from app.modules.admin.company_documents.models import COMPANY_SCOPE, CompanyDocument, DocumentChunk
from app.modules.admin.company_documents.service import retrieve_sources
from app.modules.jobs.models import Job
from app.shared.ai.models import AIJob
from app.shared.ai.service import record_update


class GenerationStopped(Exception):
    pass


class EvidenceError(ValueError):
    pass


class GenerationContext:
    def __init__(self, sessions, target_id, owner_id, request_id=None):
        self.sessions, self.target_id, self.owner_id = sessions, UUID(target_id), owner_id
        self.request_id = UUID(request_id) if request_id else None

    def target(self, db):
        target = db.scalar(select(Job).where(Job.id == self.target_id, Job.owner_id == self.owner_id).with_for_update())
        if not target:
            raise GenerationStopped()
        return target

    def retrieve(self):
        with self.sessions() as db:
            target = self.target(db)
            ids = [UUID(value) for value in target.document_ids] if target.document_ids else None
            request = db.get(AIJob, self.request_id) if self.request_id else None
            requirements = target.requirements or ""
            if request and request.workflow == "job_revision":
                requirements = (request.input_description or "") + "\n" + request.prompt
            role_sources = retrieve_sources(db, scope=COMPANY_SCOPE, query=target.title + " " + requirements, document_ids=ids, limit=6)
            queries = ["company overview services mission culture benefits", "location office address headquarters",
                       "employment type full time part contract permanent", "workplace remote hybrid onsite work arrangement",
                       "salary compensation remuneration pay range"]
            sources, seen = [], set()
            candidates = role_sources[:1]
            for query in queries:
                candidates.extend(retrieve_sources(db, scope=COMPANY_SCOPE, query=query, document_ids=ids, limit=1))
            for source in candidates + role_sources:
                if source["chunk_id"] not in seen:
                    sources.append(source)
                    seen.add(source["chunk_id"])
                if len(sources) == 6:
                    break
            if not sources:
                statement = select(DocumentChunk, CompanyDocument).join(CompanyDocument).where(
                    CompanyDocument.scope == COMPANY_SCOPE, CompanyDocument.status == "ready",
                )
                if ids:
                    statement = statement.where(CompanyDocument.id.in_(ids))
                for chunk, document in db.execute(statement.order_by(DocumentChunk.position, DocumentChunk.document_id).limit(6)):
                    sources.append({"document_id": document.id, "chunk_id": chunk.id, "filename": document.filename,
                                    "location": chunk.location, "position": chunk.position, "text": chunk.text, "score": 0})
            if not sources:
                raise EvidenceError("No ready company evidence is available; ask an admin to upload and process documents")
            return [{**source, "document_id": str(source["document_id"]), "chunk_id": str(source["chunk_id"])} for source in sources]

    def save(self, document, sources, provider, model, generation_id):
        used = sources
        with self.sessions() as db:
            target = self.target(db)
            ids = [UUID(source["chunk_id"]) for source in used]
            current = set(db.scalars(select(DocumentChunk.id).join(CompanyDocument).where(
                DocumentChunk.id.in_(ids), CompanyDocument.scope == COMPANY_SCOPE, CompanyDocument.status == "ready",
            ).with_for_update(of=CompanyDocument)))
            if current != set(ids):
                raise EvidenceError("Company evidence changed during generation; retry with current documents")
            request = db.scalar(select(AIJob).where(AIJob.id == UUID(generation_id), AIJob.owner_id == self.owner_id, AIJob.target_job_id == target.id).with_for_update())
            if not request or request.status != "running":
                raise GenerationStopped()
            revision = request.workflow == "job_revision"
            if revision and request.base_version != target.current_version:
                raise EvidenceError("The saved JD changed during regeneration; regenerate from the latest version")
            if not revision and target.current_version:
                raise GenerationStopped()
            from app.modules.jobs.service import advance_version
            title = request.input_title if revision else target.title
            description = document["description"]
            target.title, target.description = title, description
            target.jd_details = {"sections": None, "missing_information": document["missing_information"], "schema_version": 2,
                                 "information_status": document.get("information_status", "generated"),
                                 "sources": [{key: value for key, value in source.items() if key != "text"} for source in used],
                                 "provider": provider, "model": model, "created_at": datetime.now(timezone.utc).isoformat()}
            advance_version(db, target)
            request.result_version = target.current_version
            record_update(db, request, "Complete revised JD saved" if revision else "Complete job description saved", status="succeeded", stage="complete", progress=100,
                          error_code=None, error_message=None, next_retry_at=None)
