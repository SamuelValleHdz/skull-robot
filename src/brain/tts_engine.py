"""Fachada y orquestador del motor de síntesis de voz (TTS)."""
import asyncio
import logging
from typing import Optional, Dict
import numpy as np
import sounddevice as sd

from src.common.config import TTSConfig, AudioConfig
from src.common.types import SpeechSentence, AudioChunk
from src.common.logger import setup_logger
from src.brain.tts.base import BaseTTSAdapter
from src.brain.tts.kokoro_adapter import KokoroTTSAdapter
from src.brain.tts.piper_adapter import PiperTTSAdapter
from src.brain.tts.edge_adapter import EdgeTTSAdapter
from src.brain.voice_catalog import VoiceProfile, get_profile_by_id


class TTSEngine:
    """
    Fachada que delega la síntesis al adaptador configurado (Strategy Pattern)
    y gestiona la reproducción de audio física con soporte para cambio en caliente.
    """

    def __init__(
        self,
        tts_config: TTSConfig,
        audio_config: AudioConfig,
        logger: Optional[logging.Logger] = None,
    ):
        self.tts_config = tts_config
        self.audio_config = audio_config
        self.logger = logger or setup_logger("brain.tts")
        self._output_device_id = self._resolve_device(audio_config.output_device)
        self.adapter: Optional[BaseTTSAdapter] = None
        self._adapters: Dict[str, BaseTTSAdapter] = {}
        self.current_profile_name: str = tts_config.engine.upper()

        self._init_adapter()

    def _init_adapter(self) -> None:
        """Instancia únicamente el adaptador activo según la configuración."""
        engine_name = self.tts_config.engine.lower().strip()
        self.logger.info(f"[INFO] Inicializando adaptador TTS: '{engine_name}'")

        if engine_name in self._adapters:
            self.adapter = self._adapters[engine_name]
            return

        if engine_name == "kokoro":
            self.adapter = KokoroTTSAdapter(self.tts_config.kokoro, logger=self.logger)
            self._adapters["kokoro"] = self.adapter
        elif engine_name == "piper":
            self.adapter = PiperTTSAdapter(self.tts_config.piper, logger=self.logger)
            self._adapters["piper"] = self.adapter
        elif engine_name == "edge_tts":
            self.adapter = EdgeTTSAdapter(self.tts_config.edge_tts, logger=self.logger)
            self._adapters["edge_tts"] = self.adapter
        else:
            self.logger.error(
                f"[ERROR] Motor TTS desconocido '{engine_name}'. Opciones válidas: 'kokoro', 'piper', 'edge_tts'."
            )

    def switch_profile(self, profile: VoiceProfile) -> bool:
        """Cambia el perfil de voz o el motor TTS en caliente."""
        self.logger.info(f"[INFO] Cambiando a perfil de voz: {profile.name} ({profile.engine})")
        target_engine = profile.engine.lower().strip()

        # Si el adaptador no está en memoria, instanciarlo
        if target_engine not in self._adapters:
            if target_engine == "kokoro":
                self._adapters["kokoro"] = KokoroTTSAdapter(self.tts_config.kokoro, logger=self.logger)
            elif target_engine == "piper":
                self._adapters["piper"] = PiperTTSAdapter(self.tts_config.piper, logger=self.logger)
            elif target_engine == "edge_tts":
                self._adapters["edge_tts"] = EdgeTTSAdapter(self.tts_config.edge_tts, logger=self.logger)

        self.adapter = self._adapters.get(target_engine)
        self.tts_config.engine = target_engine
        self.current_profile_name = profile.name

        if not self.adapter:
            self.logger.error(f"[ERROR] No se pudo obtener el adaptador para '{target_engine}'")
            return False

        # Aplicar parámetros específicos del perfil
        if target_engine == "kokoro" and profile.kokoro_blend:
            if hasattr(self.adapter, "set_blend"):
                self.adapter.set_blend(profile.kokoro_blend)
        elif target_engine == "edge_tts" and profile.edge_voice:
            if hasattr(self.adapter, "set_voice"):
                self.adapter.set_voice(profile.edge_voice)
        elif target_engine == "piper" and profile.piper_speaker_id is not None:
            self.tts_config.piper.speaker_id = profile.piper_speaker_id

        return True


    def _resolve_device(self, target_name: Optional[str]) -> Optional[int]:
        """Busca el ID del dispositivo de audio por nombre; si no lo halla, usa el default del sistema."""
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
        """
        Sintetiza una oración delegando en el adaptador activo.
        Garantiza la salida de un AudioChunk estandarizado.
        """
        if not self.adapter:
            self.logger.error("[ERROR] No hay ningún adaptador TTS activo para sintetizar.")
            return None

        return await self.adapter.synthesize(sentence)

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
