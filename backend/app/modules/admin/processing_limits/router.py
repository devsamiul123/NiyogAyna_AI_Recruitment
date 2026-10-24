from fastapi import APIRouter, Depends
from app.shared.auth.dependencies import Database, require_admin
from app.shared.processing.schemas import ProcessingUpdate
from app.shared.processing.service import processing_read, save_processing

router = APIRouter(prefix="/api/v1/admin/processing-limits", tags=["Processing limits"], dependencies=[Depends(require_admin)])


@router.get("")
def read_processing_limits(db: Database):
    return processing_read(db)


@router.put("")
def update_processing_limits(payload: ProcessingUpdate, db: Database):
    return save_processing(db, payload)
