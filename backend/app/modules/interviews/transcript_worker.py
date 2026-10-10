import asyncio
from sqlalchemy import select, update
from app.core.logging import log_event
from app.modules.interviews.models import InterviewAudioChunk
from app.modules.interviews.speech import SpeechRecognizer


class TranscriptWorker:
    def __init__(self, sessions, recognizer=None):
        self.sessions = sessions
        self.recognizer = recognizer or SpeechRecognizer()

    def recover(self):
        with self.sessions() as db:
            db.execute(update(InterviewAudioChunk).where(InterviewAudioChunk.status == "running").values(status="queued"))
            db.commit()

    def claim(self):
        with self.sessions() as db:
            chunk = db.scalar(select(InterviewAudioChunk).where(InterviewAudioChunk.status == "queued").order_by(InterviewAudioChunk.created_at, InterviewAudioChunk.id).limit(1).with_for_update(skip_locked=True))
            if not chunk:
                return None
            changed = db.execute(update(InterviewAudioChunk).where(InterviewAudioChunk.id == chunk.id, InterviewAudioChunk.status == "queued").values(status="running", attempts=chunk.attempts + 1))
            if changed.rowcount != 1:
                db.rollback()
                return None
            state = {"id": chunk.id, "audio": chunk.audio, "duration": chunk.duration_ms}
            db.commit()
            return state

    def process(self, state):
        try:
            output = self.recognizer.transcribe(state["audio"])
            if len(output) > 50:
                raise ValueError()
            for turn in output:
                if not isinstance(turn["text"], str) or len(turn["text"]) > 3000 or not 0 <= turn["start_ms"] <= turn["end_ms"] <= state["duration"] + 500:
                    raise ValueError()
            with self.sessions() as db:
                chunk = db.get(InterviewAudioChunk, state["id"])
                if chunk and chunk.status == "running":
                    chunk.result, chunk.status, chunk.audio, chunk.error_message = output, "ready", None, None
                    db.commit()
        except Exception:
            with self.sessions() as db:
                chunk = db.get(InterviewAudioChunk, state["id"])
                if chunk and chunk.status == "running":
                    chunk.status, chunk.error_message = "failed", "Local speech recognition failed; prepare the model or retry this audio chunk"
                    db.commit()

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
            except Exception as error:
                log_event("TRANSCRIPT", "worker_failed", error_type=type(error).__name__)
            try:
                await asyncio.wait_for(stop.wait(), timeout=0.5)
            except TimeoutError:
                pass
