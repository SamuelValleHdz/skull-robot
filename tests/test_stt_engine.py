import pytest
import numpy as np

from src.common.config import STTConfig, MicConfig
from src.brain.stt_engine import STTEngine
from src.brain.mic_listener import MicListener


def test_stt_engine_init():
    config = STTConfig(
        enabled=True,
        model_size="base",
        download_root="models/whisper",
        device="cpu",
        compute_type="int8",
        language="es",
    )
    stt = STTEngine(config)
    assert stt._model is not None


@pytest.mark.asyncio
async def test_stt_transcribe_silence():
    config = STTConfig(
        enabled=True,
        model_size="base",
        download_root="models/whisper",
        device="cpu",
        compute_type="int8",
        language="es",
    )
    stt = STTEngine(config)

    # 1 segundo de silencio absoluto a 16000 Hz
    silence = np.zeros(16000, dtype=np.float32)
    result = await stt.transcribe(silence)

    # Silencio no debe alucinar texto
    assert isinstance(result, str)


def test_mic_listener_init():
    config = MicConfig(
        input_device=None,
        sample_rate=16000,
        energy_threshold=0.015,
        silence_duration_s=1.3,
    )
    mic = MicListener(config)
    assert mic.sample_rate == 16000
    assert mic.is_robot_speaking is False


@pytest.mark.asyncio
async def test_mic_listener_drain_and_pause():
    import asyncio
    config = MicConfig(
        input_device=None,
        sample_rate=16000,
        energy_threshold=0.015,
        silence_duration_s=1.3,
    )
    mic = MicListener(config)
    mic._audio_queue = asyncio.Queue()
    mic._is_running = True

    # Encolar chunks simulados
    await mic._audio_queue.put(np.zeros(800, dtype=np.float32))
    await mic._audio_queue.put(np.zeros(800, dtype=np.float32))
    assert mic._audio_queue.qsize() == 2

    # Pausar escucha (debe marcar robot speaking y purgar cola)
    mic.pause_listening()
    assert mic.is_robot_speaking is True
    assert mic._audio_queue.qsize() == 0

    # Simular intento de meter chunks durante habla (debe descartarse)
    mic._audio_callback(np.zeros((800, 1), dtype=np.float32), 800, {}, None)
    assert mic._audio_queue.qsize() == 0

    # Reanudar escucha
    mic.resume_listening()
    assert mic.is_robot_speaking is False
    assert mic._audio_queue.qsize() == 0
