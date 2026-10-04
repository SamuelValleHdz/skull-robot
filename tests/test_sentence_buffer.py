"""Pruebas unitarias para el buffer de oraciones en streaming."""
import pytest
from src.common.types import Emotion
from src.brain.sentence_buffer import SentenceBuffer


def test_streaming_sentence_split():
    buf = SentenceBuffer(min_chars=4)
    tokens = [
        "[", "sor", "pren", "dido", "] ",
        "¡No ", "puedo ", "creer ", "lo ", "que ", "dices! ",
        "Esto ", "es ", "increíble. ",
        "¿De ", "verdad ", "funciona?"
    ]

    sentences = []
    for t in tokens:
        ready = buf.feed(t)
        sentences.extend(ready)

    remaining = buf.flush()
    sentences.extend(remaining)

    assert len(sentences) == 3
    assert sentences[0].emotion == Emotion.SORPRENDIDO
    assert "creer lo que dices!" in sentences[0].text
    assert sentences[1].text == "Esto es increíble."
    assert sentences[2].text == "¿De verdad funciona?"


def test_abbreviation_not_split():
    buf = SentenceBuffer()
    tokens = ["El ", "Dr. ", "García ", "llegó ", "tarde. "]
    sentences = []
    for t in tokens:
        sentences.extend(buf.feed(t))
    sentences.extend(buf.flush())

    # No debe cortar en "Dr."
    assert len(sentences) == 1
    assert "Dr. García llegó tarde." in sentences[0].text


def test_stream_without_emotion_tag():
    buf = SentenceBuffer(min_chars=4)
    tokens = ["Hola ", "mundo. ", "¿Cómo ", "va?"]
    sentences = []
    for t in tokens:
        sentences.extend(buf.feed(t))
    sentences.extend(buf.flush())

    assert len(sentences) == 2
    assert sentences[0].emotion == Emotion.NEUTRAL
    assert sentences[0].text == "Hola mundo."
    assert sentences[1].text == "¿Cómo va?"


def test_default_accumulates_short_clauses():
    """Verifica que oraciones cortas se agrupen con fluidez bajo el default de 30 chars."""
    buf = SentenceBuffer()  # min_chars=30 por defecto
    tokens = ["¡No! ", "¿En ", "serio? ", "Esto ", "es ", "el ", "colmo."]
    sentences = []
    for t in tokens:
        sentences.extend(buf.feed(t))
    sentences.extend(buf.flush())

    # "¡No! ¿En serio? Esto es el colmo." debe salir agrupado
    assert len(sentences) == 1
    assert sentences[0].text == "¡No! ¿En serio? Esto es el colmo."


def test_dynamic_emotion_switch_per_sentence():
    """Verifica que cada oración pueda actualizar dinámicamente la emoción activa."""
    buf = SentenceBuffer(min_chars=10)
    tokens = [
        "[sorprendido] ", "¿En serio me preguntas eso? ",
        "[cínico] ", "No me hagas reír, novato."
    ]
    sentences = []
    for t in tokens:
        sentences.extend(buf.feed(t))
    sentences.extend(buf.flush())

    assert len(sentences) == 2
    assert sentences[0].emotion == Emotion.SORPRENDIDO
    assert "En serio me preguntas eso?" in sentences[0].text
    assert sentences[1].emotion == Emotion.ENOJADO  # cínico mapea a ENOJADO
    assert "No me hagas reír, novato." in sentences[1].text
