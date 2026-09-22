"""Prueba de integración para la síntesis de TTS en memoria (Piper y edge-tts)."""
import pytest
from src.common.config import TTSConfig, AudioConfig, PiperConfig, KokoroConfig, EdgeTTSConfig
from src.common.types import SpeechSentence, Emotion
from src.brain.tts_engine import TTSEngine


@pytest.mark.asyncio
async def test_tts_piper_synthesis():
    tts_config = TTSConfig(
        engine="piper",
        piper=PiperConfig(
            model_path="models/piper/es_MX-cortana-19669-epoch-high.onnx",
            config_path="models/piper/es_MX-cortana-19669-epoch-high.onnx.json",
        ),
    )
    audio_config = AudioConfig(sample_rate=22050)
    engine = TTSEngine(tts_config, audio_config)

    sentence = SpeechSentence(
        text="Hola, probando síntesis con Cortana.",
        emotion=Emotion.FELIZ,
        sentence_index=0,
        is_final=True,
    )

    chunk = await engine.synthesize(sentence)

    assert chunk is not None
    assert chunk.sample_rate == 22050
    assert chunk.emotion == Emotion.FELIZ
    assert len(chunk.pcm_data) > 0
    assert chunk.duration_ms > 500


@pytest.mark.asyncio
async def test_tts_kokoro_synthesis():
    tts_config = TTSConfig(
        engine="kokoro",
        kokoro=KokoroConfig(
            model_path="models/kokoro/kokoro-v1.0.onnx",
            voices_path="models/kokoro/voices-v1.0.bin",
            lang="es",
            blend={"em_santa": 0.3, "em_alex": 0.7},
        ),
    )
    audio_config = AudioConfig(sample_rate=24000)
    engine = TTSEngine(tts_config, audio_config)

    sentence = SpeechSentence(
        text="Hola, soy el doctor Bones.",
        emotion=Emotion.NEUTRAL,
        sentence_index=0,
        is_final=True,
    )

    chunk = await engine.synthesize(sentence)

    assert chunk is not None
    assert chunk.sample_rate == 24000
    assert chunk.emotion == Emotion.NEUTRAL
    assert len(chunk.pcm_data) > 0
    assert chunk.duration_ms > 300


@pytest.mark.asyncio
async def test_tts_edge_synthesis():
    tts_config = TTSConfig(
        engine="edge_tts",
        edge_tts=EdgeTTSConfig(
            voice="es-MX-DaliaNeural",
        ),
    )
    audio_config = AudioConfig(sample_rate=24000)
    engine = TTSEngine(tts_config, audio_config)

    sentence = SpeechSentence(
        text="Hola, probando síntesis con Edge TTS.",
        emotion=Emotion.FELIZ,
        sentence_index=0,
        is_final=True,
    )

    chunk = await engine.synthesize(sentence)

    assert chunk is not None
    assert chunk.sample_rate == 24000
    assert chunk.emotion == Emotion.FELIZ
    assert len(chunk.pcm_data) > 0
    assert chunk.duration_ms > 300
