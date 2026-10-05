"""Capa de transporte desacoplada para comunicación con los actuadores del robot (ESP32)."""
import abc
import asyncio
import glob
import logging
from typing import Optional
import serial

from src.common.config import ServosConfig
from src.common.types import ServoCommand
from src.common.logger import setup_logger


class BaseTransport(abc.ABC):
    """Interfaz abstracta que desacopla la lógica de control del medio físico (Serial, MQTT, Mock)."""

    @abc.abstractmethod
    async def connect(self) -> bool:
        """Establece conexión con el transporte. Retorna True si tuvo éxito."""
        pass

    @abc.abstractmethod
    async def send(self, command: ServoCommand) -> bool:
        """Transmite una orden de posición a los servos."""
        pass

    @abc.abstractmethod
    async def send_sequence(self, eyebrow_left: int, eyebrow_right: int, mouth_trajectory: list[int]) -> bool:
        """Transmite una secuencia completa de animación precalculada (Timeline buffering)."""
        pass

    @abc.abstractmethod
    async def send_raw(self, line: str) -> bool:
        """Transmite una línea de texto arbitraria terminada en comando crudo."""
        pass

    @abc.abstractmethod
    async def close(self) -> None:
        """Cierra el transporte de forma ordenada y retorna a neutral."""
        pass

    @property
    @abc.abstractmethod
    def is_connected(self) -> bool:
        """Indica si el transporte se encuentra activo y listo."""
        pass


class MockTransport(BaseTransport):
    """Transporte simulado para pruebas de software sin ESP32 físico."""

    def __init__(self, logger: Optional[logging.Logger] = None):
        self.logger = logger or setup_logger("controller.mock")
        self._connected = False
        self.last_command: Optional[ServoCommand] = None
        self.last_sequence: Optional[tuple[int, int, list[int]]] = None

    async def connect(self) -> bool:
        self._connected = True
        self.logger.info("[INFO] MockTransport conectado (servos virtuales).")
        return True

    async def send(self, command: ServoCommand) -> bool:
        if not self._connected:
            return False
        self.last_command = command
        self.logger.debug(f"[MOCK-SERVO] {command.to_serial_line().strip()}")
        return True

    async def send_raw(self, line: str) -> bool:
        if not self._connected:
            return False
        self.logger.debug(f"[MOCK-RAW] {line.strip()}")
        return True

    async def send_sequence(self, eyebrow_left: int, eyebrow_right: int, mouth_trajectory: list[int]) -> bool:
        if not self._connected:
            return False
        self.last_sequence = (eyebrow_left, eyebrow_right, mouth_trajectory)
        payload = f"SEQ:CI={eyebrow_left},CD={eyebrow_right}|" + ",".join(str(m) for m in mouth_trajectory)
        return await self.send_raw(payload)

    async def close(self) -> None:
        self._connected = False
        self.logger.info("[INFO] MockTransport desconectado.")

    @property
    def is_connected(self) -> bool:
        return self._connected


class SerialTransport(BaseTransport):
    """Transporte físico por puerto serie USB hacia el ESP32 con auto-reconexión."""

    def __init__(self, config: ServosConfig, logger: Optional[logging.Logger] = None):
        self.config = config
        self.logger = logger or setup_logger("controller.serial")
        self._ser: Optional[serial.Serial] = None
        self._connected = False
        self._last_reconnect_attempt = 0.0
        self._current_port: Optional[str] = None
        self._reader_task: Optional[asyncio.Task] = None

    def _resolve_port(self) -> Optional[str]:
        """Verifica el puerto configurado o busca puertos seriales compatibles."""
        ports = sorted(glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*"))
        if self.config.serial_port in ports:
            return self.config.serial_port
        if ports:
            if ports[0] != self._current_port:
                self.logger.warning(
                    f"[WARNING] Puerto preferido '{self.config.serial_port}' no disponible. Usando: {ports[0]}"
                )
            return ports[0]
        return None

    async def connect(self) -> bool:
        port = self._resolve_port()
        if not port:
            self.logger.error("[ERROR] No se detectó ningún ESP32 en /dev/ttyUSB* o /dev/ttyACM*.")
            return False

        loop = asyncio.get_running_loop()

        def _open():
            try:
                ser = serial.Serial(port, baudrate=self.config.baudrate, timeout=0.1)
                ser.reset_input_buffer()
                return ser
            except Exception as e:
                self.logger.error(f"[ERROR] Error al abrir puerto serial {port}: {e}")
                return None

        # Cerrar conexión previa si existía
        if self._reader_task and not self._reader_task.done():
            self._reader_task.cancel()
            self._reader_task = None

        if self._ser and self._ser.is_open:
            try:
                self._ser.close()
            except Exception:
                pass

        self._ser = await loop.run_in_executor(None, _open)
        if self._ser and self._ser.is_open:
            self._connected = True
            self._current_port = port
            self.logger.info(f"[SUCCESS] Conectado al ESP32 en {port} a {self.config.baudrate} baudios.")
            self._reader_task = asyncio.create_task(self._start_reader())
            return True

        self._connected = False
        return False

    async def _start_reader(self) -> None:
        """Escucha en background las respuestas y eventos de telemetría del ESP32."""
        loop = asyncio.get_running_loop()
        while self._connected and self._ser and self._ser.is_open:
            try:
                line_bytes = await loop.run_in_executor(None, self._ser.readline)
                if line_bytes:
                    line = line_bytes.decode("utf-8", errors="replace").strip()
                    if not line:
                        continue
                    if "SKULL ROBOT FIRMWARE" in line:
                        self.logger.warning(
                            "[WARNING] [ESP32 REBOOT] El microcontrolador se reinició (posible caída de tensión/brownout)."
                        )
                    elif "Watchdog" in line:
                        self.logger.debug(f"[ESP32] {line}")
                    else:
                        self.logger.info(f"[ESP32 -> PC] {line}")
            except (serial.SerialException, OSError) as e:
                self.logger.warning(f"[WARNING] Pérdida de comunicación en lectura serial: {e}")
                self._connected = False
                break
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.logger.debug(f"[DEBUG] Error menor en lector serie: {e}")
                break

    async def _try_reconnect(self) -> bool:
        """Intenta re-escanear puertos y reabrir conexión con cooldown de 1.5s."""
        now = asyncio.get_running_loop().time()
        if now - self._last_reconnect_attempt < 1.5:
            return False
        self._last_reconnect_attempt = now
        self.logger.info("[INFO] Intentando reestablecer conexión con el ESP32...")
        return await self.connect()

    async def send_raw(self, line: str) -> bool:
        if not self._connected or not self._ser or not self._ser.is_open:
            reconnected = await self._try_reconnect()
            if not reconnected:
                return False

        payload = f"{line.strip()}\n".encode("utf-8")
        loop = asyncio.get_running_loop()

        def _write():
            try:
                self._ser.write(payload)
                return True
            except Exception as e:
                self.logger.warning(f"[WARNING] Error enviando trama serial al ESP32: {e}")
                self._connected = False
                return False

        return await loop.run_in_executor(None, _write)

    async def send(self, command: ServoCommand) -> bool:
        return await self.send_raw(command.to_serial_line())

    async def send_sequence(self, eyebrow_left: int, eyebrow_right: int, mouth_trajectory: list[int]) -> bool:
        payload = f"SEQ:CI={eyebrow_left},CD={eyebrow_right}|" + ",".join(str(m) for m in mouth_trajectory)
        return await self.send_raw(payload)

    async def close(self) -> None:
        if self._reader_task and not self._reader_task.done():
            self._reader_task.cancel()
            self._reader_task = None

        if self._ser:
            try:
                if self._ser.is_open:
                    neutral_cmd = f"M:{self.config.mouth.neutral},CI:{self.config.eyebrow_left.neutral},CD:{self.config.eyebrow_right.neutral}\n"
                    self._ser.write(neutral_cmd.encode("utf-8"))
                    self._ser.close()
            except Exception:
                pass
        self._connected = False
        self._ser = None
        self._current_port = None
        self.logger.info("[INFO] Puerto serial hacia el ESP32 cerrado.")

    @property
    def is_connected(self) -> bool:
        return self._connected and self._ser is not None and self._ser.is_open


class MqttTransport(BaseTransport):
    """
    Transporte preparado para comunicación inalámbrica (WiFi/MQTT) con el ESP32.
    Diseñado para integración en la Fase 3 de red.
    """

    def __init__(
        self,
        broker_host: str = "localhost",
        broker_port: int = 1883,
        topic: str = "skull/servos",
        logger: Optional[logging.Logger] = None,
    ):
        self.broker_host = broker_host
        self.broker_port = broker_port
        self.topic = topic
        self.logger = logger or setup_logger("controller.mqtt")
        self._connected = False
        self._client: Optional[object] = None

    async def connect(self) -> bool:
        self.logger.info(
            f"[INFO] Conectando a broker MQTT en {self.broker_host}:{self.broker_port} (topic '{self.topic}')..."
        )
        try:
            import paho.mqtt.client as mqtt
        except ImportError:
            self.logger.error(
                "[ERROR] Librería paho-mqtt no encontrada. Instálala con: pip install paho-mqtt"
            )
            return False

        loop = asyncio.get_running_loop()

        def _setup_mqtt():
            try:
                if hasattr(mqtt, "CallbackAPIVersion"):
                    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
                else:
                    client = mqtt.Client()

                def on_connect(c, userdata, flags, rc, properties=None):
                    if rc == 0:
                        self.logger.info(
                            f"[SUCCESS] Conectado exitosamente al broker MQTT ({self.broker_host}:{self.broker_port})."
                        )
                        c.subscribe("skull/status")
                    else:
                        self.logger.warning(f"[WARNING] Fallo de conexión MQTT con código: {rc}")

                def on_disconnect(c, userdata, flags_or_rc, rc_or_props=None, properties=None):
                    self.logger.warning("[WARNING] Desconectado del broker MQTT.")
                    self._connected = False

                def on_message(c, userdata, msg):
                    status_payload = msg.payload.decode("utf-8", errors="replace")
                    self.logger.debug(f"[ESP32 Heartbeat] Estado: {status_payload}")

                client.on_connect = on_connect
                client.on_disconnect = on_disconnect
                client.on_message = on_message
                client.connect(self.broker_host, self.broker_port, keepalive=60)
                client.loop_start()
                return client
            except Exception as e:
                self.logger.error(
                    f"[ERROR] No se pudo conectar al broker MQTT ({self.broker_host}:{self.broker_port}): {e}"
                )
                return None

        client = await loop.run_in_executor(None, _setup_mqtt)
        if client:
            self._client = client
            self._connected = True
            return True

        self._connected = False
        return False

    async def send_raw(self, line: str) -> bool:
        if not self._connected or not self._client:
            return False

        payload = line.strip()
        try:
            info = self._client.publish(self.topic, payload, qos=0)
            return info.rc == 0
        except Exception as e:
            self.logger.warning(f"[WARNING] Error publicando mensaje MQTT: {e}")
            return False

    async def send(self, command: ServoCommand) -> bool:
        return await self.send_raw(command.to_serial_line())

    async def send_sequence(self, eyebrow_left: int, eyebrow_right: int, mouth_trajectory: list[int]) -> bool:
        payload = f"SEQ:CI={eyebrow_left},CD={eyebrow_right}|" + ",".join(str(m) for m in mouth_trajectory)
        return await self.send_raw(payload)


    async def close(self) -> None:
        if self._client and self._connected:
            try:
                self._client.publish(self.topic, "M:0,CI:90,CD:90", qos=0)
                self._client.loop_stop()
                self._client.disconnect()
            except Exception:
                pass
        self._connected = False
        self._client = None
        self.logger.info("[INFO] Cliente MQTT desconectado.")

    @property
    def is_connected(self) -> bool:
        return self._connected and self._client is not None
