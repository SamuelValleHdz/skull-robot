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


def test_bass_beat_detector():
    from run_sing_monitor import BassBeatDetector
    detector = BassBeatDetector()

    # Silencio produce cero impacto
    silence = np.zeros(HOP, dtype=np.float32)
    assert detector.process(silence) == 0.0

    # Golpe de bombo a 80 Hz produce impacto
    t = np.arange(HOP) / SAMPLE_RATE
    kick = (0.8 * np.sin(2 * np.pi * 80 * t)).astype(np.float32)
    impact = detector.process(kick)
    assert impact > 0.0


def test_musical_eyebrows_expressive_dynamics():
    from run_sing_monitor import MusicalEyebrows
    eyebrows = MusicalEyebrows(base=98, peak=124)

    # 1. Modo Cantante: en notas fuertes (>0.8) cejas suben y muestran asimetría
    left, right = 0, 0
    for _ in range(10):
        left, right = eyebrows.update(voice_level=0.9, voice_active=True, beat_impact=0.0, music_playing=True)
    assert left > 115
    assert right > 110
    assert left > right  # Asimetría expresiva

    # 2. Modo Instrumental / Groove: al callar la voz, reacciona al bombo
    left_solo, right_solo = eyebrows.update(voice_level=0.0, voice_active=False, beat_impact=0.8, music_playing=True)
    assert left_solo >= 98
    assert right_solo >= 98

    # 3. Silencio completo: retorna al reposo (98)
    for _ in range(25):
        left_rest, right_rest = eyebrows.update(voice_level=0.0, voice_active=False, beat_impact=0.0, music_playing=False)
    assert left_rest == 98
    assert right_rest == 98


def test_musical_eyebrows_waveform_emotions():
    from run_sing_monitor import MusicalEyebrows, HOP, SAMPLE_RATE

    eyebrows = MusicalEyebrows(base=100, peak=134, base_right=85, frown_left=82, frown_right=72)
    t = np.arange(HOP) / SAMPLE_RATE

    # 1. Mezcla base balanceada (graves + medios/agudos) -> emoción 'happy' (no atrapado en angry)
    balanced = (0.15 * np.sin(2 * np.pi * 120 * t) + 0.15 * np.sin(2 * np.pi * 2000 * t)).astype(np.float32)
    for _ in range(15):
        left_hap, right_hap = eyebrows.update(
            voice_level=0.4, voice_active=True, beat_impact=0.1, music_playing=True, frame=balanced, mid_rms=0.15
        )
    assert eyebrows.mood == "happy"
    assert left_hap >= 100
    assert right_hap >= 85

    # 2. Drop pesado repentino (90 Hz fuerte sobre el promedio) -> 'angry' y cejas fruncidas
    eyebrows._mood_hold = 0
    heavy_bass = (0.30 * np.sin(2 * np.pi * 90 * t)).astype(np.float32)
    left_ang, right_ang = 0, 0
    for _ in range(25):
        eyebrows._mood_hold = 0
        left_ang, right_ang = eyebrows.update(
            voice_level=0.5, voice_active=True, beat_impact=0.8, music_playing=True, frame=heavy_bass, mid_rms=0.30
        )
    assert eyebrows.mood == "angry"
    assert left_ang < 100
    assert right_ang < 85

    # 3. Clímax vocal brillante (2500 Hz + voz alta) -> 'surprised' y arqueo alto
    bright_vocal = (0.25 * np.sin(2 * np.pi * 2500 * t)).astype(np.float32)
    left_sur, right_sur = 0, 0
    for _ in range(25):
        eyebrows._mood_hold = 0
        left_sur, right_sur = eyebrows.update(
            voice_level=0.95, voice_active=True, beat_impact=0.0, music_playing=True, frame=bright_vocal, mid_rms=0.25
        )
    assert eyebrows.mood == "surprised"
    assert left_sur > 125
    assert right_sur > 110


def test_sing_benchmark_metrics(tmp_path):
    from run_sing_monitor import SingBenchmark
    test_csv = str(tmp_path / "test_bench.csv")
    bench = SingBenchmark(log_path=test_csv, enabled=True)

    # 1. Ignorar si no hay letra
    bench.record("track", lrc_has_lyrics=False, lrc_vocal=None, dsp_vocal=True, mid_rms=0.02, side_rms=0.01, vocal_rms=0.01, vad_prob=0.8, mouth_angle=8)
    assert bench.total_frames == 0

    # 2. Registrar True Positive
    bench.record("track", lrc_has_lyrics=True, lrc_vocal=True, dsp_vocal=True, mid_rms=0.02, side_rms=0.01, vocal_rms=0.01, vad_prob=0.8, mouth_angle=8)
    assert bench.tp == 1

    # 3. Registrar True Negative
    bench.record("track", lrc_has_lyrics=True, lrc_vocal=False, dsp_vocal=False, mid_rms=0.01, side_rms=0.01, vocal_rms=0.0, vad_prob=0.1, mouth_angle=0)
    assert bench.tn == 1

    # 4. Registrar False Positive (error)
    bench.record("track", lrc_has_lyrics=True, lrc_vocal=False, dsp_vocal=True, mid_rms=0.03, side_rms=0.02, vocal_rms=0.01, vad_prob=0.6, mouth_angle=5)
    assert bench.fp == 1

    # 5. Registrar False Negative (error)
    bench.record("track", lrc_has_lyrics=True, lrc_vocal=True, dsp_vocal=False, mid_rms=0.02, side_rms=0.01, vocal_rms=0.01, vad_prob=0.2, mouth_angle=0)
    assert bench.fn == 1

    assert bench.total_frames == 4
    assert bench.accuracy == 50.0   # (1 TP + 1 TN) / 4 = 50%
    assert bench.precision == 50.0  # 1 TP / (1 TP + 1 FP) = 50%
    assert bench.recall == 50.0     # 1 TP / (1 TP + 1 FN) = 50%
    bench.close()
