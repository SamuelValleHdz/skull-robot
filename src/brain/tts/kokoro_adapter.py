"""Adaptador para el motor de voz neuronal offline Kokoro-ONNX."""
import asyncio
import logging
from pathlib import Path
from typing import Optional, Any, Dict
import numpy as np

try:
    import kokoro_onnx
except ImportError:
    kokoro_onnx = None

from src.common.config import KokoroConfig
from src.common.types import SpeechSentence, AudioChunk
from src.brain.tts.base import BaseTTSAdapter


class KokoroTTSAdapter(BaseTTSAdapter):
    """Adaptador de síntesis local usando Kokoro-ONNX con soporte de estilos y blends."""

    def __init__(self, config: KokoroConfig, logger: Optional[logging.Logger] = None):
        super().__init__(logger or logging.getLogger("brain.tts.kokoro"))
        self.config = config
        self._kokoro: Optional[Any] = None
        self._kokoro_voice: Optional[Any] = None
        self._init_kokoro()

    def _init_kokoro(self) -> None:
        """Inicializa el modelo de Kokoro y precalcula el vector de estilo."""
        if kokoro_onnx is None:
            self.logger.error("[ERROR] kokoro-onnx no está instalado en el entorno.")
            return

        model_p = Path(self.config.model_path)
        voices_p = Path(self.config.voices_path)

        if not model_p.is_absolute():
            root = Path(__file__).resolve().parent.parent.parent.parent
            model_p = root / model_p
            voices_p = root / voices_p

        if not model_p.exists() or not voices_p.exists():
            self.logger.error(f"[ERROR] Archivos de Kokoro no encontrados: {model_p}, {voices_p}")
            return

        try:
            self._kokoro = kokoro_onnx.Kokoro(str(model_p), str(voices_p))

            blend = self.config.blend
            if blend:
                combined_style = None
                for voice_name, weight in blend.items():
                    style = self._kokoro.get_voice_style(voice_name)
                    if combined_style is None:
                        combined_style = float(weight) * style
                    else:
                        combined_style += float(weight) * style
                self._kokoro_voice = combined_style
            else:
                self._kokoro_voice = "em_alex"

            self.logger.info(
                f"[SUCCESS] Modelo Kokoro '{model_p.name}' inicializado con blend: {blend}"
            )
        except Exception as e:
            self.logger.error(f"[ERROR] No se pudo inicializar Kokoro: {e}", exc_info=True)

    async def synthesize(self, sentence: SpeechSentence) -> Optional[AudioChunk]:
        """Sintetiza una oración usando Kokoro-ONNX sin bloquear el event loop."""
        if not self._kokoro:
            self.logger.error("[ERROR] Kokoro no está inicializado.")
            return None

        if not sentence.text.strip():
            return None

        loop = asyncio.get_running_loop()

        def _synth_blocking() -> Optional[AudioChunk]:
            try:
                samples, sr = self._kokoro.create(
                    sentence.text,
                    voice=self._kokoro_voice,
                    speed=self.config.speed,
                    lang=self.config.lang,
                )

                if samples.ndim > 1:
                    samples = samples.mean(axis=1)

                duration_ms = (len(samples) / sr) * 1000.0
                pcm_int16 = (np.clip(samples, -1.0, 1.0) * 32767.0).astype(np.int16)
                pcm_bytes = pcm_int16.tobytes()

                return AudioChunk(
                    pcm_data=pcm_bytes,
                    sample_rate=sr,
                    emotion=sentence.emotion,
                    sentence_index=sentence.sentence_index,
                    is_final=sentence.is_final,
                    duration_ms=duration_ms,
                )
            except Exception as e:
                self.logger.error(f"[ERROR] Fallo al sintetizar con Kokoro '{sentence.text}': {e}")
                return None

        return await loop.run_in_executor(None, _synth_blocking)

    def set_blend(self, blend: Dict[str, float]) -> bool:
        """Actualiza el blend de voces dinámicamente recalculando el vector de estilo."""
        if not self._kokoro:
            return False
        try:
            combined_style = None
            for voice_name, weight in blend.items():
                style = self._kokoro.get_voice_style(voice_name)
                if combined_style is None:
                    combined_style = float(weight) * style
                else:
                    combined_style += float(weight) * style
            self._kokoro_voice = combined_style
            self.config.blend = blend
            self.logger.info(f"[SUCCESS] Blend de Kokoro actualizado dinámicamente: {blend}")
            return True
        except Exception as e:
            self.logger.error(f"[ERROR] Error al cambiar blend de Kokoro: {e}")
            return False

