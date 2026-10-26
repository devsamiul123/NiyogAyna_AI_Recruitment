import asyncio
import io
import json
import math
import wave
from array import array
import pytest
from app.core.config import Settings
from app.integrations import assemblyai
from app.integrations.assemblyai import AssemblyAIStream, SpeechError, final_turn
from app.modules.interviews.room.speech import SpeechRecognizer


def audio(silence=False, seconds=0.1):
    output = io.BytesIO()
    with wave.open(output, "wb") as stream:
        stream.setnchannels(1)
        stream.setsampwidth(2)
        stream.setframerate(16000)
        values = array("h", [0 if silence else round(math.sin(index * .1) * 8000) for index in range(round(seconds * 16000))])
        stream.writeframes(values.tobytes())
    return output.getvalue()


def settings(**values):
    return Settings(_env_file=None, assemblyai_api_key="fictional-key", **values)


class Socket:
    def __init__(self, messages=None, begin=None):
        self.messages = messages or []
        self.begin = begin or {"type": "Begin", "configuration": {"model": "universal-3-6-pro"}}
        self.queue = None
        self.sent = []
        self.closed = False

    async def __aenter__(self):
        self.queue = asyncio.Queue()
        self.queue.put_nowait(json.dumps(self.begin))
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def recv(self):
        return await self.queue.get()

    async def send(self, data):
        self.sent.append(data)
        if isinstance(data, str) and json.loads(data)["type"] == "Terminate":
            for message in self.messages:
                self.queue.put_nowait(json.dumps(message))
            self.queue.put_nowait(json.dumps({"type": "Termination"}))


def install(monkeypatch, socket):
    calls = []
    def connect(url, **options):
        calls.append((url, options))
        return socket
    monkeypatch.setattr(assemblyai, "connect", connect)
    return calls


def test_streaming_keeps_native_script_final_turns_and_deduplicates_formatting(monkeypatch):
    bangla = "\u0986\u09ae\u09bf \u09ad\u09be\u09b2\u09cb \u0986\u099b\u09bf"
    socket = Socket([
        {"type": "Turn", "turn_order": 0, "end_of_turn": False, "transcript": "partial"},
        {"type": "Turn", "turn_order": 0, "end_of_turn": True, "transcript": "unformatted"},
        {"type": "Turn", "turn_order": 0, "end_of_turn": True, "turn_is_formatted": True,
         "transcript": bangla, "words": [{"start": 0, "end": 60}]},
        {"type": "Turn", "turn_order": 1, "end_of_turn": True, "turn_is_formatted": True,
         "transcript": "I use Python.", "words": [{"start": 65, "end": 200}]},
    ])
    calls = install(monkeypatch, socket)
    result = SpeechRecognizer(settings()).transcribe(audio())
    assert [turn["text"] for turn in result] == [bangla, "I use Python."]
    assert result[-1]["end_ms"] == 100
    url, options = calls[0]
    assert url.startswith("wss://streaming.assemblyai.com/v3/ws?") and "speech_model=universal-3-6-pro" in url
    assert "language_detection=true" in url and "language=" not in url and "fictional-key" not in url
    assert options["additional_headers"] == {"Authorization": "fictional-key"}
    assert options["max_size"] == 131072
    assert all(1600 <= len(frame) <= 3200 for frame in socket.sent if isinstance(frame, bytes))
    assert json.loads(socket.sent[-1]) == {"type": "Terminate"} and socket.closed


def test_silent_audio_does_not_open_a_cloud_session(monkeypatch):
    calls = install(monkeypatch, Socket())
    assert SpeechRecognizer(settings()).transcribe(audio(silence=True)) == []
    assert calls == []


def test_key_is_required_and_old_environment_does_not_select_another_provider():
    with pytest.raises(SpeechError, match="ASSEMBLYAI_API_KEY"):
        SpeechRecognizer(Settings(_env_file=None, assemblyai_api_key="")).prepare()
    assert not hasattr(settings(), "interview_transcription_provider")
    assert not hasattr(settings(), "interview_transcription_model")


@pytest.mark.parametrize("messages", [
    [{"type": "Error", "error": "PRIVATE PROVIDER DETAIL fictional-key"}],
    [{"type": "Turn", "turn_order": 0, "transcript": "unfinished", "end_of_turn": False}],
    [{"type": "Turn", "turn_order": 50, "transcript": "too many", "end_of_turn": True}],
    [{"type": "Turn", "turn_order": 0, "transcript": "x" * 3001, "end_of_turn": True}],
])
def test_stream_errors_do_not_persist_partial_or_unbounded_text(monkeypatch, messages):
    socket = Socket(messages)
    install(monkeypatch, socket)
    with pytest.raises(SpeechError) as error:
        SpeechRecognizer(settings()).transcribe(audio())
    assert "PRIVATE" not in str(error.value) and "fictional-key" not in str(error.value)
    assert socket.closed and json.loads(socket.sent[-1]) == {"type": "Terminate"}


def test_wrong_handshake_model_sends_no_audio_and_closes(monkeypatch):
    socket = Socket(begin={"type": "Begin", "configuration": {"model": "unexpected"}})
    install(monkeypatch, socket)
    with pytest.raises(SpeechError, match="configured speech model"):
        SpeechRecognizer(settings()).transcribe(audio())
    assert not any(isinstance(frame, bytes) for frame in socket.sent)
    assert socket.closed


def test_network_error_is_safe(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("PRIVATE KEY fictional-key")
    monkeypatch.setattr(assemblyai, "connect", fail)
    with pytest.raises(SpeechError) as error:
        SpeechRecognizer(settings()).transcribe(audio())
    assert "fictional-key" not in str(error.value) and "PRIVATE" not in str(error.value)


def test_deadline_terminates_an_unresponsive_session(monkeypatch):
    socket = Socket()
    async def no_response():
        await asyncio.Event().wait()
    socket.recv = no_response
    install(monkeypatch, socket)
    value = settings().model_copy(update={"assemblyai_timeout_seconds": 0.02})
    with pytest.raises(SpeechError, match="timed out"):
        asyncio.run(AssemblyAIStream(value).transcribe(b"\x00\x01" * 1600, 100))
    assert socket.closed and json.loads(socket.sent[-1]) == {"type": "Terminate"}


@pytest.mark.parametrize("words", [[{"start": -1, "end": 50}], [{"start": 40, "end": 10}], [{"start": True, "end": 20}], [{"start": 0, "end": float("inf")}], ["invalid"]])
def test_invalid_provider_timestamps_are_rejected(words):
    with pytest.raises(SpeechError):
        final_turn({"transcript": "Fictional", "words": words}, 100)


def test_worker_checks_configuration_before_running_two_channels(monkeypatch):
    from app.core.config import get_settings
    from app.modules.interviews.room.transcript_worker import TranscriptWorker
    monkeypatch.setattr(get_settings(), "interview_transcription_concurrency", 2)
    state = {"ready": False, "active": 0, "peak": 0}
    class Recognizer:
        def prepare(self): state["ready"] = True
    worker = TranscriptWorker(None, Recognizer())
    worker.recover = lambda: None
    async def check():
        stop, both = asyncio.Event(), asyncio.Event()
        async def run_one():
            assert state["ready"]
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


@pytest.mark.parametrize("model", ["universal-3-6-pro", "universal-3-5-pro", "universal-streaming-english", "universal-streaming-multilingual"])
def test_configured_universal_model_controls_request_and_handshake(monkeypatch, model):
    from urllib.parse import parse_qs, urlsplit
    socket = Socket(begin={"type": "Begin", "configuration": {"model": model}})
    calls = install(monkeypatch, socket)
    monkeypatch.setenv("ASSEMBLYAI_SPEECH_MODEL", model)
    selected = settings()
    assert selected.assemblyai_speech_model == model
    assert SpeechRecognizer(selected).transcribe(audio()) == []
    parameters = parse_qs(urlsplit(calls[0][0]).query)
    assert parameters["speech_model"] == [model]
    assert ("format_turns" in parameters) == model.startswith("universal-streaming-")
    assert ("language_detection" in parameters) == (model != "universal-streaming-english")
    assert json.loads(socket.sent[-1]) == {"type": "Terminate"}


@pytest.mark.parametrize("model", ["universal-2", "whisper-rt", "not-a-model"])
def test_unsupported_streaming_model_fails_configuration_validation(model):
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        settings(assemblyai_speech_model=model)


@pytest.mark.parametrize("model", ["universal-3-6-pro", "universal-3-5-pro"])
@pytest.mark.parametrize("language", ["auto", "en"])
def test_universal_pro_language_setting_controls_provider_steering(monkeypatch, model, language):
    from urllib.parse import parse_qs, urlsplit
    socket = Socket(begin={"type": "Begin", "configuration": {"model": model}})
    calls = install(monkeypatch, socket)
    monkeypatch.setenv("ASSEMBLYAI_SPEECH_MODEL", model)
    monkeypatch.setenv("ASSEMBLYAI_LANGUAGE", language)
    selected = settings()
    assert selected.assemblyai_language == language
    assert SpeechRecognizer(selected).transcribe(audio()) == []
    parameters = parse_qs(urlsplit(calls[0][0]).query)
    assert parameters["speech_model"] == [model]
    if language == "en":
        assert json.loads(parameters["language_codes"][0]) == ["en"]
    else:
        assert "language_codes" not in parameters


def test_english_only_model_needs_no_language_steering(monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    model = "universal-streaming-english"
    socket = Socket(begin={"type": "Begin", "configuration": {"model": model}})
    calls = install(monkeypatch, socket)
    assert SpeechRecognizer(settings(assemblyai_speech_model=model, assemblyai_language="en")).transcribe(audio()) == []
    parameters = parse_qs(urlsplit(calls[0][0]).query)
    assert "language_codes" not in parameters and "language_detection" not in parameters


def test_multilingual_model_rejects_unsupported_language_steering_before_upload(monkeypatch):
    calls = install(monkeypatch, Socket())
    selected = settings(assemblyai_speech_model="universal-streaming-multilingual", assemblyai_language="en")
    with pytest.raises(SpeechError, match="English language steering requires"):
        SpeechRecognizer(selected).transcribe(audio())
    assert calls == []


def test_unknown_language_setting_fails_configuration_validation(monkeypatch):
    from pydantic import ValidationError
    monkeypatch.setenv("ASSEMBLYAI_LANGUAGE", "english")
    with pytest.raises(ValidationError):
        settings()
