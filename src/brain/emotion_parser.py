"""Parser de emociones y sanitizador de texto para TTS."""
import re
from typing import Tuple
from src.common.types import Emotion

EMOTION_REGEX = re.compile(
    r"^\s*\[(feliz|triste|enojado|sorprendido|neutral)\]\s*",
    re.IGNORECASE,
)

# Caracteres de formato markdown
CLEANUP_REGEX = re.compile(r"[\*\_~`#]")


def extract_emotion(text: str) -> Tuple[Emotion, str]:
    """
    Extrae la etiqueta de emoción al inicio del texto.
    Retorna una tupla con (Emotion, texto_sin_etiqueta).
    Si no encuentra ninguna etiqueta válida, asigna Emotion.NEUTRAL y devuelve el texto intacto.
    """
    if not text:
        return Emotion.NEUTRAL, ""

    match = EMOTION_REGEX.match(text)
    if match:
        tag = match.group(1).lower()
        clean_text = text[match.end():]
        return Emotion.from_str(tag), clean_text

    # Si hay corchetes en los primeros 30 caracteres
    loose_match = re.search(r"\[(feliz|triste|enojado|sorprendido|neutral)\]", text[:30], re.IGNORECASE)
    if loose_match:
        tag = loose_match.group(1).lower()
        clean_text = text[:loose_match.start()] + text[loose_match.end():]
        return Emotion.from_str(tag), clean_text.strip()

    return Emotion.NEUTRAL, text


def clean_text_for_tts(text: str) -> str:
    """Elimina formato markdown, acotaciones entre asteriscos y espacios residuales."""
    if not text:
        return ""

    # Eliminar cualquier corchete de emoción residual
    cleaned = re.sub(r"\[(feliz|triste|enojado|sorprendido|neutral)\]", "", text, flags=re.IGNORECASE)

    # Eliminar acotaciones escénicas de asterisco simple (ej: *sonríe*, *suspira*)
    # pero preservar palabras en negrita (ej: **palabra**)
    cleaned = re.sub(r"(?<!\*)\*[^*]+\*(?!\*)", "", cleaned)

    # Eliminar marcadores markdown restantes (*, _, ~, `, #)
    cleaned = CLEANUP_REGEX.sub("", cleaned)

    # Normalizar espacios
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned
