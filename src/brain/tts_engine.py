"""Motor de síntesis de voz (TTS) híbrido: Piper (offline local) y edge-tts."""
import asyncio
import io
import logging
from pathlib import Path
from typing import Optional
import wave
import numpy as np
import sounddevice as sd
import soundfile as sf

import edge_tts
import piper

from src.common.config import TTSConfig, AudioConfig
from src.common.types import SpeechSentence, AudioChunk, Emotion
from src.common.logger import setup_logger


class TTSEngine:
    """Genera audio para cada oración usando Piper o edge-tts."""

    def __init__(self, tts_config: TTSConfig, audio_config: AudioConfig, logger: Optional[logging.Logger] = None):
        self.tts_config = tts_config
        self.audio_config = audio_config
        self.logger = logger or setup_logger("brain.tts")
        self._output_device_id = self._resolve_device(audio_config.output_device)

        self._piper_voice: Optional[piper.PiperVoice] = None
        self._syn_config: Optional[piper.config.SynthesisConfig] = None

        if self.tts_config.engine == "piper":
            self._init_piper()

    def _init_piper(self) -> None:
        """Inicializa el modelo de Piper local."""
        model_p = Path(self.tts_config.piper.model_path)
        config_p = Path(self.tts_config.piper.config_path)

        if not model_p.is_absolute():
            # Resolver relativo a la raíz del proyecto
            root = Path(__file__).resolve().parent.parent.parent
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
                speaker_id=self.tts_config.piper.speaker_id,
                noise_scale=self.tts_config.piper.noise_scale,
                length_scale=self.tts_config.piper.length_scale,
                noise_w_scale=self.tts_config.piper.noise_w,
            )
            self.logger.info(
                f"[SUCCESS] Modelo Piper '{model_p.name}' cargado (sample_rate={self._piper_voice.config.sample_rate}Hz)"
            )
        except Exception as e:
            self.logger.error(f"[ERROR] No se pudo cargar el modelo de Piper: {e}", exc_info=True)

    def _resolve_device(self, target_name: Optional[str]) -> Optional[int]:
        """Busca el ID del dispositivo de audio por nombre; si no lo halla, usa el default."""
        if not target_name:
            return None

        try:
            devices = sd.query_devices()
            target_lower = target_name.lower()
            for idx, dev in enumerate(devices):
                if dev.get("max_output_channels", 0) > 0 and target_lower in dev.get("name", "").lower():
                    self.logger.info(f"[INFO] Dispositivo de salida asignado: [{idx}] {dev['name']}")
                    return idx

            self.logger.warning(
                f"[WARNING] Dispositivo '{target_name}' no encontrado. Usando salida por defecto del sistema."
            )
        except Exception as e:
            self.logger.warning(f"[WARNING] Error al consultar dispositivos de audio: {e}")

        return None

    async def synthesize(self, sentence: SpeechSentence) -> Optional[AudioChunk]:
        """Sintetiza una oración con el motor seleccionado."""
        if not sentence.text.strip():
            return None

        if self.tts_config.engine == "piper":
            return await self._synthesize_piper(sentence)
        else:
            return await self._synthesize_edge(sentence)

    async def _synthesize_piper(self, sentence: SpeechSentence) -> Optional[AudioChunk]:
        """Sintetiza localmente con Piper usando los parámetros de SynthesisConfig."""
        if not self._piper_voice:
            self.logger.error("[ERROR] Piper no está inicializado.")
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

    async def _synthesize_edge(self, sentence: SpeechSentence) -> Optional[AudioChunk]:
        """Sintetiza con edge-tts."""
        try:
            communicate = edge_tts.Communicate(
                text=sentence.text,
                voice=self.tts_config.edge_tts.voice,
                rate=self.tts_config.edge_tts.rate,
                volume=self.tts_config.edge_tts.volume,
                pitch=self.tts_config.edge_tts.pitch,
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

    async def play_chunk(self, chunk: AudioChunk) -> None:
        """Reproduce un AudioChunk en el dispositivo configurado de forma asíncrona."""
        if not chunk or not chunk.pcm_data:
            return

        pcm_int16 = np.frombuffer(chunk.pcm_data, dtype=np.int16)
        float_data = pcm_int16.astype(np.float32) / 32767.0

        loop = asyncio.get_running_loop()

        def _play_blocking():
            sd.play(float_data, chunk.sample_rate, device=self._output_device_id)
            sd.wait()

        await loop.run_in_executor(None, _play_blocking)
