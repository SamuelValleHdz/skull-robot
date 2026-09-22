"""Motor de reconocimiento de voz a texto (STT) offline usando faster-whisper."""
import asyncio
import logging
from pathlib import Path
from typing import Optional
import numpy as np

try:
    from faster_whisper import WhisperModel
except ImportError:
    WhisperModel = None

from src.common.config import STTConfig
from src.common.logger import setup_logger


class STTEngine:
    """Motor de STT local basado en faster-whisper (CTranslate2)."""

    def __init__(self, config: STTConfig, logger: Optional[logging.Logger] = None):
        self.config = config
        self.logger = logger or setup_logger("brain.stt")
        self._model: Optional[WhisperModel] = None

        if self.config.enabled:
            self._init_model()

    def _init_model(self) -> None:
        """Inicializa y descarga (si es necesario) el modelo local de Whisper."""
        if WhisperModel is None:
            self.logger.error("[ERROR] faster-whisper no está instalado en el entorno virtual.")
            return

        download_path = Path(self.config.download_root)
        if not download_path.is_absolute():
            root = Path(__file__).resolve().parent.parent.parent
            download_path = root / download_path

        download_path.mkdir(parents=True, exist_ok=True)

        try:
            self.logger.info(
                f"[INFO] Cargando modelo Whisper '{self.config.model_size}' "
                f"en {self.config.device} ({self.config.compute_type})..."
            )
            self._model = WhisperModel(
                model_size_or_path=self.config.model_size,
                device=self.config.device,
                compute_type=self.config.compute_type,
                download_root=str(download_path),
            )
            self.logger.info(
                f"[SUCCESS] Modelo Whisper '{self.config.model_size}' listo para transcripción offline."
            )
        except Exception as e:
            self.logger.error(f"[ERROR] No se pudo inicializar faster-whisper: {e}", exc_info=True)

    def transcribe_sync(self, audio_data: np.ndarray) -> str:
        """Transcribe un array de audio float32 (16kHz mono) de forma síncrona."""
        if not self._model:
            self.logger.error("[ERROR] El modelo Whisper no está disponible.")
            return ""

        if audio_data is None or len(audio_data) == 0:
            return ""

        # Asegurar float32 y 1D
        if audio_data.dtype != np.float32:
            audio_data = audio_data.astype(np.float32)

        if audio_data.ndim > 1:
            audio_data = audio_data.mean(axis=1)

        try:
            segments, info = self._model.transcribe(
                audio_data,
                language=self.config.language,
                beam_size=self.config.beam_size,
                vad_filter=self.config.vad_filter,
                vad_parameters=dict(min_silence_duration_ms=500) if self.config.vad_filter else None,
            )

            # Filtrar segmentos donde Whisper mismo detecta alta probabilidad de no-habla.
            # Esto evita que el modelo "aluciné" texto en segmentos de ruido o silencio.
            text_parts = []
            for segment in segments:
                text = segment.text.strip()
                if not text:
                    continue
                if segment.no_speech_prob > self.config.no_speech_threshold:
                    self.logger.debug(
                        f"[DEBUG] Segmento descartado por no_speech_prob={segment.no_speech_prob:.2f} "
                        f"(umbral={self.config.no_speech_threshold}): '{text}'"
                    )
                    continue
                text_parts.append(text)

            result_text = " ".join(text_parts).strip()

            if result_text:
                self.logger.info(
                    f"[SUCCESS] Transcripción ({info.language}, prob={info.language_probability:.2f}): '{result_text}'"
                )
            else:
                self.logger.debug(
                    f"[DEBUG] Todos los segmentos descartados por no_speech_prob. "
                    f"(language_prob={info.language_probability:.2f})"
                )

            return result_text

        except Exception as e:
            self.logger.error(f"[ERROR] Error durante la transcripción de audio: {e}")
            return ""

    async def transcribe(self, audio_data: np.ndarray) -> str:
        """Transcribe un array de audio de forma asíncrona sin bloquear el Event Loop."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self.transcribe_sync, audio_data)
