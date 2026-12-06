#!/usr/bin/env python3
"""Binga Desktop - amiga virtual flutuante, zoeira e falante."""
import os
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from binga import llm
from binga.app import BingaApp
from binga.app_paths import asset
from binga.config import Config


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Binga")
    app.setQuitOnLastWindowClosed(False)   # a Binga vive sem janela "normal"
    app.setWindowIcon(QIcon(asset("icon.png")))

    cfg = Config()
    binga = BingaApp(cfg)

    provider = cfg.get("provider", llm.GEMINI)
    if "--start" in sys.argv and cfg.key(provider):
        binga.start_pet()                  # inicia direto, sem abrir a configuracao
        binga.say(binga.greeting())
    else:
        binga.show_setup()                 # igual ao app: abre a janela de configuracao

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
