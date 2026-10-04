"""Fachada orquestadora para control del robot: sincronización de audio, lip-sync y servos."""
import asyncio
import logging
from typing import Optional
import numpy as np
import sounddevice as sd

from src.common.config import AppConfig
from src.common.types import AudioChunk, ServoCommand
from src.common.logger import setup_logger
from src.controller.transport import BaseTransport, SerialTransport, MockTransport, MqttTransport
from src.controller.lipsync import RMSLipSync


class SkullRobotController:
    """Controlador central que sincroniza la reproducción de audio con el movimiento de los servos."""

    def __init__(self, config: AppConfig, logger: Optional[logging.Logger] = None):
        self.config = config
        self.logger = logger or setup_logger("controller.skull")
        self.lipsync = RMSLipSync(config.servos)

        # Selección de transporte según configuración
        t_type = config.servos.transport.lower().strip()
        if t_type == "serial":
            self.transport: BaseTransport = SerialTransport(config.servos, logger=self.logger)
        elif t_type == "mqtt":
            self.transport = MqttTransport(
                broker_host=config.servos.mqtt_broker,
                broker_port=config.servos.mqtt_port,
                topic=config.servos.mqtt_topic,
                logger=self.logger,
            )
        else:
            self.transport = MockTransport(logger=self.logger)

    async def initialize(self) -> bool:
        """Inicializa el transporte con fallback seguro a Mock si el hardware no responde."""
        ok = await self.transport.connect()
        if not ok and (isinstance(self.transport, SerialTransport) or isinstance(self.transport, MqttTransport)):
            self.logger.warning(
                f"[WARNING] No se pudo conectar al hardware ({self.config.servos.transport}). Degradando a MockTransport para no interrumpir la ejecución."
            )
            self.transport = MockTransport(logger=self.logger)
            ok = await self.transport.connect()

        if ok:
            await self.to_neutral()
        return ok

    async def to_neutral(self) -> None:
        """Envía comando neutral (boca cerrada, cejas centradas)."""
        cmd = ServoCommand(
            mouth=self.config.servos.mouth.neutral,
            eyebrow_left=self.config.servos.eyebrow_left.neutral,
            eyebrow_right=self.config.servos.eyebrow_right.neutral,
        )
        await self.transport.send(cmd)
        self.lipsync.reset()

    async def play_audio_and_move(
        self,
        chunk: AudioChunk,
        output_device_id: Optional[int] = None,
    ) -> None:
        """
        Reproduce el bloque de audio en el dispositivo físico y en paralelo
        transmite los comandos de lip-sync y expresión al ESP32 cada 40 ms.
        """
        if not chunk or not chunk.pcm_data:
            return

        sample_rate = chunk.sample_rate
        # Ventana de 40 ms en bytes PCM 16-bit mono: (sample_rate * 0.040) * 2 bytes
        samples_per_window = int(sample_rate * 0.040)
        bytes_per_window = samples_per_window * 2

        # Convertir PCM 16-bit a float32 normalizado (-1.0 a 1.0) para sounddevice
        pcm_int16 = np.frombuffer(chunk.pcm_data, dtype=np.int16)
        float_audio = pcm_int16.astype(np.float32) / 32768.0

        loop = asyncio.get_running_loop()

        # Iniciar reproducción física en hilo de sounddevice
        sd.play(float_audio, sample_rate, device=output_device_id)

        # Compensación de retardo de bocinas Bluetooth
        if self.config.audio.bt_delay_ms > 0:
            await asyncio.sleep(self.config.audio.bt_delay_ms / 1000.0)

        # Transmisión síncrona de tramas cada 40 ms
        total_bytes = len(chunk.pcm_data)
        min_mouth = self.config.servos.mouth.max
        max_mouth = self.config.servos.mouth.min
        last_cmd = None

        for offset in range(0, total_bytes, bytes_per_window):
            window = chunk.pcm_data[offset : offset + bytes_per_window]
            cmd = self.lipsync.map_command(window, chunk.emotion)
            min_mouth = min(min_mouth, cmd.mouth)
            max_mouth = max(max_mouth, cmd.mouth)
            last_cmd = cmd
            await self.transport.send(cmd)
            await asyncio.sleep(0.040)

        # Esperar a que sounddevice termine la reproducción de audio
        await loop.run_in_executor(None, sd.wait)

        # Regresar a posición de reposo
        await self.to_neutral()

        if last_cmd is not None:
            self.logger.info(
                f"[TELEMETRY] Frase #{chunk.sentence_index} | "
                f"Boca rango: [{min_mouth}° - {max_mouth}°] (máx config: {self.config.servos.mouth.max}°) | "
                f"Cejas: CI={last_cmd.eyebrow_left}°, CD={last_cmd.eyebrow_right}° | Emoción: [{chunk.emotion.value.upper()}]"
            )

    async def shutdown(self) -> None:
        """Cierra el transporte y apaga la conexión con el hardware."""
        await self.to_neutral()
        await self.transport.close()
