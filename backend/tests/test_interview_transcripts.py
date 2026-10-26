import asyncio
import io
import wave
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from app.modules.interviews.models import Interview, InterviewAudioChunk
from app.modules.interviews.room.transcript_worker import TranscriptWorker
from test_interview_sessions import session_setup
from test_auth import login


def audio(seconds=1):
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setnchannels(1); stream.setsampwidth(2); stream.setframerate(16000)
        stream.writeframes(b"\x00\x00" * int(seconds * 16000))
    return output.getvalue()


def setup_capture(client, db):
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    client.post(path + "/join")
    client.post(path + "/transcription-consent", json={"enabled": True})
    login(client, "candidate")
    client.post(path + "/join")
    client.post(path + "/transcription-consent", json={"enabled": True})
    login(client)
    assert client.post(path + "/start").status_code == 200
    return value, path


def send(client, path, data=None, client_id=None, offset=0, mixed=False):
    return client.post(path + "/audio", data={"transcription_provider": "assemblyai", "client_id": str(client_id or uuid4()), "offset_ms": str(offset), "mixed": str(mixed).lower()}, files={"file": ("audio.wav", audio() if data is None else data, "audio/wav")})


class Recognizer:
    def __init__(self, fail=False):
        self.fail = fail
    def transcribe(self, data):
        if self.fail:
            raise RuntimeError("PRIVATE TRANSCRIPTION ERROR")
        return [{"text": "A synthetic interview answer.", "start_ms": 0, "end_ms": 900}]


def worker(db, recognizer=None):
    return TranscriptWorker(sessionmaker(bind=db.get_bind(), expire_on_commit=False), recognizer or Recognizer())


def test_both_speakers_are_server_attributed_saved_and_reopened(client, db):
    value, path = setup_capture(client, db)
    key = uuid4()
    first = send(client, path, client_id=key)
    assert first.status_code == 202, first.text
    assert send(client, path, client_id=key).json()["id"] == first.json()["id"]
    login(client, "candidate")
    assert send(client, path, client_id=key).status_code == 202
    processor = worker(db)
    assert asyncio.run(processor.run_one())
    assert asyncio.run(processor.run_one())
    assert not asyncio.run(processor.run_one())
    assert client.get(path + "/transcript").status_code == 403
    login(client)
    transcript = client.get(path + "/transcript").json()
    assert transcript["total"] == 2 and {row["speaker"] for row in transcript["turns"]} == {"interviewer", "candidate"}
    assert all(row["start_ms"] == 0 and row["end_ms"] == 900 for row in transcript["turns"])
    db.expire_all()
    assert all(row.audio is None for row in db.scalars(select(InterviewAudioChunk)))
    login(client)
    client.post(path + "/end")
    assert client.get(path + "/transcript").json()["turns"] == transcript["turns"]
    assert client.get(path + "/transcript?limit=1&offset=1").json()["total"] == 2


def test_mixed_call_audio_is_interviewer_only_and_newest_caption_is_first(client, db):
    value, path = setup_capture(client, db)
    first = send(client, path, offset=0, mixed=True)
    second = send(client, path, offset=1000, mixed=True)
    assert first.status_code == second.status_code == 202
    assert asyncio.run(worker(db).run_one())
    assert asyncio.run(worker(db).run_one())
    turns = client.get(path + "/transcript").json()["turns"]
    assert [turn["start_ms"] for turn in turns] == [1000, 0]
    assert {turn["speaker"] for turn in turns} == {"mixed"}
    login(client, "candidate")
    assert send(client, path, mixed=True).status_code == 403


def test_consent_start_and_future_timestamp_guards(client, db):
    value = session_setup(client, db)
    path = "/api/v1/interviews/sessions/" + value["id"]
    assert send(client, path).status_code == 409
    value, path = setup_capture(client, db)
    assert send(client, path, offset=100000).status_code == 422
    assert client.post(path + "/transcription-consent", json={"enabled": False}).status_code == 200
    assert send(client, path).status_code == 409
    assert client.post(path + "/transcription-consent", json={"enabled": "yes"}).status_code == 422


@pytest.mark.parametrize("data", [b"not audio", b"x" * 350001], ids=["invalid-wave", "oversized"])
def test_malformed_and_oversized_audio_are_rejected(client, db, data):
    value, path = setup_capture(client, db)
    assert send(client, path, data=data).status_code in {413, 422}
    assert not db.scalar(select(InterviewAudioChunk))


def test_transcription_failure_retry_recovery_silence_and_deletion(client, db):
    value, path = setup_capture(client, db)
    chunk_id = send(client, path).json()["id"]
    processor = worker(db, Recognizer(True))
    assert asyncio.run(processor.run_one())
    response = client.get(path + "/transcript").json()
    assert response["errors"] == [] and response["discarded"] == 1
    assert client.post(path + "/audio/" + chunk_id + "/retry").status_code == 409
    db.expire_all()
    row = db.get(InterviewAudioChunk, UUID(chunk_id))
    assert row.status == "discarded" and row.audio is None and "PRIVATE" not in row.error_message
    chunk_id = send(client, path).json()["id"]
    row = db.get(InterviewAudioChunk, UUID(chunk_id))
    row.status = "running"
    db.commit()
    processor.recover()
    class Silence:
        def transcribe(self, data): return []
    assert asyncio.run(worker(db, Silence()).run_one())
    assert client.get(path + "/transcript").json()["total"] == 0
    assert client.get(path + "/transcript").json()["pending"] == 0
    assert client.request("DELETE", "/api/v1/jobs/" + value["job_id"], json={"base_version": 1}).status_code == 204
    db.expire_all()
    assert not db.scalar(select(InterviewAudioChunk))


def test_transcript_migration_matches_orm(client, db):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from app.db.base import Base
    with db.get_bind().connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection), Base.metadata) == []


def test_failed_audio_can_be_discarded_by_its_owner(client, db):
    value, path = setup_capture(client, db)
    chunk_id = send(client, path).json()["id"]
    assert client.delete(path + "/audio/" + chunk_id).status_code == 409
    assert asyncio.run(worker(db, Recognizer(True)).run_one())
    login(client, "candidate")
    assert client.delete(path + "/audio/" + chunk_id).status_code == 404
    login(client)
    assert client.delete(path + "/audio/" + chunk_id).status_code == 409
    assert client.get(path + "/transcript").json()["errors"] == []


def test_retired_provider_audio_is_not_sent_to_assemblyai_and_needs_new_consent(client, db):
    value, path = setup_capture(client, db)
    first = send(client, path).json()
    chunk = db.get(InterviewAudioChunk, UUID(first["id"]))
    chunk.transcription_provider = "local"
    record = db.get(Interview, UUID(value["id"]))
    record.transcription_consent = {role: {"enabled": True, "provider": "local"} for role in ["interviewer", "candidate"]}
    db.commit()
    assert client.get(path).json()["transcription_consent"]["interviewer"]["enabled"] is False
    assert send(client, path).status_code == 409
    calls = []
    class Recognizer:
        def transcribe(self, audio): calls.append(audio); return []
    processor = worker(db, Recognizer())
    processor.recover()
    db.expire_all()
    assert db.get(InterviewAudioChunk, UUID(first["id"])).status == "discarded"
    assert calls == []
    client.post(path + "/transcription-consent", json={"enabled": True})
    login(client, "candidate")
    client.post(path + "/transcription-consent", json={"enabled": True})
    second = send(client, path).json()
    assert asyncio.run(processor.run_one())
    db.expire_all()
    assert db.get(InterviewAudioChunk, UUID(second["id"])).transcription_provider == "assemblyai"
    assert len(calls) == 1


def test_missing_assemblyai_key_blocks_new_consent_but_not_withdrawal(client, db, monkeypatch):
    from app.core.config import get_settings
    from pydantic import SecretStr
    value, path = setup_capture(client, db)
    monkeypatch.setattr(get_settings(), "assemblyai_api_key", SecretStr(""))
    assert client.get(path).json()["transcription_configured"] is False
    assert send(client, path).status_code == 503
    assert client.post(path + "/transcription-consent", json={"enabled": True}).status_code == 503
    assert client.post(path + "/transcription-consent", json={"enabled": False}).status_code == 200


@pytest.mark.parametrize("when", ["before", "during"])
def test_withdrawn_consent_blocks_remote_dispatch_or_late_save(client, db, when):
    value, path = setup_capture(client, db)
    chunk_id = UUID(send(client, path).json()["id"])
    calls = []
    def withdraw():
        client.post(path + "/transcription-consent", json={"enabled": False})
    class Recognizer:
        def transcribe(self, audio):
            calls.append(True)
            if when == "during": withdraw()
            return [{"text": "Fictional", "start_ms": 0, "end_ms": 900}]
    processor = worker(db, Recognizer())
    state = processor.claim()
    if when == "before": withdraw()
    processor.process(state)
    db.expire_all()
    chunk = db.get(InterviewAudioChunk, chunk_id)
    assert chunk.status == "discarded" and chunk.audio is None and chunk.result == []
    assert len(calls) == (1 if when == "during" else 0)


def test_audio_provider_migration_preserves_existing_audio_and_blocks_unsafe_downgrade(client, db):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text
    value, path = setup_capture(client, db)
    chunk_id = UUID(send(client, path).json()["id"])
    db.get(InterviewAudioChunk, chunk_id).transcription_provider = "local"
    db.commit()
    db.close()
    config = Config("alembic.ini")
    command.downgrade(config, "0019_interview_identity")
    with db.get_bind().connect() as connection:
        assert connection.scalar(text("SELECT COUNT(*) FROM interview_audio_chunks WHERE audio IS NOT NULL")) == 1
    command.upgrade(config, "head")
    db.expire_all()
    chunk = db.get(InterviewAudioChunk, chunk_id)
    assert chunk.audio == audio() and chunk.transcription_provider == "local"
    chunk.transcription_provider = "groq"
    db.commit()
    db.close()
    with pytest.raises(RuntimeError, match="provider choice"):
        command.downgrade(config, "0019_interview_identity")


def test_saved_native_script_turns_are_read_without_rewriting_history(client, db):
    value, path = setup_capture(client, db)
    row_id = UUID(send(client, path).json()["id"])
    row = db.get(InterviewAudioChunk, row_id)
    row.status, row.audio = "ready", None
    row.result = [{"text": "আমি ভালো আছি", "start_ms": 0, "end_ms": 900}]
    db.commit()
    result = client.get(path + "/transcript").json()
    assert result["turns"][0]["text"] == "\u0986\u09ae\u09bf \u09ad\u09be\u09b2\u09cb \u0986\u099b\u09bf"
    assert db.get(InterviewAudioChunk, row_id).result[0]["text"] == "আমি ভালো আছি"


def test_old_browser_audio_cannot_be_relabelled_as_assemblyai(client, db):
    value, path = setup_capture(client, db)
    for provider in [None, "local", "groq"]:
        payload = {"client_id": str(uuid4()), "offset_ms": "0"}
        if provider: payload["transcription_provider"] = provider
        assert client.post(path + "/audio", data=payload, files={"file": ("audio.wav", audio(), "audio/wav")}).status_code == 422
    assert db.scalar(select(InterviewAudioChunk)) is None


def test_assemblyai_default_migration_preserves_historical_transcripts(client, db):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect
    value, path = setup_capture(client, db)
    identifier = UUID(send(client, path).json()["id"])
    chunk = db.get(InterviewAudioChunk, identifier)
    chunk.status, chunk.audio = "ready", None
    chunk.result = [{"text": "Saved historical text", "start_ms": 0, "end_ms": 900}]
    chunk.transcription_provider = "groq"
    db.commit()
    config = Config("alembic.ini")
    command.downgrade(config, "0036_unified_advisor_applicants")
    command.upgrade(config, "head")
    db.expire_all()
    saved = db.get(InterviewAudioChunk, identifier)
    assert saved.transcription_provider == "groq" and saved.result[0]["text"] == "Saved historical text"
    column = next(row for row in inspect(db.get_bind()).get_columns("interview_audio_chunks") if row["name"] == "transcription_provider")
    assert column["default"].strip("'") == "assemblyai"
