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


@dataclass
class SingTelemetry:
    """Snapshot inmutable de telemetría a 50 Hz para la TUI de Canto."""
    source: str = ""
    device_label: str = ""
    track_info: str = ""
    lyric_line: str = ""
    hw_status: str = ""
    mid_rms: float = 0.0
    side_rms: float = 0.0
    vocal_rms: float = 0.0
    prob: float = 0.0
    vad_thresh: float = 0.15
    voice_thresh: float = 0.0180
    side_cancel: float = 0.80
    active: bool = False
    floor: float = 0.0
    peak: float = 0.0
    level: float = 0.0
    curve: float = 1.15
    vibrato: float = 0.15
    mouth: int = 0
    max_mouth: int = 12
    brow_left: int = 100
    brow_right: int = 100
    bench_summary: str = ""


@dataclass
class VoiceChatTelemetry:
    """Snapshot de telemetría del diálogo y servos para la TUI de Voice Chat."""
    state_label: str = "ESCUCHANDO"       # ESCUCHANDO, PROCESANDO_STT, PENSANDO_LLM, HABLANDO, MUTED
    transport_status: str = "OFFLINE"
    tts_engine: str = "kokoro"
    tts_profile: str = "Femenino"
    llm_model: str = "llama-3.2-3b"
    mic_rms: float = 0.0
    mic_energy_threshold: float = 0.015
    is_muted: bool = False
    mouth: int = 0
    max_mouth: int = 12
    brow_left: int = 100
    brow_right: int = 100
    current_emotion: str = "neutral"
    last_user_prompt: str = ""
    last_robot_reply: str = ""
    latency_summary: str = ""

