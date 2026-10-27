from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from app.core.config import get_settings
from app.shared.processing.models import ProcessingSettings
from app.shared.processing.schemas import ProcessingLimits


def processing_limits(db):
    record = db.get(ProcessingSettings, 1)
    defaults = get_settings()
    return ProcessingLimits(
        timeout_seconds=record.timeout_seconds if record else defaults.ai_timeout_seconds,
        max_attempts=record.max_attempts if record else defaults.ai_max_attempts,
    )


def processing_read(db):
    record = db.get(ProcessingSettings, 1)
    return {"version": record.version if record else 0, **processing_limits(db).model_dump()}


def save_processing(db, payload):
    values = payload.model_dump(exclude={"version"})
    if payload.version == 0:
        db.add(ProcessingSettings(id=1, version=1, **values))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            raise HTTPException(409, "Processing limits changed; reload before saving") from None
    else:
        changed = db.execute(update(ProcessingSettings).where(ProcessingSettings.id == 1,
            ProcessingSettings.version == payload.version).values(**values, version=payload.version + 1))
        if changed.rowcount != 1:
            raise HTTPException(409, "Processing limits changed; reload before saving")
        db.commit()
    return processing_read(db)
