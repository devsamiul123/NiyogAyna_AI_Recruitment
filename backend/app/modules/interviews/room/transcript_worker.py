import asyncio
from datetime import datetime, timedelta, timezone
from sqlalchemy import select, update
from app.core.config import get_settings
from app.core.logging import log_event
from app.modules.interviews.models import Interview, InterviewAudioChunk
from app.modules.interviews.service import both_consented
from app.integrations.assemblyai import TRANSCRIPTION_PROVIDER, SpeechError
from app.modules.interviews.room.speech import SpeechRecognizer


class TranscriptWorker:
    def __init__(self, sessions, recognizer=None):
        self.sessions = sessions
        self.recognizer = recognizer or SpeechRecognizer()

    def recover(self):
        with self.sessions() as db:
            db.execute(update(InterviewAudioChunk).where(InterviewAudioChunk.status == "running").values(status="queued"))
            db.execute(update(InterviewAudioChunk).where(InterviewAudioChunk.status == "failed").values(
                status="discarded", audio=None, result=[], error_message="Recognition failed; audio automatically discarded. Transcript has a gap."))
            db.execute(update(InterviewAudioChunk).where(InterviewAudioChunk.transcription_provider != TRANSCRIPTION_PROVIDER,
                InterviewAudioChunk.status.in_(["queued", "running", "failed"])).values(status="discarded", audio=None, result=[],
                    error_message="Previous speech provider retired; audio discarded. Renew transcription consent."))
            db.commit()

    def claim(self):
        with self.sessions() as db:
            cutoff = datetime.now(timezone.utc) - timedelta(minutes=get_settings().interview_audio_retention_minutes)
            db.execute(update(InterviewAudioChunk).where(InterviewAudioChunk.audio.is_not(None),
                InterviewAudioChunk.status.in_(["ready", "discarded", "cancelled"])).values(audio=None))
            db.execute(update(InterviewAudioChunk).where(InterviewAudioChunk.audio.is_not(None), InterviewAudioChunk.created_at < cutoff,
                InterviewAudioChunk.status.in_(["queued", "running", "failed"])).values(status="discarded", audio=None, result=[],
                    error_message="Audio retention limit reached before transcription. Transcript has a gap."))
            chunk = db.scalar(select(InterviewAudioChunk).where(InterviewAudioChunk.status == "queued").order_by(InterviewAudioChunk.created_at, InterviewAudioChunk.id).limit(1).with_for_update(skip_locked=True))
            if not chunk:
                db.commit()
                return None
            changed = db.execute(update(InterviewAudioChunk).where(InterviewAudioChunk.id == chunk.id, InterviewAudioChunk.status == "queued").values(status="running", attempts=chunk.attempts + 1))
            if changed.rowcount != 1:
                db.rollback()
                return None
            state = {"id": chunk.id, "audio": chunk.audio, "duration": chunk.duration_ms, "provider": chunk.transcription_provider,
                     "consent": db.get(Interview, chunk.interview_id).transcription_consent}
            db.commit()
            return state

    def process(self, state):
        try:
            with self.sessions() as db:
                chunk = db.get(InterviewAudioChunk, state["id"])
                if not chunk or chunk.status != "running":
                    return
                self.require_consent(db, chunk, state)
            output = self.recognizer.transcribe(state["audio"])
            if len(output) > 50:
                raise ValueError()
            for turn in output:
                if not isinstance(turn["text"], str) or len(turn["text"]) > 3000 or not 0 <= turn["start_ms"] <= turn["end_ms"] <= state["duration"] + 500:
                    raise ValueError()
            with self.sessions() as db:
                chunk = db.get(InterviewAudioChunk, state["id"])
                if chunk and chunk.status == "running":
                    self.require_consent(db, chunk, state)
                    chunk.result, chunk.status, chunk.audio, chunk.error_message = output, "ready", None, None
                    db.commit()
        except Exception as error:
            with self.sessions() as db:
                chunk = db.get(InterviewAudioChunk, state["id"])
                if chunk and chunk.status == "running":
                    chunk.status, chunk.audio, chunk.result = "discarded", None, []
                    chunk.error_message = (str(error) + ". Audio discarded; transcript has a gap.")[:300] if isinstance(error, SpeechError) else "Recognition failed; audio automatically discarded. Transcript has a gap."
                    db.commit()

    def require_consent(self, db, chunk, state):
        record = db.scalar(select(Interview).where(Interview.id == chunk.interview_id).with_for_update().execution_options(populate_existing=True))
        if chunk.transcription_provider != TRANSCRIPTION_PROVIDER or state["provider"] != TRANSCRIPTION_PROVIDER:
            raise SpeechError("Previous speech provider retired; renew transcription consent")
        if not record or not both_consented(record) or record.transcription_consent != state.get("consent"):
            raise SpeechError("Transcription consent changed; audio was not retained")

    async def run_one(self):
        state = await asyncio.to_thread(self.claim)
        if state:
            await asyncio.to_thread(self.process, state)
        return state is not None

    async def run(self, stop):
        await asyncio.to_thread(self.recover)
        try:
            await asyncio.to_thread(self.recognizer.prepare)
        except Exception as error:
            log_event("TRANSCRIPT", "speech_configuration_unavailable", error_type=type(error).__name__)
        await asyncio.gather(*(self.run_channel(stop) for _ in range(get_settings().interview_transcription_concurrency)))

    async def run_channel(self, stop):
        while not stop.is_set():
            try:
                if await self.run_one():
                    continue
            except Exception as error:
                log_event("TRANSCRIPT", "worker_failed", error_type=type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=0.2)
            except TimeoutError:
                pass
