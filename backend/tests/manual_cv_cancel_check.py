from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from sqlalchemy import select, text
from app.core.config import get_settings
from app.db.session import SessionLocal
from app.shared.auth.models import User
from app.modules.jobs.models import Job
from app.modules.jobs.service import owned_job
from app.shared.applications.models import ApplicationCV
from app.modules.cv_workspace.collection.models import CVExtractionBatch
from app.modules.cv_workspace.collection.service import queue_extraction, cancel_batch, schedule_job_cv_cleanup
from app.modules.cv_workspace.collection.worker import CVWorker

assert get_settings().postgres_db == "niyogayna_feature25_check"
with SessionLocal() as db:
    owner = db.scalar(select(User).where(User.role == "interviewer"))
    owner_id = owner.id
    job = Job(owner_id=owner_id, title="Synthetic cancellation race", description="Test only", current_version=1)
    db.add(job)
    db.commit()
    job_id = job.id
processor = CVWorker(SessionLocal, None)
for index in range(20):
    with SessionLocal() as db:
        db.add(ApplicationCV(job_id=job_id, source="synthetic", filename=f"race-{index}.pdf", size_bytes=1))
        db.commit()
        queued = queue_extraction(db, owned_job(db, job_id, owner_id))
        batch_id = queued["id"]
    barrier = Barrier(2)
    def claim():
        barrier.wait()
        return processor.claim()
    def cancel():
        barrier.wait()
        with SessionLocal() as db:
            db.execute(text("SET lock_timeout = '2s'"))
            owned_job(db, job_id, owner_id)
            batch = db.scalar(select(CVExtractionBatch).where(CVExtractionBatch.id == batch_id).with_for_update())
            return cancel_batch(db, batch)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(claim), executor.submit(cancel)]
        for future in futures:
            future.result(timeout=5)
    assert processor.next_item(batch_id) is None
    with SessionLocal() as db:
        assert db.get(CVExtractionBatch, batch_id).status == "cancelled"
with SessionLocal() as db:
    schedule_job_cv_cleanup(db, [job_id])
    db.delete(db.get(Job, job_id))
    db.commit()
print("PASS: 20 simultaneous PostgreSQL worker-claim/batch-cancel races preserve cancelled state without lock errors")
