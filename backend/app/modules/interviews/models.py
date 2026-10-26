from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Integer, JSON, LargeBinary, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Record


class Interview(Record, Base):
    __tablename__ = "interviews"
    __table_args__ = (
        ForeignKeyConstraint(["candidate_id", "job_id"], ["candidates.id", "candidates.job_id"], name="fk_interviews_candidate_job"),
        Index("ix_interviews_candidate_id_job_id", "candidate_id", "job_id"),
    )

    job_id: Mapped[UUID] = mapped_column(ForeignKey("jobs.id"), index=True)
    candidate_id: Mapped[UUID] = mapped_column()
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    candidate_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    cv_id: Mapped[UUID | None] = mapped_column(ForeignKey("application_cvs.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default="scheduled", server_default="scheduled")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    interviewer_joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    candidate_joined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    synthetic: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    identity_result: Mapped[dict | None] = mapped_column(JSON)

    transcription_consent: Mapped[dict] = mapped_column(JSON, default=dict, server_default='{}')


class InterviewAudioChunk(Record, Base):
    __tablename__ = "interview_audio_chunks"
    __table_args__ = (UniqueConstraint("interview_id", "speaker", "client_id"),)
    interview_id: Mapped[UUID] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    speaker: Mapped[str] = mapped_column(String(20))
    client_id: Mapped[UUID] = mapped_column()
    offset_ms: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    transcription_provider: Mapped[str] = mapped_column(String(10), default="assemblyai", server_default="assemblyai")
    audio: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(String(300))
    result: Mapped[list | None] = mapped_column(JSON)

class InterviewIdentityReference(Record, Base):
    __tablename__ = "interview_identity_references"
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey("candidates.id", ondelete="CASCADE"), unique=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    encrypted_descriptor: Mapped[bytes] = mapped_column(LargeBinary)
    consented_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class InterviewAccessGrant(Base):
    __tablename__ = "interview_access_grants"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    invitation_id: Mapped[UUID] = mapped_column(ForeignKey("interview_invitations.id", ondelete="CASCADE"), unique=True)
    interview_id: Mapped[UUID] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    candidate_id: Mapped[UUID] = mapped_column()
    account_id: Mapped[UUID | None] = mapped_column()
    scheduled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class InterviewGuestSession(Base):
    __tablename__ = "interview_guest_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    grant_hash: Mapped[str] = mapped_column(ForeignKey("interview_access_grants.token_hash", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
