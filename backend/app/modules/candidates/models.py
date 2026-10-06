from uuid import UUID

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class Candidate(Record, Base):
    __tablename__ = "candidates"
    __table_args__ = (UniqueConstraint("id", "job_id", name="uq_candidates_id_job_id"),)

    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    full_name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str] = mapped_column(String(254))
