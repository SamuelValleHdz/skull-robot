"""Sistema de logging y medición de latencias por etapa."""
import logging
import sys
import time
import collections
import os
from typing import Optional, Dict, List, Deque


_TUI_LOGS: Deque[str] = collections.deque(maxlen=40)
_TUI_MODE_ACTIVE: bool = False
_TUI_FILE_HANDLER: Optional[logging.FileHandler] = None
_TUI_MEMORY_HANDLER: Optional[logging.Handler] = None


class TUILogHandler(logging.Handler):
    """Handler en memoria para almacenar las últimas líneas de log para la TUI."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            _TUI_LOGS.append(msg)
        except Exception:
            self.handleError(record)


def get_tui_logs(max_lines: int = 3) -> List[str]:
    """Obtiene las últimas N líneas registradas en el búfer de la TUI."""
    if not _TUI_LOGS:
        return []
    items = list(_TUI_LOGS)
    return items[-max_lines:]


def setup_logger(name: str = "skull_robot", level: str = "INFO") -> logging.Logger:
    """Configura logger con formato limpio y marcas de tiempo."""
    global _TUI_MODE_ACTIVE, _TUI_FILE_HANDLER, _TUI_MEMORY_HANDLER

    logger = logging.getLogger(name)
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logger.setLevel(numeric_level)

    if _TUI_MODE_ACTIVE:
        # Modo TUI activo: PROHIBIDO imprimir a stdout/stderr para no quebrar la interfaz.
        for h in logger.handlers[:]:
            if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
                logger.removeHandler(h)
        logger.propagate = True
        return logger

    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(numeric_level)
        formatter = logging.Formatter(
            fmt="%(asctime)s.%(msecs)03d | %(levelname)-7s | %(name)s | %(message)s",
            datefmt="%H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)

    return logger


def configure_tui_logging(log_file: str = "logs/skull.log") -> None:
    """
    Redirige todos los loggers a un archivo exclusivo en disco y a un búfer
    en memoria para la TUI, evitando que cualquier salida a stdout/stderr
    rompa la interfaz gráfica.
    """
    global _TUI_MODE_ACTIVE, _TUI_FILE_HANDLER, _TUI_MEMORY_HANDLER
    _TUI_MODE_ACTIVE = True

    import os
    os.makedirs(os.path.dirname(log_file) or ".", exist_ok=True)
    _TUI_FILE_HANDLER = logging.FileHandler(log_file, encoding="utf-8")
    file_formatter = logging.Formatter(
        fmt="%(asctime)s.%(msecs)03d | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    _TUI_FILE_HANDLER.setFormatter(file_formatter)

    # Formatter compacto para el display visual de la TUI
    tui_formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-5s | %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    _TUI_MEMORY_HANDLER = TUILogHandler()
    _TUI_MEMORY_HANDLER.setFormatter(tui_formatter)

    # Configurar root logger
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for h in root.handlers[:]:
        root.removeHandler(h)
    root.addHandler(_TUI_FILE_HANDLER)
    root.addHandler(_TUI_MEMORY_HANDLER)

    # Limpiar y redirigir todos los loggers existentes
    for logger_name in list(logging.root.manager.loggerDict.keys()):
        lg = logging.getLogger(logger_name)
        for h in lg.handlers[:]:
            if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
                lg.removeHandler(h)
        lg.propagate = True



class LatencyTracker:
    """Rastreador de latencias para telemetría del pipeline de habla."""

    def __init__(self, logger: Optional[logging.Logger] = None):
        self.logger = logger or setup_logger("latency")
        self.reset()

    def reset(self) -> None:
        self.t0_prompt_sent: float = 0.0
        self.t1_first_token: float = 0.0
        self.t2_first_sentence: float = 0.0
        self.t3_first_audio: float = 0.0
        self.sentence_times: Dict[int, float] = {}

    def start_turn(self, prompt: str) -> None:
        self.reset()
        self.t0_prompt_sent = time.perf_counter()
        preview = prompt[:40] + "..." if len(prompt) > 40 else prompt
        self.logger.info(f"[INFO] T0 | Prompt enviado al LLM: '{preview}'")

    def mark_first_token(self) -> float:
        if self.t1_first_token == 0.0:
            self.t1_first_token = time.perf_counter()
            delta_ms = (self.t1_first_token - self.t0_prompt_sent) * 1000.0
            self.logger.info(f"[INFO] T1 | Primer token de LM Studio recibido en {delta_ms:.1f} ms")
            return delta_ms
        return (self.t1_first_token - self.t0_prompt_sent) * 1000.0

    def mark_sentence_ready(self, index: int, text: str) -> float:
        now = time.perf_counter()
        if index == 0 and self.t2_first_sentence == 0.0:
            self.t2_first_sentence = now
            delta_ms = (self.t2_first_sentence - self.t0_prompt_sent) * 1000.0
            self.logger.info(f"[INFO] T2 | Primera frase delimitada ({delta_ms:.1f} ms): '{text}'")
            return delta_ms
        else:
            delta_ms = (now - self.t0_prompt_sent) * 1000.0
            self.logger.debug(f"[DEBUG] Frase #{index} lista ({delta_ms:.1f} ms): '{text}'")
            return delta_ms

    def mark_audio_ready(self, index: int) -> float:
        now = time.perf_counter()
        if index == 0 and self.t3_first_audio == 0.0:
            self.t3_first_audio = now
            delta_ms = (self.t3_first_audio - self.t0_prompt_sent) * 1000.0
            self.logger.info(f"[SUCCESS] T3 | Primer audio TTS listo para reproducir en {delta_ms:.1f} ms total!")
            return delta_ms
        return (now - self.t0_prompt_sent) * 1000.0
