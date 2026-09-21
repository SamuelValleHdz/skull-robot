"""Tipos de datos y modelos compartidos del sistema."""
from dataclasses import dataclass, field
from enum import Enum
import time
from typing import Optional


class Emotion(str, Enum):
    FELIZ = "feliz"
    TRISTE = "triste"
    ENOJADO = "enojado"
    SORPRENDIDO = "sorprendido"
    NEUTRAL = "neutral"

    @classmethod
    def from_str(cls, value: str) -> "Emotion":
        """Convierte una cadena limpia al enum Emotion, con fallback seguro a NEUTRAL."""
        cleaned = value.strip().lower().replace("[", "").replace("]", "")
        for member in cls:
            if member.value == cleaned:
                return member
        return cls.NEUTRAL


@dataclass
class SpeechSentence:
    """Representa una oración completa lista para ser enviada al TTS."""
    text: str
    emotion: Emotion = Emotion.NEUTRAL
    sentence_index: int = 0
    is_final: bool = False
    timestamp: float = field(default_factory=time.time)


@dataclass
class AudioChunk:
    """Bloque de audio procesado y listo para reproducción y análisis RMS."""
    pcm_data: bytes               # PCM linear 16-bit little-endian mono
    sample_rate: int = 24000
    emotion: Emotion = Emotion.NEUTRAL
    sentence_index: int = 0
    is_final: bool = False
    duration_ms: float = 0.0
    timestamp: float = field(default_factory=time.time)


@dataclass
class ServoCommand:
    """Comando de posición para los 3 servos del ESP32."""
    mouth: int                    # 0 a 60 grados
    eyebrow_left: int             # 0 a 180 grados
    eyebrow_right: int            # 0 a 180 grados
    timestamp: float = field(default_factory=time.time)

    def to_serial_line(self) -> str:
        """Genera el protocolo 'M:<0-60>,CI:<0-180>,CD:<0-180>\\n'."""
        return f"M:{self.mouth},CI:{self.eyebrow_left},CD:{self.eyebrow_right}\n"


class AudioMonitorState(str, Enum):
    SILENCIO = "silencio"
    VOZ = "voz"
    MUSICA = "musica"


@dataclass
class RobotState:
    """Estado compartido en memoria para telemetría y flags globales."""
    is_speaking: bool = False
    current_emotion: Emotion = Emotion.NEUTRAL
    audio_state: AudioMonitorState = AudioMonitorState.SILENCIO
