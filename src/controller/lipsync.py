import math
from typing import Dict, Tuple
import numpy as np

from src.common.config import ServosConfig
from src.common.types import Emotion, ServoCommand

# Mapeo base de ángulos de cejas (CI, CD) en grados (75° a 125°, neutral 100°)
EMOTION_EYEBROWS: Dict[Emotion, Tuple[int, int]] = {
    Emotion.NEUTRAL: (100, 100),
    Emotion.FELIZ: (112, 112),        # Arqueadas suaves hacia arriba
    Emotion.TRISTE: (85, 85),         # Caídas hacia afuera
    Emotion.ENOJADO: (77, 77),        # Fruncidas agresivas hacia el centro
    Emotion.SORPRENDIDO: (123, 123),  # Apertura máxima hacia arriba
}


class RMSLipSync:
    """Calculador de apertura de mandíbula y dinámicas faciales de cejas a partir de audio."""

    def __init__(
        self,
        servos_config: ServosConfig,
        smoothing_alpha: float = 0.55,
        min_rms: float = 0.010,
        max_rms: float = 0.065,
    ):
        self.config = servos_config
        self.alpha = smoothing_alpha
        self.min_rms = min_rms
        self.max_rms = max_rms
        self.prev_rms = 0.0
        self.step_count = 0

    def compute_rms(self, pcm_data: bytes) -> float:
        """Calcula el RMS normalizado (0.0 a 1.0) para una ventana de audio PCM int16 mono."""
        if not pcm_data or len(pcm_data) < 2:
            return 0.0
        samples = np.frombuffer(pcm_data, dtype=np.int16).astype(np.float32) / 32768.0
        return float(np.sqrt(np.mean(samples**2)))

    def rms_to_mouth_angle(self, raw_rms: float) -> int:
        """Suaviza el RMS exponencialmente y lo mapea a los límites de la mandíbula (0-12°)."""
        smoothed = self.alpha * raw_rms + (1.0 - self.alpha) * self.prev_rms
        self.prev_rms = smoothed

        if smoothed <= self.min_rms:
            return self.config.mouth.neutral

        # Mapeo lineal normalizado al rango configurado
        ratio = min(1.0, max(0.0, (smoothed - self.min_rms) / (self.max_rms - self.min_rms)))
        angle = self.config.mouth.min + ratio * (self.config.mouth.max - self.config.mouth.min)
        return int(np.clip(angle, self.config.mouth.min, self.config.mouth.max))

    def map_command(self, pcm_window: bytes, emotion: Emotion) -> ServoCommand:
        """Genera un ServoCommand completo con apertura de boca y cejas dinámicas y expresivas."""
        raw_rms = self.compute_rms(pcm_window)
        mouth_angle = self.rms_to_mouth_angle(raw_rms)
        self.step_count += 1

        base_ci, base_cd = EMOTION_EYEBROWS.get(emotion, (100, 100))

        # 1. Gesticulación orgánica viva (desfasada para evitar efecto de bloque tieso)
        t = self.step_count * 0.040
        wave_left = int(5.0 * math.sin(t * 3.5))
        wave_right = int(4.0 * math.sin(t * 3.0 + 0.5))

        # 2. Énfasis dinámico por energía vocal (golpes de voz y apertura mandibular)
        mouth_ratio = mouth_angle / max(1, self.config.mouth.max)
        voice_emphasis = int(9.0 * mouth_ratio)

        if emotion == Emotion.ENOJADO:
            # En enojo: con cada acento vocal frunce con más fuerza hacia abajo
            ci = base_ci - voice_emphasis + wave_left
            cd = base_cd - voice_emphasis + wave_right
        elif emotion in (Emotion.SORPRENDIDO, Emotion.FELIZ):
            # En sorpresa/alegría: se disparan hacia arriba al hablar
            ci = base_ci + voice_emphasis + wave_left
            cd = base_cd + voice_emphasis + wave_right
        elif emotion == Emotion.TRISTE:
            ci = base_ci - voice_emphasis - wave_left
            cd = base_cd - voice_emphasis - wave_right
        else:
            # En neutral: gesto inquisitivo (la izquierda enfatiza la entonación)
            ci = base_ci + voice_emphasis + wave_left
            cd = base_cd + int(voice_emphasis * 0.4) + wave_right

        ci = int(np.clip(ci, self.config.eyebrow_left.min, self.config.eyebrow_left.max))
        cd = int(np.clip(cd, self.config.eyebrow_right.min, self.config.eyebrow_right.max))

        return ServoCommand(mouth=mouth_angle, eyebrow_left=ci, eyebrow_right=cd)

    def reset(self) -> None:
        """Reinicia el filtro exponencial y el contador de pasos."""
        self.prev_rms = 0.0
        self.step_count = 0
