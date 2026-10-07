"""Módulo de captura de micrófono con detección de silencio y anti-eco para Dr. Bones."""
import asyncio
from collections import deque
import logging
import time
from typing import Optional, List
import numpy as np
import sounddevice as sd

from src.common.config import MicConfig
from src.common.logger import setup_logger


class MicListener:
    """Escucha continua del micrófono con detección de actividad vocal (VAD por energía) y anti-eco."""

    def __init__(self, config: MicConfig, logger: Optional[logging.Logger] = None):
        self.config = config
        self.logger = logger or setup_logger("brain.mic")
        self.sample_rate = config.sample_rate
        self.device_id = self._resolve_input_device(config.input_device)

        # Control de anti-eco (cuando el robot habla, no escuchamos)
        self.is_robot_speaking = False

        # Cola para comunicar audio entre el callback de audio y asyncio
        self._audio_queue: Optional[asyncio.Queue] = None
        self._stream: Optional[sd.InputStream] = None
        self._is_running = False

    def _resolve_input_device(self, target_name: Optional[str]) -> Optional[int]:
        """Busca el ID del dispositivo de entrada por nombre."""
        if not target_name:
            return None

        try:
            devices = sd.query_devices()
            target_lower = target_name.lower()
            for idx, dev in enumerate(devices):
                if dev.get("max_input_channels", 0) > 0 and target_lower in dev.get("name", "").lower():
                    self.logger.info(f"[INFO] Micrófono de entrada asignado: [{idx}] {dev['name']}")
                    return idx

            self.logger.warning(
                f"[WARNING] Micrófono '{target_name}' no encontrado. Usando entrada por defecto."
            )
        except Exception as e:
            self.logger.warning(f"[WARNING] Error al consultar dispositivos de entrada: {e}")

        return None

    def _audio_callback(self, indata: np.ndarray, frames: int, time_info: dict, status: sd.CallbackFlags) -> None:
        """Callback llamado por sounddevice en cada bloque de audio entrante."""
        if status:
            self.logger.debug(f"[DEBUG] Mic status: {status}")

        if not self._is_running or self._audio_queue is None:
            return

        # Si el robot está hablando, descartamos el audio (anti-eco)
        if self.is_robot_speaking:
            return

        # Copiar y asegurar float32 mono
        chunk = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()

        # Poner en la cola asíncrona de forma segura
        try:
            self._audio_queue.put_nowait(chunk)
        except asyncio.QueueFull:
            pass

    async def start(self) -> None:
        """Inicia el stream de captura de audio."""
        if self._is_running:
            return

        self._audio_queue = asyncio.Queue(maxsize=100)
        self._is_running = True

        block_size = int(self.sample_rate * 0.05)  # Bloques de 50 ms

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=1,
            dtype="float32",
            blocksize=block_size,
            device=self.device_id,
            callback=self._audio_callback,
        )
        self._stream.start()
        self.logger.info(
            f"[SUCCESS] Captura de micrófono activa ({self.sample_rate} Hz, bloque={block_size} samples)."
        )

    async def stop(self) -> None:
        """Detiene el stream de captura de audio."""
        self._is_running = False
        if self._stream:
            self._stream.stop()
            self._stream.close()
            self._stream = None

        self._audio_queue = None
        self.logger.info("[INFO] Captura de micrófono detenida.")

    def drain_queue(self) -> None:
        """Descarta cualquier audio residual acumulado en la cola asíncrona."""
        if self._audio_queue is not None:
            while not self._audio_queue.empty():
                try:
                    self._audio_queue.get_nowait()
                except (asyncio.QueueEmpty, ValueError):
                    break

    def pause_listening(self) -> None:
        """Pausa la captura descartando el audio entrante durante procesamiento STT/LLM/TTS."""
        self.is_robot_speaking = True
        self.drain_queue()

    def resume_listening(self) -> None:
        """Reactiva la captura de audio purgando residuos previos o eco."""
        self.drain_queue()
        self.is_robot_speaking = False

    async def listen_sentence(self) -> Optional[np.ndarray]:
        """
        Escucha hasta detectar que el usuario comenzó a hablar y posteriormente
        hizo una pausa/silencio de duración `silence_duration_s`.
        Retorna el array completo de audio (float32 a 16kHz) o None si se cancela.
        """
        if not self._is_running or self._audio_queue is None:
            await self.start()

        # Drenar cola para empezar limpios de cualquier audio residual
        self.drain_queue()

        # Buffer circular para conservar ~300ms de audio previo al disparo (evita cortar consonantes iniciales)
        pre_buffer_size = int(0.3 / 0.05)  # ~6 bloques de 50ms
        pre_buffer: deque = deque(maxlen=pre_buffer_size)

        recorded_chunks: List[np.ndarray] = []
        is_speaking = False
        silence_start_time: Optional[float] = None
        recording_start_time: Optional[float] = None

        while self._is_running:
            try:
                # Esperar chunk de audio (máximo 100ms)
                chunk = await asyncio.wait_for(self._audio_queue.get(), timeout=0.2)
            except asyncio.TimeoutError:
                continue

            # Calcular volumen RMS del bloque
            rms = float(np.sqrt(np.mean(chunk**2))) if len(chunk) > 0 else 0.0
            now = time.time()

            if not is_speaking:
                pre_buffer.append(chunk)

                # Detección de inicio de habla
                if rms >= self.config.energy_threshold:
                    is_speaking = True
                    recording_start_time = now
                    silence_start_time = None
                    self.logger.debug(f"[DEBUG] Inicio de voz detectado (RMS={rms:.4f})")

                    # Vaciar el pre-buffer al inicio de la grabación
                    recorded_chunks.extend(list(pre_buffer))
                    pre_buffer.clear()
            else:
                # Ya estamos grabando
                recorded_chunks.append(chunk)

                # Verificar límite máximo de duración por seguridad
                if recording_start_time and (now - recording_start_time) >= self.config.max_speech_duration_s:
                    self.logger.info("[INFO] Se alcanzó la duración máxima de habla. Cerrando oración.")
                    break

                # Detección de silencio post-habla
                if rms < self.config.energy_threshold:
                    if silence_start_time is None:
                        silence_start_time = now
                    elif (now - silence_start_time) >= self.config.silence_duration_s:
                        self.logger.debug(
                            f"[DEBUG] Silencio detectado ({self.config.silence_duration_s}s). Cerrando oración."
                        )
                        break
                else:
                    # El usuario sigue hablando, reiniciar temporizador de silencio
                    silence_start_time = None

        if not recorded_chunks:
            return None

        full_audio = np.concatenate(recorded_chunks, axis=0).astype(np.float32)
        duration_s = len(full_audio) / self.sample_rate

        # Descartar ruidos ultracortos menores a 350 ms
        if duration_s < 0.35:
            self.logger.debug(f"[DEBUG] Audio descartado por ser demasiado corto ({duration_s:.2f}s).")
            return None

        self.logger.info(f"[SUCCESS] Frase capturada: {duration_s:.2f}s ({len(full_audio)} muestras).")
        return full_audio
