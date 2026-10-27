import asyncio
import io
import math
import sys
import wave
from array import array
from app.core.config import get_settings
from app.integrations.assemblyai import AssemblyAIStream, SpeechError


class SpeechRecognizer:
    def __init__(self, settings=None):
        self.settings = settings or get_settings()

    def prepare(self):
        if not self.settings.assemblyai_api_key.get_secret_value().strip():
            raise SpeechError("Configure ASSEMBLYAI_API_KEY before using interview transcription")

    def transcribe(self, audio):
        self.prepare()
        with wave.open(io.BytesIO(audio), "rb") as source:
            if source.getnchannels() != 1 or source.getsampwidth() != 2 or source.getframerate() != 16000 or source.getcomptype() != "NONE":
                raise SpeechError("Use mono 16 kHz PCM WAV audio")
            frames = source.getnframes()
            pcm = source.readframes(frames)
            if not 1600 <= frames <= 160000 or len(pcm) != frames * 2:
                raise SpeechError("Use audio chunks between 0.1 and 10 seconds")
        samples = array("h", pcm)
        if sys.byteorder != "little":
            samples.byteswap()
        if math.sqrt(sum(value * value for value in samples) / len(samples)) / 32768 < 0.003:
            return []
        return asyncio.run(AssemblyAIStream(self.settings).transcribe(pcm, round(frames / 16)))
