"""Brain module: LLM streaming, emotion parsing, sentence buffering, and TTS."""
from .emotion_parser import extract_emotion, clean_text_for_tts
from .sentence_buffer import SentenceBuffer
from .tts_engine import TTSEngine
from .llm_client import LMStudioClient
from .speech_pipeline import SpeechPipeline

__all__ = [
    "extract_emotion",
    "clean_text_for_tts",
    "SentenceBuffer",
    "TTSEngine",
    "LMStudioClient",
    "SpeechPipeline",
]
