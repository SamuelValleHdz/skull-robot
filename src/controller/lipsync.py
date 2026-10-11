import math
from typing import Dict, Tuple
import numpy as np

from src.common.config import ServosConfig
from src.common.types import Emotion, ServoCommand

# Mapeo base de ángulos de cejas (CI, CD) en grados (CI: 80°-140°, CD: 70°-140°)
EMOTION_EYEBROWS: Dict[Emotion, Tuple[int, int]] = {
    Emotion.NEUTRAL: (100, 85),
    Emotion.FELIZ: (115, 105),        # Arqueadas suaves hacia arriba
    Emotion.TRISTE: (90, 77),         # Caídas hacia afuera
    Emotion.ENOJADO: (82, 72),        # Fruncidas agresivas hacia el centro
    Emotion.SORPRENDIDO: (135, 133),  # Apertura máxima hacia arriba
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
        self.last_mouth = servos_config.mouth.neutral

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
            self.last_mouth = self.config.mouth.neutral
            return self.config.mouth.neutral

        # Mapeo lineal normalizado al rango configurado
        ratio = min(1.0, max(0.0, (smoothed - self.min_rms) / (self.max_rms - self.min_rms)))
        angle = self.config.mouth.min + ratio * (self.config.mouth.max - self.config.mouth.min)
        target = int(np.clip(angle, self.config.mouth.min, self.config.mouth.max))

        span = self.config.mouth.max - self.config.mouth.min
        min_open = self.config.mouth.min + (3 if span > 20 else 1)
        deadband = 2 if span > 20 else 1

        # 1. Compuerta anti-castañeo: despegue firme sobre el reposo
        if target < min_open:
            target = self.config.mouth.neutral

        # 2. Zona muerta: ignora micro-temblores menores a 2°
        if abs(target - self.last_mouth) < deadband:
            target = self.last_mouth
        else:
            self.last_mouth = target

        return target

    def map_command(self, pcm_window: bytes, emotion: Emotion) -> ServoCommand:
        """Genera un ServoCommand completo con apertura de boca y cejas dinámicas y simétricas."""
        raw_rms = self.compute_rms(pcm_window)
        mouth_angle = self.rms_to_mouth_angle(raw_rms)
        self.step_count += 1

        base_ci, base_cd = EMOTION_EYEBROWS.get(emotion, (100, 85))

        # 1. Gesticulación orgánica viva (simétrica y en fase para ambas cejas)
        t = self.step_count * 0.040
        wave = int(4.0 * math.sin(t * 3.5))

        # 2. Énfasis dinámico por energía vocal (golpes de voz y apertura mandibular)
        mouth_ratio = mouth_angle / max(1, self.config.mouth.max)
        voice_emphasis = int(8.0 * mouth_ratio)

        if emotion == Emotion.ENOJADO:
            # En enojo: ambas fruncen con más fuerza hacia abajo
            ci = base_ci - voice_emphasis + wave
            cd = base_cd - voice_emphasis + wave
        elif emotion in (Emotion.SORPRENDIDO, Emotion.FELIZ):
            # En sorpresa/alegría: ambas suben al hablar
            ci = base_ci + voice_emphasis + wave
            cd = base_cd + voice_emphasis + wave
        elif emotion == Emotion.TRISTE:
            ci = base_ci - voice_emphasis - wave
            cd = base_cd - voice_emphasis - wave
        else:
            # En neutral: ambas acompañan la prosodia de forma simétrica
            ci = base_ci + voice_emphasis + wave
            cd = base_cd + voice_emphasis + wave

        ci = int(np.clip(ci, self.config.eyebrow_left.min, self.config.eyebrow_left.max))
        cd = int(np.clip(cd, self.config.eyebrow_right.min, self.config.eyebrow_right.max))

        return ServoCommand(mouth=mouth_angle, eyebrow_left=ci, eyebrow_right=cd)

    def reset(self) -> None:
        """Reinicia el filtro exponencial, el contador de pasos y la posición previa."""
        self.prev_rms = 0.0
        self.step_count = 0
        self.last_mouth = self.config.mouth.neutral
