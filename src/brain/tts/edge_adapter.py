"""Adaptador para el motor de voz en la nube gratuito Microsoft Edge-TTS."""
import io
import logging
from typing import Optional
import numpy as np
import soundfile as sf

try:
    import edge_tts
except ImportError:
    edge_tts = None

from src.common.config import EdgeTTSConfig
from src.common.types import SpeechSentence, AudioChunk
from src.brain.tts.base import BaseTTSAdapter


class EdgeTTSAdapter(BaseTTSAdapter):
    """Adaptador de síntesis online usando el servicio neuronal de Microsoft Edge."""

    def __init__(self, config: EdgeTTSConfig, logger: Optional[logging.Logger] = None):
        super().__init__(logger or logging.getLogger("brain.tts.edge"))
        self.config = config

    async def synthesize(self, sentence: SpeechSentence) -> Optional[AudioChunk]:
        """Sintetiza una oración con edge-tts mediante streaming asíncrono."""
        if edge_tts is None:
            self.logger.error("[ERROR] edge-tts no está instalado en el entorno.")
            return None

        if not sentence.text.strip():
            return None

        try:
            communicate = edge_tts.Communicate(
                text=sentence.text,
                voice=self.config.voice,
                rate=self.config.rate,
                volume=self.config.volume,
                pitch=self.config.pitch,
            )

            raw_mp3 = bytearray()
            async for chunk in communicate.stream():
                if chunk["type"] == "audio":
                    raw_mp3.extend(chunk["data"])

            if not raw_mp3:
                return None

            with io.BytesIO(raw_mp3) as bio:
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
            self.logger.error(f"[ERROR] Fallo al sintetizar oración con edge-tts '{sentence.text}': {e}")
            return None

    def set_voice(self, voice_name: str) -> None:
        """Actualiza la voz activa de edge-tts."""
        self.config.voice = voice_name
        self.logger.info(f"[SUCCESS] Voz de Edge-TTS cambiada a: {voice_name}")

