"""Adaptador para el motor de voz offline ligero Piper TTS."""
import asyncio
import io
import logging
from pathlib import Path
from typing import Optional
import wave
import numpy as np
import soundfile as sf

try:
    import piper
except ImportError:
    piper = None

from src.common.config import PiperConfig
from src.common.types import SpeechSentence, AudioChunk
from src.brain.tts.base import BaseTTSAdapter


class PiperTTSAdapter(BaseTTSAdapter):
    """Adaptador de síntesis local ultrarrápida usando modelos ONNX de Piper."""

    def __init__(self, config: PiperConfig, logger: Optional[logging.Logger] = None):
        super().__init__(logger or logging.getLogger("brain.tts.piper"))
        self.config = config
        self._piper_voice: Optional[piper.PiperVoice] = None
        self._syn_config: Optional[piper.config.SynthesisConfig] = None
        self._init_piper()

    def _init_piper(self) -> None:
        """Carga el modelo de Piper y su configuración de síntesis."""
        if piper is None:
            self.logger.error("[ERROR] piper-tts no está instalado en el entorno.")
            return

        model_p = Path(self.config.model_path)
        config_p = Path(self.config.config_path)

        if not model_p.is_absolute():
            root = Path(__file__).resolve().parent.parent.parent.parent
            model_p = root / model_p
            config_p = root / config_p

        if not model_p.exists():
            self.logger.error(f"[ERROR] Modelo de Piper no encontrado en: {model_p}")
            return

        try:
            self._piper_voice = piper.PiperVoice.load(
                model_path=str(model_p),
                config_path=str(config_p) if config_p.exists() else None,
            )
            self._syn_config = piper.config.SynthesisConfig(
                speaker_id=self.config.speaker_id,
                noise_scale=self.config.noise_scale,
                length_scale=self.config.length_scale,
                noise_w_scale=self.config.noise_w,
            )
            self.logger.info(
                f"[SUCCESS] Modelo Piper '{model_p.name}' cargado (sample_rate={self._piper_voice.config.sample_rate}Hz)"
            )
        except Exception as e:
            self.logger.error(f"[ERROR] No se pudo cargar el modelo de Piper: {e}", exc_info=True)

    async def synthesize(self, sentence: SpeechSentence) -> Optional[AudioChunk]:
        """Sintetiza una oración con Piper en memoria."""
        if not self._piper_voice:
            self.logger.error("[ERROR] Piper no está inicializado.")
            return None

        if not sentence.text.strip():
            return None

        loop = asyncio.get_running_loop()

        def _synth_blocking() -> Optional[AudioChunk]:
            try:
                bio = io.BytesIO()
                with wave.open(bio, "wb") as wav_file:
                    self._piper_voice.synthesize_wav(
                        sentence.text,
                        wav_file,
                        syn_config=self._syn_config,
                    )

                bio.seek(0)
                float_data, sr = sf.read(bio, dtype="float32")

                if float_data.ndim > 1:
                    float_data = float_data.mean(axis=1)

                duration_ms = (len(float_data) / sr) * 1000.0
                pcm_int16 = (np.clip(float_data, -1.0, 1.0) * 32767.0).astype(np.int16)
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
                self.logger.error(f"[ERROR] Error al sintetizar con Piper '{sentence.text}': {e}")
                return None

        return await loop.run_in_executor(None, _synth_blocking)
