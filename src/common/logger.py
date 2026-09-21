"""Sistema de logging y medición de latencias por etapa."""
import logging
import sys
import time
from typing import Optional, Dict


def setup_logger(name: str = "skull_robot", level: str = "INFO") -> logging.Logger:
    """Configura logger con formato limpio y marcas de tiempo."""
    logger = logging.getLogger(name)
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logger.setLevel(numeric_level)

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
