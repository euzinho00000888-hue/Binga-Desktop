"""Janela de configuracao (equivalente a janela flutuante do app)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QRadioButton, QScrollArea,
                               QSlider, QVBoxLayout, QWidget, QApplication)

from . import llm, speech_in
from .app_paths import asset

YELLOW = "#FFD23F"

QSS = """
QDialog, QWidget#body { background: #1E1E2C; }
QLabel { color: #DDDDEE; font-size: 13px; }
QLabel#title { color: #FFD23F; font-size: 26px; font-weight: bold; }
QLabel#sub { color: #9A9AB0; font-size: 13px; }
QLabel#sect { color: #DDDDEE; font-size: 14px; font-weight: bold; }
QLabel#help { color: #8A8AA0; font-size: 12px; }
QRadioButton, QCheckBox { color: #FFFFFF; font-size: 13px; }
QCheckBox#opt { color: #DDDDEE; }
QLineEdit, QComboBox { background: #2A2A3D; color: #FFFFFF; border: 1px solid #3E3E57;
                       border-radius: 8px; padding: 7px; font-size: 14px; }
QComboBox QAbstractItemView { background: #2A2A3D; color: #FFFFFF; selection-background-color: #4A4A66; }
QPushButton { background: #34344A; color: #FFFFFF; border: none; border-radius: 12px;
              padding: 11px; font-size: 14px; font-weight: bold; }
QPushButton:hover { background: #40405C; }
QPushButton#go { background: #FFD23F; color: #1A1A1A; font-size: 16px; padding: 14px; }
QPushButton#go:hover { background: #FFDD66; }
QPushButton#stop { background: #3A2430; color: #FF8A8A; }
QPushButton#close { background: transparent; color: #9A9AB0; }
QScrollArea { border: none; background: #1E1E2C; }
"""


def _label(text, name=None):
    l = QLabel(text)
    if name:
        l.setObjectName(name)
    l.setWordWrap(True)
    return l


class SettingsDialog(QDialog):
    def __init__(self, app):
        super().__init__(None)
        self.app = app
        self.cfg = app.cfg
        self.setWindowTitle("Binga")
        self.setWindowIcon(QIcon(asset("icon.png")))
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowCloseButtonHint)
        self.setStyleSheet(QSS)
        self.setMinimumWidth(400)

        self.cur = self.cfg.get("provider", llm.GEMINI)
        if self.cur not in [p[0] for p in llm.PROVIDERS]:
            self.cur = llm.GEMINI

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(scroll)
        body = QWidget()
        body.setObjectName("body")
        scroll.setWidget(body)
        col = QVBoxLayout(body)
        col.setContentsMargins(22, 18, 22, 18)
        col.setSpacing(6)

        # ---- cabecalho
        head = QHBoxLayout()
        logo = QLabel()
        pm = QPixmap(asset("binga_idle.png")).scaledToHeight(90, Qt.TransformationMode.SmoothTransformation)
        logo.setPixmap(pm)
        head.addWidget(logo)
        tv = QVBoxLayout()
        tv.addWidget(_label("Binga", "title"))
        tv.addWidget(_label("sua amiga virtual zoeira", "sub"))
        head.addLayout(tv)
        head.addStretch(1)
        col.addLayout(head)

        # ---- IA
        col.addSpacing(8)
        col.addWidget(_label("Qual IA vai ser o cérebro dela?", "sect"))
        row = QHBoxLayout()
        self.prov_group = QButtonGroup(self)
        for i, (pid, name, _url) in enumerate(llm.PROVIDERS):
            rb = QRadioButton(name)
            self.prov_group.addButton(rb, i)
            row.addWidget(rb)
        col.addLayout(row)
        self.key_et = QLineEdit()
        self.key_et.setPlaceholderText("Cole sua API key aqui")
        self.key_et.setEchoMode(QLineEdit.EchoMode.Password)
        col.addWidget(self.key_et)
        self.key_help = _label("", "help")
        col.addWidget(self.key_help)
        self.show_cb = QCheckBox("mostrar chave")
        self.show_cb.toggled.connect(
            lambda on: self.key_et.setEchoMode(QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        col.addWidget(self.show_cb)
        self.model_et = QLineEdit()
        col.addWidget(self.model_et)
        col.addWidget(_label("Modelo (opcional): deixe vazio pra usar o padrão", "help"))

        # ---- sobre voce
        col.addSpacing(8)
        col.addWidget(_label("Como ela te chama?", "sect"))
        self.name_et = QLineEdit(self.cfg.get("user_name", ""))
        self.name_et.setPlaceholderText("Seu nome ou apelido (opcional)")
        col.addWidget(self.name_et)
        grow = QHBoxLayout()
        self.gen_group = QButtonGroup(self)
        self.gen_ids = ["n", "m", "f"]
        for i, nm in enumerate(["Sem gênero", "Amigo", "Amiga"]):
            rb = QRadioButton(nm)
            self.gen_group.addButton(rb, i)
            grow.addWidget(rb)
        col.addLayout(grow)
        g = self.cfg.get("user_gender", "n")
        self.gen_group.button(self.gen_ids.index(g) if g in self.gen_ids else 0).setChecked(True)

        # ---- microfone
        col.addSpacing(8)
        self.mic_status = _label("", "sect")
        col.addWidget(self.mic_status)
        self.mic_combo = QComboBox()
        self.mic_combo.addItem("Microfone padrão do sistema", None)
        for idx, name in app.mic_devices():
            self.mic_combo.addItem(name, idx)
        cur_mic = self.cfg.get("mic_index", None)
        for i in range(self.mic_combo.count()):
            if self.mic_combo.itemData(i) == cur_mic:
                self.mic_combo.setCurrentIndex(i)
        col.addWidget(self.mic_combo)
        self._refresh_mic()

        # ---- voz
        col.addSpacing(8)
        col.addWidget(_label("Voz dela (edge-tts)", "sect"))
        self.voice_combo = QComboBox()
        col.addWidget(self.voice_combo)
        self._fill_voices()
        self.pitch_lbl = _label("", "sub")
        col.addWidget(self.pitch_lbl)
        self.pitch_sl = QSlider(Qt.Orientation.Horizontal)
        self.pitch_sl.setRange(-50, 50)
        self.pitch_sl.setValue(int(self.cfg.get("pitch_hz", 10)))
        col.addWidget(self.pitch_sl)
        self.rate_lbl = _label("", "sub")
        col.addWidget(self.rate_lbl)
        self.rate_sl = QSlider(Qt.Orientation.Horizontal)
        self.rate_sl.setRange(70, 150)
        self.rate_sl.setValue(int(self.cfg.get("rate_pct", 108)))
        col.addWidget(self.rate_sl)
        self._upd_slider_labels()
        self.pitch_sl.valueChanged.connect(self._upd_slider_labels)
        self.rate_sl.valueChanged.connect(self._upd_slider_labels)
        self.pitch_sl.sliderReleased.connect(lambda: self._preview("Esse é o meu tom de voz."))
        self.rate_sl.sliderReleased.connect(lambda: self._preview("Essa é a minha velocidade de falar."))
        self.voice_combo.activated.connect(lambda _i: self._preview("Oi! Essa é a minha voz. Gostou?"))
        self.hear_btn = QPushButton("Ouvir a voz dela")
        self.hear_btn.clicked.connect(lambda: self._preview("Oi! Eu sou a Binga. Essa é a minha voz!"))
        col.addWidget(self.hear_btn)
        if not app.speaker.available:
            col.addWidget(_label("Faltou instalar: %s  (pip install -r requirements.txt)"
                                 % ", ".join(app.speaker.missing), "help"))

        # ---- comportamento
        col.addSpacing(8)
        self.cont_cb = QCheckBox("Escuta contínua (ela fica ouvindo sozinha)")
        self.cont_cb.setObjectName("opt")
        self.cont_cb.setChecked(bool(self.cfg.get("continuous", False)))
        col.addWidget(self.cont_cb)
        self.chat_cb = QCheckBox("Puxar assunto sozinha de vez em quando (não gasta IA)")
        self.chat_cb.setObjectName("opt")
        self.chat_cb.setChecked(bool(self.cfg.get("chatter", False)))
        col.addWidget(self.chat_cb)
        self.com_cb = QCheckBox("Comentar o que tá na tela, de vez em quando (raro)")
        self.com_cb.setObjectName("opt")
        self.com_cb.setChecked(bool(self.cfg.get("comment", False)))
        col.addWidget(self.com_cb)
        from . import screen_reader
        self.com_help = _label("Manda o título/texto da janela ativa pra IA escolhida. Ignora senhas, "
                               "campos de digitação, gerenciadores de senha e bancos.\n"
                               + screen_reader.describe(), "help")
        col.addWidget(self.com_help)
        self.test_btn = QPushButton("Testar comentário agora")
        self.test_btn.clicked.connect(self._on_test)
        col.addWidget(self.test_btn)
        self.com_cb.toggled.connect(self._refresh_com)

        col.addSpacing(6)
        col.addWidget(_label("Tamanho dela na tela", "sub"))
        self.size_sl = QSlider(Qt.Orientation.Horizontal)
        self.size_sl.setRange(120, 420)
        self.size_sl.setValue(int(self.cfg.get("pet_height", 220)))
        col.addWidget(self.size_sl)
        self.bottom_cb = QCheckBox("Passear só na parte de baixo da tela")
        self.bottom_cb.setObjectName("opt")
        self.bottom_cb.setChecked(bool(self.cfg.get("bottom_only", False)))
        col.addWidget(self.bottom_cb)

        # ---- botoes
        col.addSpacing(10)
        self.go_btn = QPushButton("ATIVAR BINGA")
        self.go_btn.setObjectName("go")
        self.go_btn.clicked.connect(self._on_go)
        col.addWidget(self.go_btn)
        self.stop_btn = QPushButton("Parar Binga")
        self.stop_btn.setObjectName("stop")
        self.stop_btn.clicked.connect(self._on_stop)
        col.addWidget(self.stop_btn)
        self.close_btn = QPushButton("Fechar")
        self.close_btn.setObjectName("close")
        self.close_btn.clicked.connect(self._on_close)
        col.addWidget(self.close_btn)
        col.addStretch(1)
        self.stop_btn.setVisible(app.pet_active)
        self.close_btn.setVisible(app.pet_active)

        # ---- provedor (por ultimo, pra nao disparar handlers antes da hora)
        self.prov_group.button(self._prov_index(self.cur)).setChecked(True)
        self._load_provider()
        self.prov_group.idClicked.connect(self._on_provider)
        self._refresh_com()

        scr = QApplication.primaryScreen()
        hmax = int(scr.availableGeometry().height() * 0.92) if scr else 800
        self.resize(430, min(hmax, 900))

    # ------------------------------------------------------------------
    def _prov_index(self, pid):
        for i, p in enumerate(llm.PROVIDERS):
            if p[0] == pid:
                return i
        return 0

    def _load_provider(self):
        idx = self._prov_index(self.cur)
        self.key_et.setText(self.cfg.key(self.cur))
        self.model_et.setText(self.cfg.model(self.cur))
        self.model_et.setPlaceholderText("Modelo: " + llm.default_model(self.cur))
        self.key_help.setText("Pegue sua chave em " + llm.PROVIDERS[idx][2])

    def _on_provider(self, idx):
        self.save()
        self.cur = llm.PROVIDERS[idx][0]
        self._load_provider()

    def _refresh_mic(self):
        if speech_in.available():
            self.mic_status.setText("Microfone: pronto ✓")
            self.mic_status.setStyleSheet("color:#7CFFA0;")
        else:
            self.mic_status.setText("Microfone: falta instalar SpeechRecognition e PyAudio")
            self.mic_status.setStyleSheet("color:#FFB86B;")

    def _fill_voices(self):
        cur = self.cfg.get("voice", "pt-BR-FranciscaNeural")
        self.voice_combo.clear()
        for short, label, gender in self.app.voices:
            g = {"Female": "feminina", "Male": "masculina"}.get(gender, "")
            self.voice_combo.addItem("%s%s" % (label, " (%s)" % g if g else ""), short)
        for i in range(self.voice_combo.count()):
            if self.voice_combo.itemData(i) == cur:
                self.voice_combo.setCurrentIndex(i)

    def refresh_voices(self):
        """Chamado quando a lista real de vozes chega da internet."""
        self.save()
        self._fill_voices()

    def _upd_slider_labels(self, *_):
        self.pitch_lbl.setText("Tom da voz: %+d Hz" % self.pitch_sl.value())
        self.rate_lbl.setText("Velocidade: %d%%" % self.rate_sl.value())

    def _refresh_com(self, *_):
        on = self.com_cb.isChecked()
        self.com_help.setVisible(on)
        self.test_btn.setVisible(on and self.app.pet_active)

    # ------------------------------------------------------------------
    def save(self):
        vals = {
            "provider": self.cur,
            "key_" + self.cur: self.key_et.text().strip(),
            "model_" + self.cur: self.model_et.text().strip(),
            "continuous": self.cont_cb.isChecked(),
            "comment": self.com_cb.isChecked(),
            "chatter": self.chat_cb.isChecked(),
            "user_name": self.name_et.text().strip(),
            "user_gender": self.gen_ids[max(0, self.gen_group.checkedId())],
            "pitch_hz": self.pitch_sl.value(),
            "rate_pct": self.rate_sl.value(),
            "pet_height": self.size_sl.value(),
            "bottom_only": self.bottom_cb.isChecked(),
            "mic_index": self.mic_combo.currentData(),
        }
        v = self.voice_combo.currentData()
        if v:
            vals["voice"] = v
        self.cfg.set(**vals)

    def _preview(self, text):
        self.save()
        self.app.preview_voice(text)

    def _on_test(self):
        self.save()
        self.close()
        self.app.test_comment()

    def _on_go(self):
        self.save()
        self.app.activate_from_dialog(self)

    def _on_stop(self):
        self.app.shutdown()

    def _on_close(self):
        self.save()
        self.close()

    def closeEvent(self, e):
        try:
            self.save()
        except Exception:
            pass
        super().closeEvent(e)
