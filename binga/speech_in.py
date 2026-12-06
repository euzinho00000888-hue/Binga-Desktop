"""Microfone: captura com deteccao simples de silencio + reconhecimento (Google, pt-BR)."""
from __future__ import annotations

import math
import threading
from array import array
from collections import deque

try:
    import speech_recognition as sr  # type: ignore
except Exception:  # pragma: no cover
    sr = None

MAX_WAIT_S = 7.0       # espera comecar a falar
SILENCE_END_S = 1.0    # silencio que encerra a frase
MAX_PHRASE_S = 25.0
LANG = "pt-BR"


def available() -> bool:
    return sr is not None


def list_microphones():
    """[(indice, nome)] dos dispositivos de entrada."""
    if sr is None:
        return []
    try:
        return list(enumerate(sr.Microphone.list_microphone_names()))
    except Exception:
        return []


def _rms(buf: bytes) -> float:
    a = array("h")
    a.frombytes(buf[: len(buf) - (len(buf) % 2)])
    if not a:
        return 0.0
    return math.sqrt(sum(x * x for x in a) / len(a))


def transcribe(audio) -> str:
    """Troque aqui se quiser outro reconhecedor (ex.: faster-whisper local)."""
    return sr.Recognizer().recognize_google(audio, language=LANG)


class Listener:
    """Uso: listen() bloqueia (chame numa thread). stop() = 'terminei de falar';
    cancel() = descarta tudo."""

    def __init__(self):
        self._stop = threading.Event()
        self._cancel = threading.Event()

    def stop(self):
        self._stop.set()

    def cancel(self):
        self._cancel.set()

    def listen(self, device_index=None):
        """Retorna (status, texto/erro). status: ok | no_match | timeout | network |
        mic_error | cancelled"""
        if sr is None:
            return "mic_error", "SpeechRecognition nao instalado"
        self._stop.clear()
        self._cancel.clear()
        try:
            mic = sr.Microphone(device_index=device_index, sample_rate=16000)
            with mic as source:
                stream = source.stream
                chunk, rate, width = source.CHUNK, source.SAMPLE_RATE, source.SAMPLE_WIDTH
                spc = chunk / float(rate)

                # calibra o ruido de fundo (~0.5 s)
                amb = []
                for _ in range(max(2, int(0.5 / spc))):
                    amb.append(_rms(stream.read(chunk)))
                    if self._cancel.is_set():
                        return "cancelled", ""
                ambient = sum(amb) / len(amb)
                thr = max(300.0, ambient * 2.5)

                preroll = deque(maxlen=max(1, int(0.4 / spc)))
                frames, speaking = [], False
                loud, silence, waited, total = 0, 0.0, 0.0, 0.0
                while True:
                    if self._cancel.is_set():
                        return "cancelled", ""
                    data = stream.read(chunk)
                    e = _rms(data)
                    if not speaking:
                        preroll.append(data)
                        waited += spc
                        loud = loud + 1 if e > thr else 0
                        if loud >= 2:
                            speaking = True
                            frames = list(preroll)
                            silence = 0.0
                        elif self._stop.is_set():
                            return "no_match", ""
                        elif waited >= MAX_WAIT_S:
                            return "timeout", ""
                    else:
                        frames.append(data)
                        total += spc
                        silence = 0.0 if e > thr else silence + spc
                        if silence >= SILENCE_END_S or total >= MAX_PHRASE_S or self._stop.is_set():
                            break
        except (OSError, AttributeError, ValueError) as ex:
            return "mic_error", str(ex)
        except Exception as ex:
            return "mic_error", str(ex)

        if self._cancel.is_set():
            return "cancelled", ""
        try:
            audio = sr.AudioData(b"".join(frames), rate, width)
            text = transcribe(audio).strip()
            return ("ok", text) if text else ("no_match", "")
        except sr.UnknownValueError:
            return "no_match", ""
        except sr.RequestError as ex:
            return "network", str(ex)
        except Exception as ex:
            return "network", str(ex)
