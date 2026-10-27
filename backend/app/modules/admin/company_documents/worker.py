import asyncio
import json
import subprocess
import sys
from sqlalchemy import delete, select, update
from app.core.logging import log_event
from app.modules.admin.company_documents.models import CompanyDocument, DocumentChunk
from app.modules.admin.company_documents.service import make_chunks
from app.modules.admin.company_documents.storage import storage_path


class DocumentWorker:
    def __init__(self, sessions):
        self.sessions = sessions

    def recover(self):
        with self.sessions() as db:
            db.execute(update(CompanyDocument).where(CompanyDocument.status == "running").values(
                status="queued", progress=0, error_message=None,
            ))
            db.commit()

    def claim(self):
        with self.sessions() as db:
            document = db.scalar(select(CompanyDocument).where(CompanyDocument.status == "queued")
                                 .order_by(CompanyDocument.created_at, CompanyDocument.id).limit(1))
            if not document:
                return None
            changed = db.execute(update(CompanyDocument).where(CompanyDocument.id == document.id, CompanyDocument.status == "queued")
                                 .values(status="running", progress=10))
            if changed.rowcount != 1:
                db.rollback()
                return None
            db.commit()
            return document.id, document.file_type

    def update_progress(self, document_id, progress):
        with self.sessions() as db:
            changed = db.execute(update(CompanyDocument).where(CompanyDocument.id == document_id, CompanyDocument.status == "running")
                                 .values(progress=progress))
            db.commit()
            return changed.rowcount == 1

    def extract(self, path, file_type):
        result = subprocess.run([sys.executable, "-m", "app.modules.admin.company_documents.extract", str(path), file_type],
                                capture_output=True, timeout=30, check=False)
        if result.returncode != 0 or len(result.stdout) > 12 * 1024 * 1024:
            raise ValueError("Document is unreadable or exceeds processing limits")
        payload = json.loads(result.stdout)
        if "error" in payload:
            return None, payload["error"]
        return payload["sections"], None

    def process(self, state):
        document_id, file_type = state
        try:
            if not self.update_progress(document_id, 40):
                return
            sections, error = self.extract(storage_path(document_id, file_type), file_type)
            chunks = make_chunks(sections) if sections else []
            if not self.update_progress(document_id, 75):
                return
        except subprocess.TimeoutExpired:
            chunks, error = [], "Document processing timed out; simplify the file and upload again"
        except Exception:
            chunks, error = [], "Document is unreadable or exceeds processing limits"
        with self.sessions() as db:
            document = db.scalar(select(CompanyDocument).where(CompanyDocument.id == document_id).with_for_update())
            if not document or document.status != "running":
                return
            db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document_id))
            db.add_all(DocumentChunk(document_id=document_id, **chunk) for chunk in chunks)
            document.status = "failed" if error else "ready"
            document.progress, document.error_message, document.chunk_count = (75 if error else 100), error, len(chunks)
            db.commit()
        log_event("DOCUMENT", "processed", job_id=document_id, status="failed" if error else "ready", count=len(chunks))

    async def run_one(self):
        state = await asyncio.to_thread(self.claim)
        if state:
            await asyncio.to_thread(self.process, state)
        return state is not None

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        while not stop.is_set():
            try:
                if await self.run_one():
                    continue
            except Exception as exc:
                log_event("DOCUMENT", "worker_failed", error_type=type(exc).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=1)
            except TimeoutError:
                pass
