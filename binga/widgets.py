"""Janelas flutuantes: a Binga (sprite) e o balao de fala."""
from __future__ import annotations

import html

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal, QPoint
from PySide6.QtGui import (QColor, QFont, QGuiApplication, QPainter, QPen, QPixmap,
                           QTextDocument)
from PySide6.QtWidgets import QApplication, QWidget

SPRITE_RATIO = 274.0 / 560.0   # largura / altura dos sprites originais


def _float_flags(extra=None):
    f = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
    if extra is not None:
        f |= extra
    return f


class PetWidget(QWidget):
    """A Binga. Quem manda na posicao/animacao e o controlador; aqui so desenha e capta o mouse."""

    pressed = Signal()
    dragDelta = Signal(float, float)   # deslocamento desde o clique
    released = Signal(bool)            # True se foi um arrasto
    tapped = Signal()
    longPressed = Signal()
    contextRequested = Signal(QPoint)

    PAD = 14  # folga em volta pro balanço/rotacao nao cortar

    def __init__(self, sprite_paths):
        super().__init__(None, _float_flags())
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        try:
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        except Exception:
            pass
        self._src = [QPixmap(p) for p in sprite_paths]  # 0 idle, 1 talk, 2 idle blink, 3 talk blink
        self._frames = []
        self.frame = 0
        self.bob = 0.0
        self.rot = 0.0
        self.facing_right = True
        self.pet_h = 220
        self.pet_w = 108

        self._down = None
        self._dragging = False
        self._long = False
        self._lp = QTimer(self)
        self._lp.setSingleShot(True)
        self._lp.timeout.connect(self._on_long)
        self.set_height(220)

    # ---- tamanho
    @property
    def win_w(self):
        return self.pet_w + 2 * self.PAD

    @property
    def win_h(self):
        return self.pet_h + 2 * self.PAD

    def set_height(self, h):
        self.pet_h = int(max(80, h))
        self.pet_w = int(round(self.pet_h * SPRITE_RATIO))
        dpr = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
        self._frames = []
        for src in self._src:
            pm = src.scaled(int(self.pet_w * dpr), int(self.pet_h * dpr),
                            Qt.AspectRatioMode.KeepAspectRatio,
                            Qt.TransformationMode.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            self._frames.append(pm)
        self.setFixedSize(self.win_w, self.win_h)
        self.update()

    def set_pose(self, frame, bob, rot, facing_right):
        if (frame, bob, rot, facing_right) == (self.frame, self.bob, self.rot, self.facing_right):
            return
        self.frame, self.bob, self.rot, self.facing_right = frame, bob, rot, facing_right
        self.update()

    # ---- desenho
    def paintEvent(self, _e):
        if not self._frames:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.translate(self.width() / 2.0, self.height() / 2.0 + self.bob)
        p.rotate(self.rot)
        p.scale(1.0 if self.facing_right else -1.0, 1.0)
        p.drawPixmap(QPointF(-self.pet_w / 2.0, -self.pet_h / 2.0), self._frames[self.frame])
        p.end()

    # ---- mouse
    def _on_long(self):
        self._long = True
        self.longPressed.emit()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._down = e.globalPosition()
            self._dragging = False
            self._long = False
            self.pressed.emit()
            self._lp.start(700)
        elif e.button() == Qt.MouseButton.RightButton:
            self.contextRequested.emit(e.globalPosition().toPoint())

    def mouseMoveEvent(self, e):
        if self._down is None or not (e.buttons() & Qt.MouseButton.LeftButton):
            return
        d = e.globalPosition() - self._down
        slop = QApplication.startDragDistance()
        if not self._dragging and (abs(d.x()) > slop or abs(d.y()) > slop):
            self._dragging = True
            self._lp.stop()
        if self._dragging:
            self.dragDelta.emit(d.x(), d.y())

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._down is None:
            return
        self._lp.stop()
        was_drag, was_long = self._dragging, self._long
        self._down = None
        self._dragging = False
        if was_drag:
            self.released.emit(True)
        else:
            self.released.emit(False)
            if not was_long:
                self.tapped.emit()


class BubbleWidget(QWidget):
    """Balao branco com contorno preto (igual ao do app). Nao pega cliques."""

    PADX, PADY, MAX_LINES, RADIUS = 14, 10, 7, 18

    def __init__(self):
        super().__init__(None, _float_flags(Qt.WindowType.WindowTransparentForInput))
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        try:
            self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow, True)
        except Exception:
            pass
        self._font = QFont()
        self._font.setPointSize(12)
        self._doc = QTextDocument(self)
        self._doc.setDefaultFont(self._font)
        self._doc.setDocumentMargin(0)
        self._text = ""

    @staticmethod
    def _html(t):
        return "<div style='color:#111111'>%s</div>" % html.escape(t).replace("\n", "<br>")

    def set_text(self, text, max_w):
        inner = max(80, int(max_w) - 2 * self.PADX)
        doc = self._doc
        doc.setTextWidth(inner)
        t = text
        doc.setHtml(self._html(t))
        while doc.lineCount() > self.MAX_LINES and len(t) > 4:   # corta com reticencias
            t = t[: max(1, int(len(t) * 0.9))].rstrip()
            doc.setHtml(self._html(t + "…"))
        doc.setTextWidth(max(20.0, doc.idealWidth()))             # encolhe pro texto
        sz = doc.size()
        self.resize(int(sz.width()) + 2 * self.PADX + 2, int(sz.height()) + 2 * self.PADY + 2)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor("#111111"), 2.5))
        p.setBrush(QColor("#FFFFFF"))
        p.drawRoundedRect(QRectF(1.5, 1.5, self.width() - 3, self.height() - 3), self.RADIUS, self.RADIUS)
        p.translate(self.PADX + 1, self.PADY + 1)
        self._doc.drawContents(p)
        p.end()
