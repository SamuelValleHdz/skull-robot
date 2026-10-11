#!/usr/bin/env python3
"""
voice_chat.py: Modo Conversacional Directo para Skull Robot (Dr. Bones).
Lanza la charla interactiva por voz con la nueva TUI de telemetría y diálogo.
"""
import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.tui.app import SkullTUIApp


def main():
    app = SkullTUIApp()
    app.active_view = 1
    try:
        asyncio.run(app.run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
