"""Buffer inteligente de oraciones para streaming de LLM."""
import re
from typing import List
from src.common.types import Emotion, SpeechSentence
from src.brain.emotion_parser import extract_emotion, clean_text_for_tts

ABBREVIATIONS = {
    "dr.", "dra.", "sr.", "sra.", "ej.", "etc.", "ing.", "lic.", "prof.", "vs.", "ud.", "uds."
}

# Busca puntuación final seguida de espacio, salto de línea o fin de texto
DELIMITER_PATTERN = re.compile(r"([.?!;]+)(?:\s+|\n+|$)", re.UNICODE)


class SentenceBuffer:
    """
    Acumula tokens de streaming, extrae la emoción inicial y
    emite oraciones completas en cuanto se detecta un delimitador.
    """

    def __init__(self, min_chars: int = 16):
        self.min_chars = min_chars
        self.raw_buffer = ""
        self.detected_emotion: Emotion = Emotion.NEUTRAL
        self.emotion_extracted: bool = False
        self.sentence_index: int = 0

    def reset(self) -> None:
        self.raw_buffer = ""
        self.detected_emotion = Emotion.NEUTRAL
        self.emotion_extracted = False
        self.sentence_index = 0

    def _check_emotion(self) -> None:
        if self.emotion_extracted:
            return

        # Si ya se cerró el corchete de emoción
        if "]" in self.raw_buffer:
            self.detected_emotion, self.raw_buffer = extract_emotion(self.raw_buffer)
            self.emotion_extracted = True
            return

        # Si ya encontramos un signo de puntuación o más de 15 caracteres sin corchetes
        has_punctuation = any(p in self.raw_buffer for p in [".", "?", "!", "\n"])
        if has_punctuation or len(self.raw_buffer) > 15:
            self.detected_emotion, self.raw_buffer = extract_emotion(self.raw_buffer)
            self.emotion_extracted = True

    def feed(self, token: str) -> List[SpeechSentence]:
        """Agrega un token y retorna oraciones completas detectadas."""
        self.raw_buffer += token
        self._check_emotion()

        if not self.emotion_extracted:
            return []

        ready_sentences: List[SpeechSentence] = []
        search_start = 0

        while True:
            # Buscar delimitadores en self.raw_buffer a partir de search_start
            match = DELIMITER_PATTERN.search(self.raw_buffer, search_start)
            if not match:
                break

            end_pos = match.end()
            candidate = self.raw_buffer[:end_pos]

            # Verificar si la última palabra es una abreviatura (ej: "Dr.")
            words = candidate.strip().split()
            last_word = words[-1].lower() if words else ""

            if last_word in ABBREVIATIONS:
                # Es abreviatura, buscamos el siguiente delimitador más adelante
                search_start = end_pos
                continue

            clean = clean_text_for_tts(candidate)
            if len(clean) < self.min_chars:
                # El texto es muy corto aún (ej: "¡No!"), seguimos acumulando
                search_start = end_pos
                continue

            # Extraer emoción dinámica de esta frase si viene una etiqueta nueva
            chunk_emotion, clean_text = extract_emotion(candidate)
            if chunk_emotion != Emotion.NEUTRAL:
                self.detected_emotion = chunk_emotion
            clean = clean_text_for_tts(clean_text)

            ready_sentences.append(
                SpeechSentence(
                    text=clean,
                    emotion=self.detected_emotion,
                    sentence_index=self.sentence_index,
                    is_final=False,
                )
            )
            self.sentence_index += 1
            self.raw_buffer = self.raw_buffer[end_pos:]
            search_start = 0

        return ready_sentences

    def flush(self) -> List[SpeechSentence]:
        """Vacía el buffer al finalizar la respuesta del LLM."""
        self._check_emotion()
        ready_sentences: List[SpeechSentence] = []

        if not self.raw_buffer.strip():
            return ready_sentences

        chunk_emotion, clean_rem = extract_emotion(self.raw_buffer)
        if chunk_emotion != Emotion.NEUTRAL:
            self.detected_emotion = chunk_emotion

        clean = clean_text_for_tts(clean_rem)
        if clean and len(clean) >= 2:
            if not clean.endswith((".", "!", "?", ";", ":")):
                clean += "."
            ready_sentences.append(
                SpeechSentence(
                    text=clean,
                    emotion=self.detected_emotion,
                    sentence_index=self.sentence_index,
                    is_final=True,
                )
            )
            self.sentence_index += 1

        self.raw_buffer = ""
        return ready_sentences
