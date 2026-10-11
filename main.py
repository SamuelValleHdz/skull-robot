#!/usr/bin/env python3
"""
Punto de entrada principal para Skull Robot.
Lanza la interfaz de consola global unificada (Voice Chat, Canto y Catálogo de Voces).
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
    try:
        asyncio.run(app.run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
