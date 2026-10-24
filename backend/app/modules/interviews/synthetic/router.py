from uuid import UUID
from fastapi import APIRouter, HTTPException
from sqlalchemy import case, select
from app.integrations.ai import ProviderError
from app.shared.ai.dependencies import ProviderClient
from app.shared.auth.dependencies import CurrentUser, Database
from app.modules.jobs.service import read_owned_job
from app.modules.interviews.synthetic.models import SyntheticTranscriptBatch, SyntheticTranscriptItem
from app.modules.interviews.synthetic.service import ACTIVE, TranscriptRequest, batch_read, eligible_sessions, queue_batch
from app.modules.jobs.service import owned_job

router = APIRouter(tags=["Synthetic interviews"])


@router.get("/jobs/{job_id}/dummy-transcript-sessions", include_in_schema=False)
@router.get("/jobs/{job_id}/sessions")
def list_synthetic_sessions(job_id: UUID, user: CurrentUser, db: Database):
    return eligible_sessions(db, read_owned_job(db, job_id, user))


@router.get("/jobs/{job_id}/dummy-transcripts", include_in_schema=False)
@router.get("/jobs/{job_id}/transcripts")
def list_synthetic_transcript_batches(job_id: UUID, user: CurrentUser, db: Database):
    read_owned_job(db, job_id, user)
    batches = db.scalars(select(SyntheticTranscriptBatch).where(SyntheticTranscriptBatch.job_id == job_id,
        SyntheticTranscriptBatch.owner_id == user.id).order_by(case((SyntheticTranscriptBatch.status.in_(ACTIVE), 0), else_=1),
            SyntheticTranscriptBatch.created_at.desc()).limit(30)).all()
    return [batch_read(db, batch) for batch in batches]


@router.post("/jobs/{job_id}/dummy-transcripts", status_code=202, include_in_schema=False)
@router.post("/jobs/{job_id}/transcripts", status_code=202)
async def generate_synthetic_transcripts(job_id: UUID, payload: TranscriptRequest, user: CurrentUser, db: Database, providers: ProviderClient):
    read_owned_job(db, job_id, user)
    try:
        if payload.model not in {row["id"] for row in await providers.models(payload.provider)}:
            raise HTTPException(422, "Choose an available text generation model")
    except ProviderError:
        raise HTTPException(503, "Model discovery failed; check the provider settings") from None
    return queue_batch(db, owned_job(db, job_id, user.id), user, payload)


@router.post("/jobs/{job_id}/dummy-transcripts/{batch_id}/cancel", include_in_schema=False)
@router.post("/jobs/{job_id}/transcripts/{batch_id}/cancel")
def cancel_synthetic_transcripts(job_id: UUID, batch_id: UUID, user: CurrentUser, db: Database):
    owned_job(db, job_id, user.id)
    batch = db.scalar(select(SyntheticTranscriptBatch).where(SyntheticTranscriptBatch.id == batch_id,
        SyntheticTranscriptBatch.job_id == job_id, SyntheticTranscriptBatch.owner_id == user.id).with_for_update())
    if not batch:
        raise HTTPException(404, "Generation batch not found")
    if batch.status in ACTIVE:
        batch.status = "cancelled"
        for item in db.scalars(select(SyntheticTranscriptItem).where(SyntheticTranscriptItem.batch_id == batch.id,
            SyntheticTranscriptItem.status.in_(ACTIVE)).with_for_update()):
            item.status, item.stage = "cancelled", "cancelled"
        db.commit()
    return batch_read(db, batch)
