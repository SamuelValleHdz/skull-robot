"""Clase base abstracta para adaptadores de síntesis de voz (TTS)."""
from abc import ABC, abstractmethod
from typing import Optional
import logging

from src.common.types import SpeechSentence, AudioChunk
from src.common.logger import setup_logger


class BaseTTSAdapter(ABC):
    """Contrato estándar para todos los motores de TTS."""

    def __init__(self, logger: Optional[logging.Logger] = None):
        self.logger = logger or setup_logger("brain.tts.adapter")

    @abstractmethod
    async def synthesize(self, sentence: SpeechSentence) -> Optional[AudioChunk]:
        """
        Sintetiza una oración y produce un bloque de audio PCM estandarizado.

        Args:
            sentence: Objeto SpeechSentence con texto, emoción e índices.

        Returns:
            AudioChunk con datos PCM (int16 mono), sample_rate y duración, o None si falla.
        """
        pass
