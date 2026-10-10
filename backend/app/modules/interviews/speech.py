import io
import wave
from app.core.config import get_settings


class SpeechRecognizer:
    def __init__(self, settings=None):
        self.settings = settings or get_settings()
        self.model = None

    def prepare(self):
        if self.model is None:
            from faster_whisper import WhisperModel
            self.model = WhisperModel(self.settings.interview_transcription_model, device="cpu", compute_type="int8", cpu_threads=2,
                                      download_root=self.settings.interview_model_cache, local_files_only=False)

    def transcribe(self, audio):
        import numpy as np
        self.prepare()
        with wave.open(io.BytesIO(audio), "rb") as source:
            samples = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
        segments, info = self.model.transcribe(samples, beam_size=1, vad_filter=True, condition_on_previous_text=False,
                                              language=None, no_speech_threshold=0.6)
        return [{"text": segment.text.strip(), "start_ms": round(segment.start * 1000), "end_ms": round(segment.end * 1000)} for segment in segments if segment.text.strip()]


if __name__ == "__main__":
    SpeechRecognizer().prepare()
    print("Local interview speech model is ready")
