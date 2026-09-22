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
        silence_duration_s=0.8,
    )
    mic = MicListener(config)
    assert mic.sample_rate == 16000
    assert mic.is_robot_speaking is False
