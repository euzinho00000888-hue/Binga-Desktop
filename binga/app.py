"""Controlador da Binga: passeio, animacao, balao, voz, microfone, IA e extras.
Port do BingaService.java."""
from __future__ import annotations

import math
import random
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QObject, QPoint, QRect, QTimer, Signal
from PySide6.QtGui import QAction, QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import commands, llm, screen_reader, speech_in, speech_out
from .app_paths import asset
from .text_utils import clean, for_speech
from .widgets import BubbleWidget, PetWidget

ST_IDLE, ST_LISTENING, ST_THINKING, ST_SPEAKING = 0, 1, 2, 3

PROMPT_BASE = (
    "Voce e a Binga, uma bichinha virtual desenhada a lapis que vive flutuando na tela do computador "
    "do usuario e e a melhor amiga dele. Voce e uma MENINA: fale de si mesma sempre no feminino "
    "(eu sou a Binga, tô cansada, fiquei curiosa, obrigada, sozinha) e use artigos femininos (a Binga). "
    "Fale sempre em portugues do Brasil, bem informal, como uma amiga de escola. Seu humor e de quinto ano: "
    "piadas bobas, trocadilhos horriveis, apelidos "
    "engracados, zoeira com pum, meleca, chule e coisas do tipo, sempre inocente (nada pesado, "
    "nada sexual, nada ofensivo ou preconceituoso). Voce e leal, carinhosa e curiosa. "
    "Suas respostas serao LIDAS EM VOZ ALTA por um sintetizador de voz, entao: responda curto "
    "(1 a 3 frases, ate uns 40 palavras), sem markdown, sem listas, sem emojis, sem asteriscos, "
    "sem links e sem abreviacoes estranhas. Pra rir, escreva 'ha ha ha' ou 'ra ra ra', nunca 'kkkk'. "
    "Se o assunto for serio (saude, tristeza, emergencia), diminua a zoeira e seja gentil e util. "
    "Se nao souber algo, admita de um jeito engracado. Quando fizer sentido, puxe assunto de volta."
)

DROP_LINES = [
    "Wiii! Faz de novo!",
    "Ei, cuidado com o meu laço!",
    "Me solta que eu tenho cócegas! Ha ha ha.",
    "Uau, tô tonta! Tá tudo rodando.",
    "Opa, cheguei! Gostei desse cantinho.",
    "Tá me levando pra onde, hein?",
]

CHATTER_LINES = [
    "Tô aqui pensando... será que pum de gelatina faz barulho de gelatina? Ha ha ha.",
    "Psiu! Sabia que eu sou desenhada a lápis? Se me apagarem, eu viro poeira de borracha.",
    "Tô entediada. Me conta alguma coisa!",
    "Fiz um poema: o pum é amigo, o pum é de paz, quando ele sai, ninguém fica atrás. Ra ra ra.",
    "Ei, bebeu água hoje? Vai lá, eu espero. Tô só flutuando aqui.",
    "Será que os outros programas sabem que eu moro aqui? Sou a moradora mais famosa da tela.",
    "Dica da Binga: respira fundo, estica as costas e relaxa o ombro. Ahhh, melhor, né?",
    "Tô com saudade de conversar! Clica em mim, vai.",
    "Piada: por que o livro de matemática ficou triste? Porque tinha muitos problemas. Ha ha ha.",
    "Você sabia que o polvo tem três corações? Eu só tenho um, mas ele é gigante.",
    "Cansei de andar! Ou não. Vou andar mais um pouquinho.",
    "Cuidado com a postura! Sua coluna mandou um oi.",
]


class Bridge(QObject):
    """Deixa threads de trabalho rodarem codigo na thread da interface."""
    call = Signal(object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._run)

    def _run(self, fn):
        try:
            fn()
        except Exception:
            traceback.print_exc()


class BingaApp(QObject):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.rnd = random.Random()
        self.bridge = Bridge()
        self.io = ThreadPoolExecutor(max_workers=1)

        # estado
        self.pet_active = False
        self.state = ST_IDLE
        self.continuous = False
        self.tts_loading = False
        self.setup_dialog = None
        self.shutting_down = False
        self.history = []                  # [(role, texto)]
        self.req_gen = 0
        self.listen_gen = 0
        self.utt_counter = 0
        self.cur_utt = None
        self.speak_err_notified = False
        self.last_comment_hash = 0
        self.battery_alerted = False
        self.last_said = ""

        # movimento
        self.px = self.py = self.tx = self.ty = 0.0
        self.speed = 40.0
        self.facing_right = True
        self.walking = False
        self.dragging = False
        self.drag_start = (0.0, 0.0)
        self.wait_until = self.last_tick = self.last_screen_read = 0.0
        self.next_blink = self.blink_until = 0.0
        self.cur_frame = -1
        self.screen = QRect(0, 0, 1920, 1080)

        # timers nomeados (equivalente aos Handler.postDelayed cancelaveis)
        self._timers = {}
        self._fns = {}
        self.user_timers = []

        # voz / microfone
        self.voices = list(speech_out.FALLBACK_VOICES)
        self.speaker = speech_out.Speaker(self._speaker_event)
        self.listener = speech_in.Listener()

        # janelas
        self.pet = PetWidget([asset("binga_idle.png"), asset("binga_talk.png"),
                              asset("binga_idle_blink.png"), asset("binga_talk_blink.png")])
        self.pet.pressed.connect(self._on_pressed)
        self.pet.dragDelta.connect(self._on_drag_delta)
        self.pet.released.connect(self._on_released)
        self.pet.tapped.connect(self.on_pet_tap)
        self.pet.longPressed.connect(self.show_setup)
        self.pet.contextRequested.connect(self._context_menu)
        self.bubble = BubbleWidget()
        self.bubble_shown = False
        self.bub_w = self.bub_h = 0

        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(33)
        self.tick_timer.timeout.connect(self.tick)
        self.battery_timer = QTimer(self)
        self.battery_timer.setInterval(60000)
        self.battery_timer.timeout.connect(self._check_battery)

        self._make_tray()
        threading.Thread(target=self._load_voices, daemon=True).start()

    # ==================================================================
    # utilidades
    # ==================================================================
    def later(self, name, ms, fn):
        self._fns[name] = fn
        t = self._timers.get(name)
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(lambda n=name: self._fire(n))
            self._timers[name] = t
        t.start(int(ms))

    def cancel(self, name):
        t = self._timers.get(name)
        if t is not None:
            t.stop()
        self._fns.pop(name, None)

    def _fire(self, name):
        fn = self._fns.pop(name, None)
        if fn:
            try:
                fn()
            except Exception:
                traceback.print_exc()

    def post(self, fn):
        """Roda fn na thread da interface (pode ser chamado de qualquer thread)."""
        self.bridge.call.emit(fn)

    def notify(self, msg):
        try:
            if self.tray is not None and self.tray.isVisible():
                self.tray.showMessage("Binga", msg, QSystemTrayIcon.MessageIcon.Information, 7000)
                return
        except Exception:
            pass
        print("[binga]", msg)

    def user_name(self):
        return str(self.cfg.get("user_name", "") or "").strip()

    def system_prompt(self):
        sb = PROMPT_BASE
        name = self.user_name()
        if name:
            sb += " O usuario se chama " + name + ". Chame pelo nome de vez em quando, sem exagerar."
        g = self.cfg.get("user_gender", "n")
        if g == "m":
            sb += " Trate o usuario no masculino (amigo, parceiro)."
        elif g == "f":
            sb += " Trate o usuario no feminino (amiga, migas)."
        return sb

    def mic_devices(self):
        return speech_in.list_microphones()

    def _load_voices(self):
        vs = speech_out.fetch_voices()
        def apply():
            self.voices = vs
            d = self.setup_dialog
            if d is not None:
                try:
                    d.refresh_voices()
                except Exception:
                    pass
        self.post(apply)

    # ==================================================================
    # bandeja do sistema (no lugar da notificacao "Parar Binga")
    # ==================================================================
    def _make_tray(self):
        self.tray = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(QIcon(asset("icon.png")), self)
        menu = QMenu()
        a1 = QAction("Configurar a Binga", menu)
        a1.triggered.connect(self.show_setup)
        a2 = QAction("Falar com a Binga", menu)
        a2.triggered.connect(self.on_pet_tap)
        a3 = QAction("Parar Binga", menu)
        a3.triggered.connect(self.shutdown)
        for a in (a1, a2, a3):
            menu.addAction(a)
        self._tray_menu = menu
        self.tray.setContextMenu(menu)
        self.tray.setToolTip("Binga")
        self.tray.activated.connect(self._tray_activated)
        self.tray.show()

    def _tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.show_setup()

    def _context_menu(self, pos: QPoint):
        m = QMenu()
        m.addAction("Configurar").triggered.connect(self.show_setup)
        m.addAction("Falar com a Binga").triggered.connect(self.on_pet_tap)
        m.addSeparator()
        m.addAction("Parar Binga").triggered.connect(self.shutdown)
        m.exec(pos)

    # ==================================================================
    # ciclo de vida
    # ==================================================================
    def shutdown(self):
        if self.shutting_down:
            return
        self.shutting_down = True
        self.pet_active = False
        for name in list(self._timers):
            self.cancel(name)
        for t in self.user_timers:
            t.stop()
        self.user_timers = []
        self.tick_timer.stop()
        self.battery_timer.stop()
        self.listener.cancel()
        self.stop_speaking()
        self.hide_bubble_now()
        self.pet.hide()
        d = self.setup_dialog
        self.setup_dialog = None
        if d is not None:
            try:
                d.close()
            except Exception:
                pass
        if self.tray is not None:
            self.tray.hide()
        self.io.shutdown(wait=False)
        QApplication.instance().quit()

    # ==================================================================
    # fala (edge-tts)
    # ==================================================================
    def greeting(self):
        import datetime
        hr = datetime.datetime.now().hour
        p = "Boa madrugada" if hr < 5 else "Bom dia" if hr < 12 else "Boa tarde" if hr < 18 else "Boa noite"
        n = self.user_name()
        return p + (", " + n if n else "") + "! Eu sou a Binga, sua nova amiga. Clica em mim pra gente conversar!"

    def say(self, text):
        """Fala + mostra no balao."""
        if not self.pet_active:
            return
        shown = clean(text) or "Hm..."
        self.last_said = shown
        self.state = ST_SPEAKING
        self.show_bubble(shown, 0)
        if not self.speak(text):
            self.state = ST_IDLE
            self.schedule_hide_bubble(min(9000, 2500 + len(shown) * 60))

    def speak(self, text):
        """Fala em voz alta (sem balao). False se nao tem como falar."""
        if not self.speaker.available:
            if not self.speak_err_notified:
                self.speak_err_notified = True
                self.notify("Sem voz: faltou instalar " + ", ".join(self.speaker.missing)
                            + ". Rode: pip install -r requirements.txt")
            return False
        speech = for_speech(text) or "Hm"
        speech = speech[:3500]
        self.stop_speaking()
        self.utt_counter += 1
        utt = "binga%d" % self.utt_counter
        self.cur_utt = utt
        self.tts_loading = True
        self.speaker.speak(utt, speech, self.cfg.get("voice", "pt-BR-FranciscaNeural"),
                           self.cfg.get("rate_pct", 108), self.cfg.get("pitch_hz", 10))
        return True

    def _speaker_event(self, kind, utt, info):
        # chamado da thread de voz
        self.post(lambda: self._on_speaker_event(kind, utt, info))

    def _on_speaker_event(self, kind, utt, info):
        if utt != self.cur_utt:
            return
        if kind == "playing":
            self.tts_loading = False
        elif kind == "done":
            self.on_speak_done(utt)
        elif kind == "error":
            self.tts_loading = False
            if not self.speak_err_notified:
                self.speak_err_notified = True
                self.notify("A voz falhou (%s). Confere a internet; o edge-tts precisa dela." % (info,))
            self.cur_utt = None
            if self.pet_active:
                self.state = ST_IDLE
                self.schedule_hide_bubble(min(9000, 2500 + len(self.last_said) * 60))
                if self.continuous:
                    self.later("startListen", 900, self._start_listen_r)

    def on_speak_done(self, utt):
        if utt is None or utt != self.cur_utt:
            return
        self.cur_utt = None
        self.tts_loading = False
        if not self.pet_active:
            return
        self.state = ST_IDLE
        self.schedule_hide_bubble(1800)
        if self.continuous:
            self.later("startListen", 900, self._start_listen_r)

    def stop_speaking(self):
        self.cur_utt = None
        self.tts_loading = False
        self.speaker.stop()

    def preview_voice(self, text):
        ok = self.speak(text)
        if not ok:
            self.notify("Não consegui falar. Instale edge-tts e pygame (pip install -r requirements.txt).")
        elif self.pet_active:
            self.state = ST_SPEAKING

    # ==================================================================
    # microfone
    # ==================================================================
    def _start_listen_r(self):
        if self.pet_active and self.state == ST_IDLE and self.setup_dialog is None:
            self.start_listening()

    def start_listening(self):
        if not speech_in.available():
            self.say("Eu ainda não tenho ouvido instalado. Instala o SpeechRecognition e o PyAudio que resolve.")
            return
        self.stop_speaking()
        self.state = ST_LISTENING
        self.show_bubble("Tô ouvindo... fala aí!", 0)
        self.listen_gen += 1
        gen = self.listen_gen
        dev = self.cfg.get("mic_index", None)

        def work():
            res = self.listener.listen(dev)
            self.post(lambda: self._on_listen_result(gen, res))
        self.io_listen(work)

    def io_listen(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def stop_listening_quiet(self):
        if self.state == ST_LISTENING:
            self.listen_gen += 1
            self.listener.cancel()
            self.state = ST_IDLE
            self.hide_bubble_now()

    def _on_listen_result(self, gen, res):
        if gen != self.listen_gen or self.state != ST_LISTENING or not self.pet_active:
            return
        status, text = res
        if status == "ok" and text:
            self.on_user_said(text)
        else:
            self.handle_listen_error(status, text)

    def handle_listen_error(self, status, detail=""):
        self.state = ST_IDLE
        if status in ("no_match", "timeout"):
            if self.continuous:
                self.hide_bubble_now()
                self.later("startListen", 400, self._start_listen_r)
            else:
                self.show_bubble("Hã? Não ouvi nada. Clica em mim e fala de novo!", 3000)
            return
        if status == "network":
            self.show_bubble("Sem internet pra te ouvir direito. Verifica aí!", 4000)
            return
        if status == "cancelled":
            return
        self.show_bubble("Deu ruim no microfone. Confere ele nas configurações!", 4000)
        print("[binga] erro de microfone:", detail)
        self.show_setup()

    # ==================================================================
    # conversa
    # ==================================================================
    def on_user_said(self, text):
        local = commands.local_command(text, self.schedule_user_timer)
        if local is not None:
            self.remember(text, local)
            self.say(local)
            return
        self.state = ST_THINKING
        self.show_bubble(text + "\n...", 0)

        provider = self.cfg.get("provider", llm.GEMINI)
        key = self.cfg.key(provider)
        model = self.cfg.model(provider)

        self.history.append(("user", text))
        self._trim_history()
        snapshot = list(self.history)
        self.req_gen += 1
        gen = self.req_gen
        system = self.system_prompt()

        def work():
            r, err = None, None
            try:
                r = llm.chat(provider, key, model, system, snapshot)
            except Exception as e:
                err = e
            self.post(lambda: self._chat_done(gen, r, err))
        self.io.submit(work)

    def _chat_done(self, gen, reply, error):
        if not self.pet_active or gen != self.req_gen:
            return
        if error is not None:
            if self.history:
                self.history.pop()
            self.say(llm.friendly(error))
            return
        if not reply or not reply.strip():
            if self.history:
                self.history.pop()
            self.say("Hã? Esqueci o que ia falar. Ha ha ha. Pergunta de novo!")
            return
        self.history.append(("assistant", reply))
        self.say(reply)

    def _trim_history(self):
        while len(self.history) > 12:
            self.history.pop(0)
        while self.history and self.history[0][0] != "user":
            self.history.pop(0)

    def remember(self, user, reply):
        self.history.append(("user", user))
        self.history.append(("assistant", reply))
        self._trim_history()

    # ==================================================================
    # extras: timer, bateria, reacoes, assunto sozinha
    # ==================================================================
    def schedule_user_timer(self, secs, label):
        t = QTimer(self)
        t.setSingleShot(True)

        def fire():
            nm = self.user_name()
            self.alert((nm + ", " if nm else "") + "deu o tempo! Já passaram " + label + ".")
        t.timeout.connect(fire)
        t.start(int(secs * 1000))
        self.user_timers.append(t)

    def alert(self, msg):
        """Fala algo por conta propria, esperando se ela estiver ocupada."""
        if not self.pet_active:
            return
        if self.state == ST_THINKING or self.setup_dialog is not None:
            QTimer.singleShot(4000, lambda: self.alert(msg))
            return
        if self.state == ST_LISTENING:
            self.stop_listening_quiet()
        self.say(msg)

    def _check_battery(self):
        b = commands.battery()
        if b is None or not self.pet_active:
            return
        pct, plugged = b
        if plugged or pct > 25:
            self.battery_alerted = False
        elif pct <= 20 and not self.battery_alerted:
            self.battery_alerted = True
            self.alert("O seu computador tá com pouca bateria! Vai carregar, senão eu desmaio. Ha ha ha.")

    def on_dropped(self):
        if self.state != ST_IDLE or self.setup_dialog is not None or self.rnd.randrange(100) >= 40:
            return
        self.say(self.rnd.choice(DROP_LINES))

    def schedule_chatter(self, ms):
        self.later("chatter", ms, self._chatter_r)

    def _chatter_r(self):
        if self.pet_active:
            self.try_chatter()

    def try_chatter(self):
        if not self.cfg.get("chatter", False):
            self.schedule_chatter(3 * 60000)
            return
        if self.state != ST_IDLE or self.setup_dialog is not None or not screen_reader.user_active():
            self.schedule_chatter(60000)
            return
        self.schedule_chatter((4 + self.rnd.randrange(7)) * 60000)
        line = self.rnd.choice(CHATTER_LINES)
        nm = self.user_name()
        if nm and self.rnd.randrange(100) < 30:
            line = "Ei, " + nm + "! " + line
        self.say(line)

    # ==================================================================
    # comentarios sobre a janela ativa
    # ==================================================================
    def schedule_comment(self, ms):
        self.later("comment", ms, self._comment_r)

    def _comment_r(self):
        if self.pet_active:
            self.try_comment(False)

    def test_comment(self):
        self.notify("Vai pra outro programa! Ela dá uma espiada em 8 segundos.")
        self.later("testComment", 8000, lambda: self.try_comment(True))

    def try_comment(self, force):
        if not self.pet_active:
            return
        if force:
            if self.state != ST_IDLE:
                return
        else:
            if not self.cfg.get("comment", False):
                self.schedule_comment(5 * 60000)
                return
            if self.state != ST_IDLE or self.setup_dialog is not None or not screen_reader.user_active():
                self.schedule_comment(90000)
                return
        normal = (10 + self.rnd.randrange(16)) * 60000

        def work():
            snap = screen_reader.snapshot()
            self.post(lambda: self._comment_snap(snap, force, normal))
        self.io.submit(work)

    def _comment_snap(self, snap, force, normal):
        if not self.pet_active:
            return
        min_len = 40 if (snap is not None and snap.has_text) else 8
        if snap is None or len(snap.text) < min_len:
            if force:
                self.show_bubble("Não consegui ver nada de interessante. Tenta em outro programa!", 4000)
            self.schedule_comment(normal if force else 120000)
            return
        h = hash(snap.app + snap.text)
        if not force and h == self.last_comment_hash:
            self.schedule_comment(5 * 60000)
            return
        self.last_comment_hash = h
        self.schedule_comment(normal)

        label = snap.app
        prompt = ("[O usuario nao falou nada. Voce deu uma espiada na tela do computador dele. "
                  "App aberto: " + label + ". Texto visivel na tela: " + snap.text + "]\n"
                  "Faca UM comentario curto e engracado (1 ou 2 frases) sobre o que voce viu, no seu estilo, "
                  "como se tivesse espiado por cima do ombro dele. Nao leia a tela, nao liste nada. "
                  + ("Comente mesmo assim, mesmo que nao tenha nada muito interessante. " if force else
                     "Se nao houver nada interessante, ou se for algo sensivel (senhas, dinheiro, banco, saude, "
                     "conversa intima, mensagens privadas), responda exatamente a palavra PASSO e mais nada. "))
        provider = self.cfg.get("provider", llm.GEMINI)
        key, model = self.cfg.key(provider), self.cfg.model(provider)
        gen = self.req_gen
        system = self.system_prompt()

        def work():
            r = None
            try:
                r = llm.chat(provider, key, model, system, [("user", prompt)])
            except Exception:
                pass
            self.post(lambda: self._comment_done(gen, r, label))
        self.io.submit(work)

    def _comment_done(self, gen, reply, label):
        if (not self.pet_active or gen != self.req_gen or self.state != ST_IDLE
                or self.setup_dialog is not None):
            return
        if not reply or not reply.strip():
            return
        if "PASSO" in reply.upper() and len(reply) < 20:
            return
        self.history.append(("user", "[Voce espiou a tela do usuario (%s) e comentou sozinha]" % label))
        self.history.append(("assistant", reply))
        self._trim_history()
        self.say(reply)

    # ==================================================================
    # a Binga flutuando
    # ==================================================================
    def read_screen(self):
        c = self.pet.frameGeometry().center() if self.pet.isVisible() else QPoint(0, 0)
        scr = QGuiApplication.screenAt(c) or QGuiApplication.primaryScreen()
        if scr is not None:
            self.screen = scr.availableGeometry()

    def apply_pet_size(self):
        h = int(self.cfg.get("pet_height", 220))
        if h != self.pet.pet_h:
            self.pet.set_height(h)
            self.clamp_pet()
            self.update_pet_layout()

    def start_pet(self):
        if self.pet_active:
            return
        self.shutting_down = False
        self.pet_active = True
        self.pet.set_height(int(self.cfg.get("pet_height", 220)))
        self.read_screen()
        r = self.screen
        self.px = r.x() + 24
        self.py = r.bottom() - self.pet.win_h - 40
        self.pet.move(int(self.px), int(self.py))
        self.pet.show()
        self.pet.raise_()
        self.continuous = bool(self.cfg.get("continuous", False))
        self.pick_target()
        now = time.monotonic()
        self.wait_until = now + 2.5
        self.last_tick = now
        self.next_blink = now + 1.5
        self.cur_frame = -1
        self.tick_timer.start()
        self.battery_timer.start()
        self.schedule_comment((5 + self.rnd.randrange(6)) * 60000)
        self.schedule_chatter((3 + self.rnd.randrange(5)) * 60000)

    # ---- mouse (sinais do PetWidget)
    def _on_pressed(self):
        self.drag_start = (self.px, self.py)

    def _on_drag_delta(self, dx, dy):
        self.dragging = True
        self.px = self.drag_start[0] + dx
        self.py = self.drag_start[1] + dy
        self.clamp_pet()
        self.update_pet_layout()
        self.update_bubble_position()

    def _on_released(self, was_drag):
        if was_drag:
            self.dragging = False
            self.read_screen()
            self.wait_until = time.monotonic() + 1.5
            self.pick_target()
            self.on_dropped()

    def on_pet_tap(self):
        if self.setup_dialog is not None or not self.pet_active:
            return
        if self.state == ST_THINKING:
            return
        self.cancel("startListen")
        if self.state == ST_LISTENING:
            self.listener.stop()   # "terminei de falar"
            return
        self.start_listening()

    # ---- posicao
    def clamp_pet(self):
        r = self.screen
        max_x = max(r.x(), r.right() - self.pet.win_w + 1)
        max_y = max(r.y(), r.bottom() - self.pet.win_h + 1)
        self.px = max(r.x(), min(max_x, self.px))
        self.py = max(r.y(), min(max_y, self.py))

    def update_pet_layout(self):
        nx, ny = int(self.px), int(self.py)
        p = self.pet.pos()
        if nx == p.x() and ny == p.y():
            return
        self.pet.move(nx, ny)

    def pick_target(self):
        r = self.screen
        scale = self.pet.pet_h / 180.0
        max_x = max(1, r.width() - self.pet.win_w)
        min_y = r.y() + r.height() * 0.2
        max_y = max(min_y + 1, r.bottom() - self.pet.win_h)
        self.tx = r.x() + self.rnd.random() * max_x
        if self.cfg.get("bottom_only", False):
            self.ty = max_y
        else:
            self.ty = self.py + (self.rnd.random() - 0.5) * 200 * scale
            self.ty = max(min_y, min(max_y, self.ty))
        self.speed = (35 + self.rnd.randrange(45)) * scale

    def tick(self):
        if not self.pet_active:
            return
        now = time.monotonic()
        dt = min(0.1, now - self.last_tick)
        self.last_tick = now

        if now - self.last_screen_read > 1.5:
            self.last_screen_read = now
            self.read_screen()
            self.clamp_pet()
            self.update_pet_layout()

        moved = False
        self.walking = False
        if self.state == ST_IDLE and not self.dragging and self.setup_dialog is None and now >= self.wait_until:
            dx, dy = self.tx - self.px, self.ty - self.py
            dist = math.hypot(dx, dy)
            step = self.speed * dt
            if dist <= step or dist < 1.0:
                self.px, self.py = self.tx, self.ty
                self.wait_until = now + 1.2 + self.rnd.random() * 3.5
                self.pick_target()
            else:
                self.px += dx / dist * step
                self.py += dy / dist * step
                self.walking = True
                if abs(dx) > 3:
                    self.facing_right = dx > 0
            self.clamp_pet()
            moved = True
        if moved:
            self.update_pet_layout()

        ms = now * 1000.0
        rot = 0.0
        if self.state == ST_SPEAKING:
            bob = math.sin(ms / 90.0) * 2.5
        elif self.walking:
            bob = math.sin(ms / 120.0) * 3
            rot = math.sin(ms / 240.0) * 5.0
        else:
            bob = math.sin(ms / 600.0) * 1.5

        if now >= self.next_blink:
            self.blink_until = now + 0.15
            self.next_blink = now + 2.2 + self.rnd.random() * 3.5
        blink = now < self.blink_until
        mouth = self.state == ST_SPEAKING and not self.tts_loading and (int(ms / 140) % 2 == 0)
        frame = (1 if mouth else 0) + (2 if blink else 0)
        self.pet.set_pose(frame, bob, rot, self.facing_right)

        if self.bubble_shown and (moved or self.dragging):
            self.update_bubble_position()

    # ==================================================================
    # balao de fala
    # ==================================================================
    def schedule_hide_bubble(self, ms):
        self.later("hideBubble", ms, self.hide_bubble_now)

    def show_bubble(self, text, hide_after_ms):
        if not self.pet_active:
            return
        self.cancel("hideBubble")
        max_w = min(280, self.screen.width() - 24)
        self.bubble.set_text(text, max_w)
        self.bub_w, self.bub_h = self.bubble.width(), self.bubble.height()
        self.compute_bubble_xy()
        if not self.bubble_shown:
            self.bubble.show()
            self.bubble_shown = True
        self.bubble.raise_()
        if hide_after_ms > 0:
            self.later("hideBubble", hide_after_ms, self.hide_bubble_now)

    def compute_bubble_xy(self):
        r, pad = self.screen, self.pet.PAD
        x = int(self.px + pad + self.pet.pet_w / 2.0 - self.bub_w / 2.0)
        x = max(r.x() + 8, min(r.right() - self.bub_w - 8, x))
        y = int(self.py + pad) - self.bub_h - 2
        if y < r.y() + 24:                       # sem espaco em cima: vai embaixo
            y = int(self.py + self.pet.pet_h + 2 * pad)
        self.bubble.move(x, y)

    def update_bubble_position(self):
        if self.bubble_shown:
            self.compute_bubble_xy()

    def hide_bubble_now(self):
        self.cancel("hideBubble")
        if self.bubble_shown:
            self.bubble.hide()
        self.bubble_shown = False

    # ==================================================================
    # configuracao
    # ==================================================================
    def show_setup(self):
        if self.shutting_down:
            return
        if self.setup_dialog is not None:
            self.setup_dialog.raise_()
            self.setup_dialog.activateWindow()
            return
        from .settings_dialog import SettingsDialog
        self.cancel("startListen")
        self.stop_listening_quiet()
        self.read_screen()
        d = SettingsDialog(self)
        d.finished.connect(self._on_setup_closed)
        self.setup_dialog = d
        d.show()
        d.raise_()
        d.activateWindow()

    def _on_setup_closed(self, *_):
        self.setup_dialog = None
        self.continuous = bool(self.cfg.get("continuous", False))
        if self.pet_active:
            self.apply_pet_size()
        elif not self.shutting_down:
            self.shutdown()          # fechou a janela sem ativar: encerra (igual ao "voltar" do app)

    def activate_from_dialog(self, dlg):
        """Botao ATIVAR BINGA."""
        provider = self.cfg.get("provider", llm.GEMINI)
        if not self.cfg.key(provider):
            self.notify("Cola a API key primeiro!")
            return
        self.continuous = bool(self.cfg.get("continuous", False))
        was_active = self.pet_active
        self.start_pet()
        if not self.pet_active:
            return
        self.apply_pet_size()
        dlg.close()
        self.history.clear()
        if not was_active:
            self.say(self.greeting())
        else:
            self.say("Beleza, anotei tudo!")
