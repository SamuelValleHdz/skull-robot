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
            # "auto" o "mock": se inicializa con MockTransport seguro hasta resolver en initialize()
            self.transport = MockTransport(logger=self.logger)

    async def initialize(self) -> bool:
        """Inicializa el transporte con autodetección (Serial -> MQTT -> Mock) o manual."""
        t_type = self.config.servos.transport.lower().strip()

        if t_type == "auto":
            # 1. Prioridad: Cable USB directo (baja latencia y confiabilidad)
            serial_t = SerialTransport(self.config.servos, logger=self.logger)
            port = serial_t._resolve_port()
            if port and await serial_t.connect():
                self.transport = serial_t
                self.logger.info(f"[SUCCESS] Modo AUTO: ESP32 conectado por cable Serial en {port}.")
                await self.to_neutral()
                return True

            if not port:
                self.logger.info("[INFO] Modo AUTO: No se detectó cable USB. Buscando conexión Wi-Fi/MQTT...")
            else:
                self.logger.warning(f"[WARNING] Modo AUTO: No se pudo abrir {port}. Intentando fallback MQTT...")

            # 2. Inalámbrico: Broker MQTT
            mqtt_t = MqttTransport(
                broker_host=self.config.servos.mqtt_broker,
                broker_port=self.config.servos.mqtt_port,
                topic=self.config.servos.mqtt_topic,
                logger=self.logger,
            )
            if await mqtt_t.connect():
                self.transport = mqtt_t
                self.logger.info(
                    f"[SUCCESS] Modo AUTO: ESP32 conectado vía MQTT ({self.config.servos.mqtt_broker}:{self.config.servos.mqtt_port})."
                )
                await self.to_neutral()
                return True

            # 3. Fallback final virtual
            self.logger.warning(
                "[WARNING] Modo AUTO: Sin conexión física (Serial ni MQTT). Usando MockTransport virtual."
            )
            self.transport = MockTransport(logger=self.logger)
            await self.transport.connect()
            await self.to_neutral()
            return True

        # Modo manual explícito ("serial", "mqtt" o "mock")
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
        Reproduce el bloque de audio en el dispositivo físico y transmite
        la coreografía de lip-sync completa en un solo paquete (Timeline buffering).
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

        # 1. Precalcular la trayectoria de la mandíbula para toda la frase
        total_bytes = len(chunk.pcm_data)
        trajectory: list[int] = []
        min_mouth = self.config.servos.mouth.max
        max_mouth = self.config.servos.mouth.min
        last_cmd = None

        for offset in range(0, total_bytes, bytes_per_window):
            window = chunk.pcm_data[offset : offset + bytes_per_window]
            cmd = self.lipsync.map_command(window, chunk.emotion)
            trajectory.append(int(cmd.mouth))
            min_mouth = min(min_mouth, cmd.mouth)
            max_mouth = max(max_mouth, cmd.mouth)
            last_cmd = cmd

        ci = last_cmd.eyebrow_left if last_cmd else self.config.servos.eyebrow_left.neutral
        cd = last_cmd.eyebrow_right if last_cmd else self.config.servos.eyebrow_right.neutral

        # 2. Transmitir la coreografía completa al ESP32 (UN SOLO paquete de red)
        await self.transport.send_sequence(ci, cd, trajectory)

        # 3. Iniciar reproducción física de audio en sounddevice
        sd.play(float_audio, sample_rate, device=output_device_id)

        # 4. Compensación opcional para bocinas Bluetooth
        if self.config.audio.bt_delay_ms > 0:
            await asyncio.sleep(self.config.audio.bt_delay_ms / 1000.0)

        # 5. Esperar de forma asíncrona a que termine la reproducción del audio
        duration_s = len(float_audio) / float(sample_rate)
        remaining_sleep = max(0.0, duration_s - (self.config.audio.bt_delay_ms / 1000.0))
        await asyncio.sleep(remaining_sleep)
        await loop.run_in_executor(None, sd.wait)

        # 6. Regresar a posición de reposo
        await self.to_neutral()

        if last_cmd is not None:
            self.logger.info(
                f"[TELEMETRY] Frase #{chunk.sentence_index} | Timeline: {len(trajectory)} frames ({duration_s:.2f}s) | "
                f"Boca rango: [{min_mouth}° - {max_mouth}°] (máx config: {self.config.servos.mouth.max}°) | "
                f"Cejas: CI={ci}°, CD={cd}° | Emoción: [{chunk.emotion.value.upper()}]"
            )

    async def shutdown(self) -> None:
        """Cierra el transporte y apaga la conexión con el hardware."""
        await self.to_neutral()
        if self.transport:
            await self.transport.close()
