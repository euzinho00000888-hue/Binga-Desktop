"""Voz da Binga: edge-tts (sintese) + pygame (reproducao)."""
from __future__ import annotations

import asyncio
import os
import tempfile
import threading
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

try:
    import edge_tts  # type: ignore
except Exception:  # pragma: no cover
    edge_tts = None

try:
    import pygame  # type: ignore
except Exception:  # pragma: no cover
    pygame = None

# (nome curto, rotulo, genero) - usada ate a lista real chegar da Microsoft
FALLBACK_VOICES = [
    ("pt-BR-FranciscaNeural", "Francisca", "Female"),
    ("pt-BR-ThalitaMultilingualNeural", "Thalita (multilíngue)", "Female"),
    ("pt-BR-ThalitaNeural", "Thalita", "Female"),
    ("pt-BR-AntonioNeural", "Antônio", "Male"),
]


def fetch_voices():
    """Vozes pt-BR do edge-tts (precisa de internet). Retorna lista como FALLBACK_VOICES."""
    if edge_tts is None:
        return list(FALLBACK_VOICES)
    try:
        vs = asyncio.run(edge_tts.list_voices())
        out = []
        for v in vs:
            if v.get("Locale") != "pt-BR":
                continue
            short = v["ShortName"]
            label = short.split("-", 2)[-1].replace("Neural", "").replace("Multilingual", " (multilíngue)")
            out.append((short, label.strip(), v.get("Gender", "")))
        out.sort(key=lambda x: (x[2] != "Female", x[1]))  # femininas primeiro
        return out or list(FALLBACK_VOICES)
    except Exception:
        return list(FALLBACK_VOICES)


class Speaker:
    """Fala em voz alta. Eventos (chamados de outra thread): 'playing', 'done', 'error'."""

    def __init__(self, on_event):
        self.on_event = on_event          # on_event(kind, utt, info)
        self.cur = None                   # utterance atual (id)
        self._lock = threading.Lock()
        self._mixer_ready = False
        self._loaded = None
        self.missing = []
        if edge_tts is None:
            self.missing.append("edge-tts")
        if pygame is None:
            self.missing.append("pygame")
        self.available = not self.missing

    # ------------------------------------------------------------------
    def speak(self, utt, text, voice, rate_pct, pitch_hz):
        self.cur = utt
        rate = "%+d%%" % (int(rate_pct) - 100)
        pitch = "%+dHz" % int(pitch_hz)
        threading.Thread(target=self._run, args=(utt, text, voice, rate, pitch), daemon=True).start()

    def stop(self):
        self.cur = None
        if pygame is None or not self._mixer_ready:
            return
        with self._lock:
            try:
                pygame.mixer.music.stop()
            except Exception:
                pass

    # ------------------------------------------------------------------
    async def _synth(self, text, voice, rate, pitch, path):
        comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
        await asyncio.wait_for(comm.save(path), 40)

    def _init_mixer(self):
        if not self._mixer_ready:
            pygame.mixer.init()
            self._mixer_ready = True

    def _run(self, utt, text, voice, rate, pitch):
        path = None
        try:
            fd, path = tempfile.mkstemp(suffix=".mp3", prefix="binga_")
            os.close(fd)
            asyncio.run(self._synth(text, voice, rate, pitch, path))
            if utt != self.cur:
                return
            if os.path.getsize(path) < 800:
                raise RuntimeError("audio vazio")
            with self._lock:
                if utt != self.cur:
                    return
                self._init_mixer()
                pygame.mixer.music.load(path)
                self._loaded = utt
                pygame.mixer.music.play()
            self.on_event("playing", utt, None)
            while utt == self.cur and pygame.mixer.music.get_busy():
                time.sleep(0.03)
            if utt == self.cur:
                self.on_event("done", utt, None)
        except Exception as e:
            if utt == self.cur:
                self.on_event("error", utt, e)
        finally:
            with self._lock:
                if self._loaded == utt:
                    try:
                        pygame.mixer.music.stop()
                        pygame.mixer.music.unload()
                    except Exception:
                        pass
                    self._loaded = None
            if path:
                try:
                    os.remove(path)
                except Exception:
                    pass
