import asyncio
import json
import math
from urllib.parse import urlencode
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

TRANSCRIPTION_PROVIDER = "assemblyai"
STREAM_URL = "wss://streaming.assemblyai.com/v3/ws"


class SpeechError(Exception):
    pass


def final_turn(message, duration):
    text = message.get("transcript")
    if not isinstance(text, str) or len(text) > 3000:
        raise SpeechError("AssemblyAI returned an invalid transcript")
    if not text.strip():
        return None
    words = message.get("words") or []
    if not isinstance(words, list) or len(words) > 1000 or any(not isinstance(word, dict) for word in words):
        raise SpeechError("AssemblyAI returned invalid timestamps")
    start, end = (words[0].get("start"), words[-1].get("end")) if words else (0, duration)
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) for value in (start, end)) or start < 0 or end < start:
        raise SpeechError("AssemblyAI returned invalid timestamps")
    return {"text": text.strip(), "start_ms": min(duration, round(start)), "end_ms": min(duration, round(end))}


class AssemblyAIStream:
    def __init__(self, settings):
        self.settings = settings

    async def transcribe(self, pcm, duration):
        model = self.settings.assemblyai_speech_model
        parameters = {"sample_rate": 16000, "speech_model": model}
        if model.startswith("universal-streaming-"):
            parameters["format_turns"] = "true"
        if model != "universal-streaming-english":
            parameters["language_detection"] = "true"
        if self.settings.assemblyai_language == "en":
            if model.startswith("universal-3-"):
                parameters["language_codes"] = json.dumps(["en"])
            elif model != "universal-streaming-english":
                raise SpeechError("English language steering requires a Universal Pro or English-only speech model")
        query = urlencode(parameters)
        try:
            async with asyncio.timeout(self.settings.assemblyai_timeout_seconds):
                async with connect(STREAM_URL + "?" + query,
                    additional_headers={"Authorization": self.settings.assemblyai_api_key.get_secret_value()},
                    open_timeout=10, close_timeout=1, max_size=131072, max_queue=4, compression=None) as socket:
                    terminated = False
                    sender = receiver = None
                    try:
                        begin = json.loads(await socket.recv())
                        if begin.get("type") != "Begin" or begin.get("configuration", {}).get("model", model) != model:
                            raise SpeechError("AssemblyAI could not start the configured speech model")

                        async def send_audio():
                            nonlocal terminated
                            for offset in range(0, len(pcm), 3200):
                                frame = pcm[offset:offset + 3200]
                                frame += bytes(max(0, 1600 - len(frame)))
                                await socket.send(frame)
                                await asyncio.sleep(len(frame) / 32000)
                            terminated = True
                            await socket.send(json.dumps({"type": "Terminate"}))

                        sender = asyncio.create_task(send_audio())

                        async def receive_turns():
                            turns, partials = {}, set()
                            for _ in range(200):
                                message = json.loads(await socket.recv())
                                kind = message.get("type")
                                if kind == "Error":
                                    raise SpeechError("AssemblyAI rejected speech recognition; check account access and usage limits")
                                if kind == "Termination":
                                    if not terminated or partials:
                                        raise SpeechError("AssemblyAI did not finalize all speech; transcript has a gap")
                                    return [turns[key][1] for key in sorted(turns) if turns[key][1]]
                                if kind != "Turn":
                                    continue
                                order = message.get("turn_order")
                                if type(order) is not int or not 0 <= order < 50:
                                    raise SpeechError("AssemblyAI returned too many transcript turns")
                                if message.get("end_of_turn") is not True:
                                    if message.get("transcript") and order not in turns:
                                        partials.add(order)
                                    continue
                                partials.discard(order)
                                formatted = message.get("turn_is_formatted") is True
                                if order not in turns or formatted or not turns[order][0]:
                                    turns[order] = (formatted, final_turn(message, duration))
                            raise SpeechError("AssemblyAI response exceeded processing limits")

                        receiver = asyncio.create_task(receive_turns())
                        await asyncio.gather(sender, receiver)
                        return receiver.result()
                    finally:
                        tasks = [task for task in (sender, receiver) if task]
                        for task in tasks:
                            task.cancel()
                        await asyncio.gather(*tasks, return_exceptions=True)
                        if not terminated:
                            try:
                                await asyncio.wait_for(socket.send(json.dumps({"type": "Terminate"})), timeout=0.5)
                            except Exception:
                                pass
        except SpeechError:
            raise
        except InvalidStatus as error:
            message = "AssemblyAI connection was rejected; check its API key and account access"
            if error.response.status_code == 429:
                message = "AssemblyAI streaming limit reached; check account usage and concurrency"
            raise SpeechError(message) from None
        except TimeoutError:
            raise SpeechError("AssemblyAI recognition timed out; audio discarded with a transcript gap") from None
        except (ConnectionClosed, OSError, ValueError, TypeError, AttributeError):
            raise SpeechError("AssemblyAI speech recognition could not complete; check network and account settings") from None
