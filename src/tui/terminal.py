"""
Utilidades de terminal, captura de teclado no bloqueante y formateo ANSI.
"""
import os
import select
import shutil
import sys
import termios
import tty
from typing import Optional, Tuple

# Códigos de escape ANSI
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"

BLACK = "\033[30m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
CYAN = "\033[36m"
WHITE = "\033[37m"

B_RED = "\033[1;31m"
B_GREEN = "\033[1;32m"
B_YELLOW = "\033[1;33m"
B_BLUE = "\033[1;34m"
B_MAGENTA = "\033[1;35m"
B_CYAN = "\033[1;36m"
B_WHITE = "\033[1;37m"

BG_BLUE = "\033[44m"
BG_DARK = "\033[40m"


def get_terminal_size() -> Tuple[int, int]:
    """Retorna (columnas, filas) de la terminal."""
    size = shutil.get_terminal_size(fallback=(80, 24))
    return size.columns, size.lines


def bar(val: float, max_val: float, width: int = 14, fill: str = "█", empty: str = "░") -> str:
    """Genera una barra de progreso de texto normalizada."""
    if max_val <= 0:
        filled = 0
    else:
        ratio = min(1.0, max(0.0, float(val) / float(max_val)))
        filled = int(round(ratio * width))
    return fill * filled + empty * (width - filled)


def truncate_pad(text: str, width: int) -> str:
    """Trunca o rellena texto a un ancho fijo exacto."""
    if len(text) > width:
        return text[: width - 1] + "…" if width > 1 else text[:width]
    return text.ljust(width)


class RawTerminal:
    """
    Context manager para lectura no bloqueante de pulsaciones de teclado
    usando termios en modo cbreak sin eco en pantalla.
    """

    def __init__(self):
        self.is_tty = sys.stdin.isatty()
        self.fd: Optional[int] = None
        self.old_attr = None

    def __enter__(self):
        if self.is_tty:
            try:
                self.fd = sys.stdin.fileno()
                self.old_attr = termios.tcgetattr(self.fd)
                tty.setcbreak(self.fd)
                # Ocultar cursor
                sys.stdout.write("\033[?25l")
                sys.stdout.flush()
            except Exception:
                self.fd = None
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.is_tty and self.fd is not None and self.old_attr is not None:
            try:
                termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old_attr)
                # Mostrar cursor
                sys.stdout.write("\033[?25h")
                sys.stdout.flush()
            except Exception:
                pass

    def get_key(self) -> Optional[str]:
        """Lee una tecla sin bloquear. Soporta flechas y caracteres normales."""
        if not self.is_tty or self.fd is None:
            return None

        r, _, _ = select.select([self.fd], [], [], 0)
        if not r:
            return None

        ch = sys.stdin.read(1)
        # Si es una secuencia de escape (ej. flechas arriba/abajo)
        if ch == "\x1b":
            r2, _, _ = select.select([self.fd], [], [], 0.05)
            if r2:
                seq = sys.stdin.read(2)
                if seq == "[A":
                    return "UP"
                elif seq == "[B":
                    return "DOWN"
                elif seq == "[C":
                    return "RIGHT"
                elif seq == "[D":
                    return "LEFT"
                return f"\x1b{seq}"
        return ch
