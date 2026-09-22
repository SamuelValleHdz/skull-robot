"""Submódulo de adaptadores para motores de síntesis de voz (TTS)."""
from src.brain.tts.base import BaseTTSAdapter
from src.brain.tts.kokoro_adapter import KokoroTTSAdapter
from src.brain.tts.piper_adapter import PiperTTSAdapter
from src.brain.tts.edge_adapter import EdgeTTSAdapter

__all__ = [
    "BaseTTSAdapter",
    "KokoroTTSAdapter",
    "PiperTTSAdapter",
    "EdgeTTSAdapter",
]
