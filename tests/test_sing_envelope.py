"""Pruebas de la envolvente vocal relativa del modo canto."""
import numpy as np

from run_sing_monitor import HOP, SAMPLE_RATE, VocalBandFilter, VocalEnvelope


def _syllables(amplitude: float, seconds: float = 4.0) -> np.ndarray:
    """Tono de 1 kHz encendido/apagado a 4 Hz (simula sílabas)."""
    t = np.arange(int(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    gate = (np.sin(2 * np.pi * 4 * t) > 0).astype(np.float32)
    return (amplitude * gate * np.sin(2 * np.pi * 1000 * t)).astype(np.float32)


def _run(signal: np.ndarray, active: bool = True) -> np.ndarray:
    band = VocalBandFilter(300, 3000)
    env = VocalEnvelope(max_mouth=12, agc_window_s=2.0, curve=0.7)
    mouths = []
    for i in range(0, len(signal) - HOP + 1, HOP):
        vocal = band.process(signal[i:i + HOP])
        rms = float(np.sqrt(np.mean(vocal ** 2)))
        mouths.append(env.process(rms, active)[0])
    return np.array(mouths[50:])  # descartar el primer segundo (calentamiento)


def test_mouth_opens_and_closes_per_syllable():
    mouths = _run(_syllables(0.3))
    assert mouths.min() <= 1
    assert mouths.max() >= 9


def test_motion_range_is_volume_independent():
    quiet = _run(_syllables(0.03))
    loud = _run(_syllables(0.9))
    assert abs((quiet.max() - quiet.min()) - (loud.max() - loud.min())) <= 3


def test_mouth_closed_without_voice():
    t = np.arange(SAMPLE_RATE * 3) / SAMPLE_RATE
    chord = (0.4 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    assert _run(chord, active=False).max() == 0
