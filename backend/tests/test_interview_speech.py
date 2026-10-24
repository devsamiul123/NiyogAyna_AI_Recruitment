import io
import asyncio
import wave
from types import SimpleNamespace
import numpy as np
from pydantic import SecretStr
from app.core.config import Settings
from app.modules.interviews.room.speech import SpeechRecognizer


def audio(silence=False):
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        values = np.zeros(16000, dtype="<i2") if silence else (np.sin(np.arange(16000) * .1) * 8000).astype("<i2")
        stream.writeframes(values.tobytes())
    return output.getvalue()


def test_native_speech_uses_english_language_and_preserves_recognizer_output():
    recognizer = SpeechRecognizer(Settings(_env_file=None))
    calls = []
    class Model:
        def transcribe(self, samples, **options):
            calls.append(options)
            return [SimpleNamespace(text="আমি ভালো আছি", start=0, end=.4, no_speech_prob=.1),
                    SimpleNamespace(text="I use Python and SQL.", start=.4, end=.9, no_speech_prob=.1)], None
    recognizer.model = Model()
    result = recognizer.transcribe(audio())
    assert result[0]["text"] == "\u0986\u09ae\u09bf \u09ad\u09be\u09b2\u09cb \u0986\u099b\u09bf"
    assert result[1]["text"] == "I use Python and SQL."
    assert calls[0]["task"] == "transcribe" and calls[0]["beam_size"] == 1 and calls[0]["language"] == "en"
    assert recognizer.transcribe(audio(True)) == []
    assert len(calls) == 1


def test_cloud_transcription_uses_english_language_and_preserves_recognizer_output(monkeypatch):
    import httpx
    calls = []
    class Client:
        def __init__(self, **options): assert options["timeout"] == 20
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def post(self, url, **options):
            calls.append((url, options))
            return httpx.Response(200, request=httpx.Request("POST", url), json={"segments": [
                {"text": "আমি ভালো আছি", "start": 0, "end": 2, "no_speech_prob": .1}]})
    monkeypatch.setattr(httpx, "Client", Client)
    settings = Settings(_env_file=None, interview_transcription_provider="groq", groq_api_key=SecretStr("fictional-key"))
    result = SpeechRecognizer(settings).transcribe(audio())
    assert result[0]["text"] == "\u0986\u09ae\u09bf \u09ad\u09be\u09b2\u09cb \u0986\u099b\u09bf" and result[0]["end_ms"] == 1000
    assert calls[0][0].endswith("/audio/transcriptions")
    assert calls[0][1]["data"]["language"] == "en"
    assert calls[0][1]["data"]["model"] == "whisper-large-v3-turbo"


def test_worker_warms_recognizer_before_running_two_channels(monkeypatch):
    from app.core.config import get_settings
    from app.modules.interviews.room.transcript_worker import TranscriptWorker
    monkeypatch.setattr(get_settings(), "interview_transcription_concurrency", 2)
    state = {"warm": False, "active": 0, "peak": 0}
    class Recognizer:
        def prepare(self): state["warm"] = True
    worker = TranscriptWorker(None, Recognizer())
    worker.recover = lambda: None
    async def check():
        stop = asyncio.Event()
        both = asyncio.Event()
        async def run_one():
            assert state["warm"]
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
            if state["active"] == 2: both.set()
            await asyncio.wait_for(both.wait(), timeout=2)
            stop.set()
            state["active"] -= 1
            return True
        worker.run_one = run_one
        await worker.run(stop)
    asyncio.run(check())
    assert state["peak"] == 2 and state["active"] == 0
