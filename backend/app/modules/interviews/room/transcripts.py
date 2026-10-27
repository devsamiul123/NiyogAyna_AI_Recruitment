import io
import wave
from typing import Literal
from datetime import datetime, timezone
from uuid import UUID
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import defer
from app.shared.auth.dependencies import CurrentUser, Database
from app.modules.interviews.models import InterviewAudioChunk
from app.modules.interviews.service import session_for, both_consented
from app.core.config import get_settings
from app.integrations.assemblyai import TRANSCRIPTION_PROVIDER

router = APIRouter(tags=["Interview transcript"])
MAX_AUDIO_BYTES = 350000


class Consent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


def validate_audio(audio):
    try:
        with wave.open(io.BytesIO(audio), "rb") as source:
            if source.getnchannels() != 1 or source.getsampwidth() != 2 or source.getframerate() != 16000 or source.getcomptype() != "NONE":
                raise ValueError()
            frames = source.getnframes()
            if not 1600 <= frames <= 160000 or len(source.readframes(frames)) != frames * 2:
                raise ValueError()
            return round(frames / 16)
    except (ValueError, wave.Error, EOFError):
        raise HTTPException(422, "Use a mono 16 kHz PCM WAV chunk between 0.1 and 10 seconds") from None


@router.post("/{session_id}/transcription-consent")
def consent(session_id: UUID, payload: Consent, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user, True)
    if record.status == "completed":
        raise HTTPException(409, "The interview has ended")
    if payload.enabled and not get_settings().assemblyai_api_key.get_secret_value().strip():
        raise HTTPException(503, "Configure ASSEMBLYAI_API_KEY before enabling transcription")
    record.transcription_consent = {**(record.transcription_consent or {}), role: {"enabled": payload.enabled,
        "provider": TRANSCRIPTION_PROVIDER, "at": datetime.now(timezone.utc).isoformat()}}
    db.commit()
    return record.transcription_consent


@router.post("/{session_id}/audio", status_code=202)
async def upload_audio(session_id: UUID, user: CurrentUser, db: Database, transcription_provider: Literal["assemblyai"] = Form(), client_id: UUID = Form(), offset_ms: int = Form(ge=0, le=7200000), mixed: bool = Form(False), speaker_label: Literal["interviewer", "candidate"] | None = Form(None), file: UploadFile = File()):
    record, role = session_for(db, session_id, user, True)
    if mixed and role != "interviewer":
        raise HTTPException(403, "Only the interviewer can upload mixed call audio")
    if speaker_label and role != "interviewer":
        raise HTTPException(403, "Only the host can label captured participant tracks")
    if mixed and speaker_label:
        raise HTTPException(422, "Mixed audio cannot claim an individual speaker")
    speaker = speaker_label or ("mixed" if mixed else role)
    existing = db.scalar(select(InterviewAudioChunk).where(InterviewAudioChunk.interview_id == record.id, InterviewAudioChunk.speaker == speaker, InterviewAudioChunk.client_id == client_id))
    if existing:
        return {"id": existing.id, "status": existing.status}
    if not get_settings().assemblyai_api_key.get_secret_value().strip():
        raise HTTPException(503, "AssemblyAI transcription is not configured")
    if not record.started_at or not both_consented(record):
        raise HTTPException(409, "Both participants must consent and the interview must start before capture")
    now = datetime.now(timezone.utc)
    start = record.started_at.replace(tzinfo=timezone.utc) if record.started_at.tzinfo is None else record.started_at
    elapsed = max(0, int((now - start).total_seconds() * 1000))
    if offset_ms > elapsed + 10000:
        raise HTTPException(422, "Audio timestamp is ahead of the interview")
    if record.ended_at:
        end = record.ended_at.replace(tzinfo=timezone.utc) if record.ended_at.tzinfo is None else record.ended_at
        if (now - end).total_seconds() > 300 or offset_ms > (end - start).total_seconds() * 1000:
            raise HTTPException(409, "The audio capture window has closed")
    pending = db.scalar(select(func.count()).select_from(InterviewAudioChunk).where(InterviewAudioChunk.status.in_(["queued", "running", "failed"])))
    total = db.scalar(select(func.count()).select_from(InterviewAudioChunk).where(InterviewAudioChunk.interview_id == record.id))
    if pending >= 120 or total >= 14400:
        raise HTTPException(429, "Transcript queue is full; pause capture and retry pending audio")
    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio chunk is too large")
    duration = validate_audio(audio)
    chunk = InterviewAudioChunk(interview_id=record.id, speaker=speaker, client_id=client_id, offset_ms=offset_ms, duration_ms=duration,
                                audio=audio, transcription_provider=TRANSCRIPTION_PROVIDER)
    db.add(chunk)
    db.commit()
    return {"id": chunk.id, "status": chunk.status}


@router.get("/{session_id}/transcript")
def transcript(session_id: UUID, user: CurrentUser, db: Database, offset: int = Query(0, ge=0), limit: int = Query(200, ge=1, le=500)):
    record, role = session_for(db, session_id, user)
    if role != "interviewer":
        raise HTTPException(403, "Transcripts are available only to the interviewer")
    rows = db.scalars(select(InterviewAudioChunk).options(defer(InterviewAudioChunk.audio)).where(InterviewAudioChunk.interview_id == record.id).order_by(InterviewAudioChunk.offset_ms, InterviewAudioChunk.speaker, InterviewAudioChunk.id)).all()
    turns = [{"id": str(row.id) + ":" + str(index), "speaker": turn.get("speaker", row.speaker),
              "start_ms": row.offset_ms + turn["start_ms"], "end_ms": row.offset_ms + turn["end_ms"], "text": turn["text"]}
             for row in rows if row.status == "ready" for index, turn in enumerate(row.result or [])]
    turns.sort(key=lambda turn: (turn["start_ms"], turn["speaker"], turn["id"]), reverse=True)
    errors = [{"id": row.id, "speaker": row.speaker, "error": row.error_message, "can_discard": role == "interviewer" or row.speaker == role, "can_retry": row.audio is not None and row.attempts < 3 and (role == "interviewer" or row.speaker == role)} for row in rows if row.status == "failed"]
    return {"turns": turns[offset:offset + limit], "total": len(turns), "pending": sum(row.status in {"queued", "running"} for row in rows),
            "discarded": sum(row.status == "discarded" for row in rows), "errors": errors, "consent": record.transcription_consent or {}}


class TurnLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")
    speaker: Literal["interviewer", "candidate"]


@router.patch("/{session_id}/transcript/{chunk_id}/{turn_index}")
def label_turn(session_id: UUID, chunk_id: UUID, turn_index: int, payload: TurnLabel, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user, True)
    if role != "interviewer":
        raise HTTPException(403, "Only the interviewer can correct transcript labels")
    chunk = db.get(InterviewAudioChunk, chunk_id)
    if not chunk or chunk.interview_id != record.id or chunk.status != "ready":
        raise HTTPException(404, "Transcript turn not found")
    if turn_index < 0 or turn_index >= len(chunk.result or []):
        raise HTTPException(404, "Transcript turn not found")
    chunk.result = [{**turn, **({"speaker": payload.speaker} if index == turn_index else {})}
                    for index, turn in enumerate(chunk.result)]
    db.commit()
    return {"saved": True}


@router.post("/{session_id}/audio/{chunk_id}/retry", status_code=202)
def retry_audio(session_id: UUID, chunk_id: UUID, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user, True)
    chunk = db.get(InterviewAudioChunk, chunk_id)
    if not chunk or chunk.interview_id != record.id or (role != "interviewer" and chunk.speaker != role):
        raise HTTPException(404, "Audio chunk not found")
    if chunk.status != "failed" or chunk.attempts >= 3 or not chunk.audio:
        raise HTTPException(409, "This audio chunk cannot retry")
    chunk.status, chunk.error_message = "queued", None
    db.commit()
    return {"id": chunk.id, "status": chunk.status}


@router.delete("/{session_id}/audio/{chunk_id}", status_code=204)
def discard_failed_audio(session_id: UUID, chunk_id: UUID, user: CurrentUser, db: Database):
    record, role = session_for(db, session_id, user, True)
    chunk = db.get(InterviewAudioChunk, chunk_id)
    if not chunk or chunk.interview_id != record.id or (role != "interviewer" and chunk.speaker != role):
        raise HTTPException(404, "Audio chunk not found")
    if chunk.status != "failed":
        raise HTTPException(409, "Only failed audio can be discarded")
    db.delete(chunk)
    db.commit()
