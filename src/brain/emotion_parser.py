"""Parser de emociones y sanitizador de texto para TTS."""
import re
from typing import Tuple
from src.common.types import Emotion

EMOTION_SYNONYMS = {
    "cinico": Emotion.ENOJADO,
    "cínico": Emotion.ENOJADO,
    "sarcastico": Emotion.ENOJADO,
    "sarcástico": Emotion.ENOJADO,
    "burlon": Emotion.ENOJADO,
    "burlón": Emotion.ENOJADO,
    "ironico": Emotion.ENOJADO,
    "irónico": Emotion.ENOJADO,
    "alegre": Emotion.FELIZ,
    "orgulloso": Emotion.FELIZ,
    "contento": Emotion.FELIZ,
    "asustado": Emotion.SORPRENDIDO,
    "impactado": Emotion.SORPRENDIDO,
    "decepcionado": Emotion.TRISTE,
    "desesperado": Emotion.TRISTE,
}

ALL_TAGS_STR = "|".join(
    sorted(
        list({e.value for e in Emotion} | set(EMOTION_SYNONYMS.keys())),
        key=len,
        reverse=True,
    )
)

EMOTION_REGEX = re.compile(rf"^\s*\[({ALL_TAGS_STR})\]\s*", re.IGNORECASE)
CLEANUP_REGEX = re.compile(r"[\*\_~`#]")


def _resolve_emotion(tag: str) -> Emotion:
    clean = tag.strip().lower()
    if clean in EMOTION_SYNONYMS:
        return EMOTION_SYNONYMS[clean]
    return Emotion.from_str(clean)


def extract_emotion(text: str) -> Tuple[Emotion, str]:
    """
    Extrae la etiqueta de emoción al inicio del texto (incluyendo sinónimos dramáticos).
    Retorna una tupla con (Emotion, texto_sin_etiqueta).
    """
    if not text:
        return Emotion.NEUTRAL, ""

    match = EMOTION_REGEX.match(text)
    if match:
        tag = match.group(1).lower()
        clean_text = text[match.end():]
        return _resolve_emotion(tag), clean_text

    # Si hay corchetes en los primeros 40 caracteres
    loose_match = re.search(rf"\[({ALL_TAGS_STR})\]", text[:40], re.IGNORECASE)
    if loose_match:
        tag = loose_match.group(1).lower()
        clean_text = text[:loose_match.start()] + text[loose_match.end():]
        return _resolve_emotion(tag), clean_text.strip()

    return Emotion.NEUTRAL, text


def clean_text_for_tts(text: str) -> str:
    """Elimina formato markdown, acotaciones entre asteriscos y corchetes de emoción."""
    if not text:
        return ""

    # Eliminar cualquier corchete de emoción residual o sinónimo
    cleaned = re.sub(rf"\[({ALL_TAGS_STR})\]", "", text, flags=re.IGNORECASE)

    # Eliminar acotaciones escénicas de asterisco simple (ej: *sonríe*, *suspira*)
    cleaned = re.sub(r"(?<!\*)\*[^*]+\*(?!\*)", "", cleaned)

    # Eliminar marcadores markdown restantes (*, _, ~, `, #)
    cleaned = CLEANUP_REGEX.sub("", cleaned)

    # Normalizar espacios
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned
