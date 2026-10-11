import io
import wave
import threading
from unidecode import unidecode
from app.core.config import get_settings


class SpeechRecognizer:
    def __init__(self, settings=None):
        self.settings = settings or get_settings()
        self.model = None
        self.lock = threading.Lock()

    def prepare(self):
        if self.settings.interview_transcription_provider == "groq":
            if not self.settings.groq_api_key.get_secret_value():
                raise ValueError("Configure GROQ_API_KEY before using cloud transcription")
            return
        with self.lock:
            if self.model is None:
                from faster_whisper import WhisperModel
                self.model = WhisperModel(self.settings.interview_transcription_model, device="cpu", compute_type="int8",
                                          cpu_threads=self.settings.interview_transcription_threads,
                                          num_workers=self.settings.interview_transcription_concurrency,
                                          download_root=self.settings.interview_model_cache, local_files_only=False)

    def transcribe(self, audio):
        import numpy as np
        self.prepare()
        with wave.open(io.BytesIO(audio), "rb") as source:
            samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        if not len(samples) or float(np.sqrt(np.mean(samples ** 2))) < 0.003:
            return []
        language = None if self.settings.interview_transcription_language == "auto" else self.settings.interview_transcription_language
        if self.settings.interview_transcription_provider == "groq":
            return self.transcribe_cloud(audio, language, len(samples) / 16000)
        segments, info = self.model.transcribe(samples, task="transcribe", beam_size=3, temperature=0,
                                              vad_filter=True, vad_parameters={"min_silence_duration_ms": 400, "speech_pad_ms": 200},
                                              condition_on_previous_text=False, language=language, no_speech_threshold=0.6)
        return [{"text": unidecode(segment.text).strip(), "start_ms": round(segment.start * 1000), "end_ms": round(segment.end * 1000)}
                for segment in segments if segment.text.strip() and segment.no_speech_prob < 0.6]

    def transcribe_cloud(self, audio, language, duration):
        import httpx
        data = {"model": "whisper-large-v3-turbo", "response_format": "verbose_json", "temperature": "0"}
        if language:
            data["language"] = language
        with httpx.Client(timeout=20) as client:
            response = client.post("https://api.groq.com/openai/v1/audio/transcriptions",
                                   headers={"Authorization": "Bearer " + self.settings.groq_api_key.get_secret_value()},
                                   data=data, files={"file": ("audio.wav", audio, "audio/wav")})
            response.raise_for_status()
            value = response.json()
        return [{"text": unidecode(segment["text"]).strip(), "start_ms": round(max(0, segment["start"]) * 1000),
                 "end_ms": round(min(duration, segment["end"]) * 1000)}
                for segment in value.get("segments", []) if segment["text"].strip() and segment.get("no_speech_prob", 0) < 0.6]


if __name__ == "__main__":
    SpeechRecognizer().prepare()
    print("Local interview speech model is ready")
