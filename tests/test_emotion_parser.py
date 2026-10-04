"""Pruebas unitarias para el parser de emociones y limpieza de texto."""
import pytest
from src.common.types import Emotion
from src.brain.emotion_parser import extract_emotion, clean_text_for_tts


def test_extract_emotion_exact():
    text = "[feliz] ¡Hola amigo! ¿Cómo estás hoy?"
    emotion, clean = extract_emotion(text)
    assert emotion == Emotion.FELIZ
    assert clean == "¡Hola amigo! ¿Cómo estás hoy?"


def test_extract_emotion_case_insensitive():
    text = "[ENOJADO] No me toques los cables."
    emotion, clean = extract_emotion(text)
    assert emotion == Emotion.ENOJADO
    assert clean == "No me toques los cables."


def test_extract_emotion_fallback_neutral():
    text = "Hola, se me olvidó poner corchetes."
    emotion, clean = extract_emotion(text)
    assert emotion == Emotion.NEUTRAL
    assert clean == text


def test_clean_text_for_tts():
    raw = "[triste] Estoy *suspirando* muy **triste** hoy... #robot"
    cleaned = clean_text_for_tts(raw)
    assert "[triste]" not in cleaned
    assert "*" not in cleaned
    assert "#" not in cleaned
    assert "Estoy muy triste hoy..." in cleaned


def test_extract_emotion_synonyms():
    text = "[cínico] ¿Servos mal? Por favor..."
    emotion, clean = extract_emotion(text)
    assert emotion == Emotion.ENOJADO
    assert clean == "¿Servos mal? Por favor..."

    text2 = "[alegre] ¡Qué buen chiste!"
    emotion2, clean2 = extract_emotion(text2)
    assert emotion2 == Emotion.FELIZ
