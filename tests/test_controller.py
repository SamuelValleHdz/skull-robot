"""Pruebas unitarias para el módulo controller (Lip-sync, Mapeo y Transporte)."""
import pytest
import numpy as np

from src.common.config import ServosConfig, AppConfig
from src.common.types import Emotion, AudioChunk
from src.controller.lipsync import RMSLipSync, EMOTION_EYEBROWS
from src.controller.transport import MockTransport, SerialTransport, MqttTransport
from src.controller.skull_controller import SkullRobotController


def generate_pcm_sine(freq: float = 440.0, duration_s: float = 0.1, sample_rate: int = 24000, amplitude: float = 0.5) -> bytes:
    """Genera audio sintético en formato PCM 16-bit little endian mono."""
    t = np.linspace(0, duration_s, int(sample_rate * duration_s), endpoint=False)
    samples = amplitude * np.sin(2 * np.pi * freq * t)
    pcm_int16 = (samples * 32767).astype(np.int16)
    return pcm_int16.tobytes()


def test_lipsync_silence():
    """Valida que el audio mudo produzca RMS cero y boca neutral."""
    config = ServosConfig()
    lipsync = RMSLipSync(config)

    silence = b"\x00" * 960  # 40ms a 24000 Hz (480 samples * 2 bytes = 960 bytes)
    rms = lipsync.compute_rms(silence)
    assert rms == 0.0

    angle = lipsync.rms_to_mouth_angle(rms)
    assert angle == config.mouth.neutral


def test_lipsync_speech_volume():
    """Valida que un volumen representativo de voz abra la mandíbula proporcionalmente."""
    config = ServosConfig()
    lipsync = RMSLipSync(config, min_rms=0.01, max_rms=0.10)

    # Onda senoidal con amplitud media
    sine_pcm = generate_pcm_sine(amplitude=0.08)
    cmd = lipsync.map_command(sine_pcm, Emotion.NEUTRAL)

    assert cmd.mouth > 0
    assert cmd.mouth <= config.mouth.max
    assert 80 <= cmd.eyebrow_left <= 140
    assert 70 <= cmd.eyebrow_right <= 140


def test_lipsync_emotion_mapping():
    """Verifica que las cejas adopten las posiciones simétricas de cada emoción."""
    silence = b"\x00" * 960

    emotions_expected = [
        (Emotion.FELIZ, 115, 105),
        (Emotion.ENOJADO, 82, 72),
        (Emotion.TRISTE, 90, 77),
        (Emotion.SORPRENDIDO, 135, 133),
    ]

    for emotion, ci_target, cd_target in emotions_expected:
        lipsync = RMSLipSync(ServosConfig())
        cmd = lipsync.map_command(silence, emotion)
        # Tolerancia de +/- 5 grados por micro-variación orgánica
        assert abs(cmd.eyebrow_left - ci_target) <= 5
        assert abs(cmd.eyebrow_right - cd_target) <= 5


@pytest.mark.asyncio
async def test_mock_transport_lifecycle():
    """Verifica el ciclo de vida de MockTransport."""
    transport = MockTransport()
    assert not transport.is_connected

    ok = await transport.connect()
    assert ok
    assert transport.is_connected

    lipsync = RMSLipSync(ServosConfig())
    cmd = lipsync.map_command(b"\x00" * 960, Emotion.ENOJADO)
    sent = await transport.send(cmd)
    assert sent
    assert transport.last_command == cmd

    await transport.close()
    assert not transport.is_connected


@pytest.mark.asyncio
async def test_skull_robot_controller_lifecycle(monkeypatch):
    """Verifica la orquestación en SkullRobotController con MockTransport."""
    # Mockear sd.play y sd.wait para no abrir hardware de audio en tests automáticos
    monkeypatch.setattr("sounddevice.play", lambda *args, **kwargs: None)
    monkeypatch.setattr("sounddevice.wait", lambda *args, **kwargs: None)

    app_config = AppConfig()
    app_config.servos.transport = "mock"
    app_config.audio.bt_delay_ms = 0

    controller = SkullRobotController(app_config)
    assert await controller.initialize()

    # Generar un chunk de prueba de 80 ms (2 ventanas de 40ms)
    pcm = generate_pcm_sine(duration_s=0.08, sample_rate=24000, amplitude=0.05)
    chunk = AudioChunk(
        pcm_data=pcm,
        sample_rate=24000,
        emotion=Emotion.FELIZ,
        duration_ms=80.0,
    )

    await controller.play_audio_and_move(chunk)
    # Al finalizar debe quedar en neutral
    mock_trans: MockTransport = controller.transport  # type: ignore
    assert mock_trans.last_command.mouth == 0
    assert mock_trans.last_command.eyebrow_left == 100
    assert mock_trans.last_command.eyebrow_right == 100

    await controller.shutdown()
    assert not controller.transport.is_connected


@pytest.mark.asyncio
async def test_serial_transport_port_resolution(monkeypatch):
    """Valida la resolución dinámica de puertos y el manejo de desconexión."""
    cfg = ServosConfig(serial_port="/dev/ttyUSB99")
    transport = SerialTransport(cfg)

    # Simular puertos encontrados
    monkeypatch.setattr("glob.glob", lambda pat: ["/dev/ttyUSB1"] if "USB" in pat else [])
    resolved = transport._resolve_port()
    assert resolved == "/dev/ttyUSB1"

    # Simular sin puertos
    monkeypatch.setattr("glob.glob", lambda pat: [])
    resolved_none = transport._resolve_port()
    assert resolved_none is None
    assert not await transport.connect()


@pytest.mark.asyncio
async def test_mqtt_transport_fallback_in_controller(monkeypatch):
    """Valida que si el broker MQTT no responde, el controlador degrade limpiamente a Mock."""
    monkeypatch.setattr("sounddevice.play", lambda *args, **kwargs: None)
    monkeypatch.setattr("sounddevice.wait", lambda *args, **kwargs: None)

    app_config = AppConfig()
    app_config.servos.transport = "mqtt"
    app_config.servos.mqtt_broker = "127.0.0.1"
    app_config.servos.mqtt_port = 59999  # Puerto cerrado

    controller = SkullRobotController(app_config)
    # Debe inicializarse degradando a MockTransport sin lanzar excepción
    ok = await controller.initialize()
    assert ok
    assert isinstance(controller.transport, MockTransport)
    await controller.shutdown()


@pytest.mark.asyncio
async def test_auto_transport_prefers_serial(monkeypatch):
    """Valida que el modo AUTO priorice el cable Serial si está disponible."""
    monkeypatch.setattr("sounddevice.play", lambda *args, **kwargs: None)
    monkeypatch.setattr("sounddevice.wait", lambda *args, **kwargs: None)

    app_config = AppConfig()
    app_config.servos.transport = "auto"

    monkeypatch.setattr(SerialTransport, "_resolve_port", lambda self: "/dev/ttyUSB0")
    async def mock_serial_connect(self):
        self._connected = True
        return True
    monkeypatch.setattr(SerialTransport, "connect", mock_serial_connect)

    controller = SkullRobotController(app_config)
    ok = await controller.initialize()
    assert ok
    assert isinstance(controller.transport, SerialTransport)
    await controller.shutdown()


@pytest.mark.asyncio
async def test_auto_transport_falls_back_to_mqtt(monkeypatch):
    """Valida que el modo AUTO use MQTT si no se detecta cable Serial."""
    monkeypatch.setattr("sounddevice.play", lambda *args, **kwargs: None)
    monkeypatch.setattr("sounddevice.wait", lambda *args, **kwargs: None)

    app_config = AppConfig()
    app_config.servos.transport = "auto"

    monkeypatch.setattr(SerialTransport, "_resolve_port", lambda self: None)
    async def mock_mqtt_connect(self):
        self._connected = True
        return True
    monkeypatch.setattr(MqttTransport, "connect", mock_mqtt_connect)

    controller = SkullRobotController(app_config)
    ok = await controller.initialize()
    assert ok
    assert isinstance(controller.transport, MqttTransport)
    await controller.shutdown()


@pytest.mark.asyncio
async def test_auto_transport_falls_back_to_mock_when_both_unavailable(monkeypatch):
    """Valida que el modo AUTO degrade a Mock si no hay ni Serial ni MQTT."""
    monkeypatch.setattr("sounddevice.play", lambda *args, **kwargs: None)
    monkeypatch.setattr("sounddevice.wait", lambda *args, **kwargs: None)

    app_config = AppConfig()
    app_config.servos.transport = "auto"

    monkeypatch.setattr(SerialTransport, "_resolve_port", lambda self: None)
    async def mock_mqtt_fail(self):
        return False
    monkeypatch.setattr(MqttTransport, "connect", mock_mqtt_fail)

    controller = SkullRobotController(app_config)
    ok = await controller.initialize()
    assert ok
    assert isinstance(controller.transport, MockTransport)
    await controller.shutdown()


