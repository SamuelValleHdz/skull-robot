"""
Motor desacoplado de modo canto (DSP, PipeWire, Silero VAD y articulación de servos).
No contiene dependencias de terminal ni código visual.
"""
import asyncio
import csv
from datetime import datetime
import math
import os
import shutil
from typing import AsyncIterator, Callable, Optional, Tuple, Dict, Any

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi
import yaml

from src.common.config import AppConfig, load_config
from src.common.types import ServoCommand, SingTelemetry
from src.controller.lyrics_sync import LyricsState, LyricsSync
from src.controller.skull_controller import SkullRobotController
from src.controller.transport import MockTransport

SAMPLE_RATE = 16000              # 16 kHz
HOP = 320                        # 20 ms por cuadro (50 Hz)
VAD_WINDOW = 512
FRAME_S = HOP / SAMPLE_RATE


class VocalBandFilter:
    """Pasa-banda Butterworth con estado persistente."""

    def __init__(self, low_hz: float, high_hz: float, fs: int = SAMPLE_RATE):
        self.sos = butter(4, [low_hz, high_hz], btype="bandpass", fs=fs, output="sos")
        self.zi = sosfilt_zi(self.sos) * 0.0

    def process(self, frame: np.ndarray) -> np.ndarray:
        out, self.zi = sosfilt(self.sos, frame, zi=self.zi)
        return out


class VocalEnvelope:
    """Envolvente relativa con detección de sílabas y micro-modulación (vibrato) en notas largas."""

    MIN_RANGE = 0.002
    CLOSE_LEVEL = 0.08

    def __init__(self, max_mouth: int, agc_window_s: float, curve: float, vibrato_depth: float = 0.15, min_mouth: int = 0):
        self.min_mouth = min_mouth
        self.max_mouth = max_mouth
        self.curve = curve
        self.vibrato_depth = vibrato_depth
        self.last_mouth = min_mouth
        self.att = 1.0 - math.exp(-FRAME_S / 0.015)   # Ataque ~15 ms
        self.rel = 1.0 - math.exp(-FRAME_S / 0.060)   # Caída ~60 ms
        self.peak_decay = math.exp(-FRAME_S / agc_window_s)
        self.sustain_frames = 0
        self.time_s = 0.0
        self.reset()

    def reset(self) -> None:
        self.env = 0.0
        self.floor: Optional[float] = None
        self.peak = 0.0
        self.sustain_frames = 0
        self.time_s = 0.0
        self.last_mouth = self.min_mouth

    def process(self, rms: float, voice_active: bool) -> Tuple[int, float]:
        self.time_s += FRAME_S
        coef = self.att if rms > self.env else self.rel
        self.env += (rms - self.env) * coef

        if self.floor is None:
            self.floor = self.env
            self.peak = self.env

        # Piso dinámico: baja rápido en pausas, sube lento
        self.floor += (self.env - self.floor) * (0.25 if self.env < self.floor else 0.006)
        # Pico dinámico
        self.peak = max(self.env, self.floor + (self.peak - self.floor) * self.peak_decay)

        span = self.peak - self.floor
        level = 0.0 if span < self.MIN_RANGE else min(1.0, max(0.0, (self.env - self.floor) / span))

        if not voice_active or level < self.CLOSE_LEVEL:
            self.sustain_frames = 0
            self.last_mouth = self.min_mouth
            return self.min_mouth, level if voice_active else 0.0

        # Seguimiento de notas sostenidas
        if level > 0.20:
            self.sustain_frames += 1
        else:
            self.sustain_frames = max(0, self.sustain_frames - 2)

        # Micro-modulación orgánica (4.2 Hz) si la nota se alarga más de ~180 ms
        mod = 1.0
        if self.sustain_frames > 9 and self.vibrato_depth > 0:
            vib = math.sin(self.time_s * 2.0 * math.pi * 4.2)
            mod = 1.0 + (vib * self.vibrato_depth)

        modulated_level = min(1.0, max(0.0, level * mod))
        angle = self.min_mouth + (modulated_level ** self.curve) * (self.max_mouth - self.min_mouth)
        target = int(round(angle))

        # Compuerta anti-castañeo: despegue firme sobre el reposo
        if target < self.min_mouth + 3:
            target = self.min_mouth

        # Zona muerta: ignora micro-temblores menores a 2°
        if abs(target - self.last_mouth) < 2:
            target = self.last_mouth
        else:
            self.last_mouth = target

        return target, level


class BassBeatDetector:
    """Detecta los golpes de batería y bajo (< 160 Hz) para marcar el ritmo en tiempo real."""

    def __init__(self, fs: int = SAMPLE_RATE):
        self.sos = butter(2, 160, btype="lowpass", fs=fs, output="sos")
        self.zi = sosfilt_zi(self.sos) * 0.0
        self.bass_env = 0.0

    def process(self, frame: np.ndarray) -> float:
        out, self.zi = sosfilt(self.sos, frame, zi=self.zi)
        rms = float(np.sqrt(np.mean(out ** 2)))
        beat_impact = max(0.0, rms - self.bass_env * 1.35)
        self.bass_env += (rms - self.bass_env) * 0.15
        return min(1.0, beat_impact * 8.0)


class MusicalEyebrows:
    """Cejas con inteligencia musical: siguen el ritmo, amplitud y emoción espectral de la onda."""

    MOOD_HOLD_FRAMES = 20  # ~0.4s a 50 Hz para evitar cambios bruscos por frame

    def __init__(
        self,
        base: int = 100,
        peak: int = 134,
        base_right: Optional[int] = None,
        frown_left: int = 82,
        frown_right: int = 72,
        sample_rate: int = SAMPLE_RATE,
    ):
        self.base = base
        self.base_right = base if base_right is None else base_right
        self.peak = peak
        self.frown_left = frown_left
        self.frown_right = frown_right
        self.sample_rate = sample_rate
        self.reset()

    def reset(self) -> None:
        self.vocal_energy = 0.0
        self.beat_rebound = 0.0
        self.mood_energy = 0.0
        self.energy_base = 0.0
        self.mood_brightness = 0.5
        self.brightness_base = 0.5
        self._mood_init = False
        self.mood = "neutral"
        self._mood_hold = 0
        self.last_left = float(self.base)
        self.last_right = float(self.base_right)
        self.tick = 0

    def _update_mood(
        self,
        frame: Optional[np.ndarray],
        mid_rms: float,
        beat_impact: float,
        voice_level: float,
    ) -> None:
        """Estima emoción musical relativa al promedio de la propia canción."""
        if frame is None or len(frame) == 0:
            return

        spectrum = np.abs(np.fft.rfft(frame))
        freqs = np.fft.rfftfreq(len(frame), d=1.0 / self.sample_rate)
        low_mask = (freqs >= 40) & (freqs <= 350)
        high_mask = (freqs >= 1400) & (freqs <= 5000)

        low_e = float(np.mean(spectrum[low_mask] ** 2)) + 1e-12
        high_e = float(np.mean(spectrum[high_mask] ** 2)) + 1e-12
        brightness = high_e / (high_e + low_e)
        energy_in = min(1.0, mid_rms * 2.5 + beat_impact * 0.25)

        if not self._mood_init:
            self.mood_brightness = brightness
            self.brightness_base = brightness
            self.mood_energy = energy_in
            self.energy_base = energy_in
            self._mood_init = True

        self.mood_brightness += (brightness - self.mood_brightness) * 0.20
        self.brightness_base += (brightness - self.brightness_base) * 0.015
        self.mood_energy += (energy_in - self.mood_energy) * 0.20
        self.energy_base += (energy_in - self.energy_base) * 0.015

        if self._mood_hold > 0:
            self._mood_hold -= 1
            return

        rel_bright = self.mood_brightness - self.brightness_base
        rel_energy = self.mood_energy - self.energy_base

        if (rel_bright < -0.05 and (rel_energy > 0.05 or beat_impact > 0.40)) or (
            beat_impact > 0.75 and rel_bright < 0.0
        ):
            new_mood = "angry"
        elif voice_level > 0.75 or (rel_bright > 0.06 and self.mood_energy > 0.25):
            new_mood = "surprised"
        elif self.mood_energy > 0.12:
            new_mood = "happy"
        else:
            new_mood = "neutral"

        if new_mood != self.mood:
            self.mood = new_mood
            self._mood_hold = self.MOOD_HOLD_FRAMES

    def update(
        self,
        voice_level: float,
        voice_active: bool,
        beat_impact: float = 0.0,
        music_playing: bool = True,
        frame: Optional[np.ndarray] = None,
        mid_rms: float = 0.0,
    ) -> Tuple[int, int]:
        self.tick += 1
        span = max(1, self.peak - self.base)

        if music_playing:
            self._update_mood(frame, mid_rms, beat_impact, voice_level)

        if voice_active:
            alpha = 0.32 if voice_level > self.vocal_energy else 0.09
            self.vocal_energy += (voice_level - self.vocal_energy) * alpha
            asym = (self.vocal_energy ** 2) * 6.0

            if self.mood == "angry":
                # Fruncido intenso con modulación por golpe de voz/bombo
                lift = 0.25 * self.vocal_energy
                left_target = self.frown_left + (self.base - self.frown_left) * lift - (beat_impact * 3.0)
                right_target = self.frown_right + (self.base_right - self.frown_right) * lift - (beat_impact * 3.0)
            elif self.mood == "surprised":
                boost = 0.35 + 0.65 * self.vocal_energy
                left_target = self.base + (span * boost) + asym
                right_target = self.base_right + (span * boost) - (asym * 0.25)
            else:
                left_target = self.base + (span * self.vocal_energy) + asym
                right_target = self.base_right + (span * self.vocal_energy) - (asym * 0.3)

        elif music_playing:
            self.vocal_energy *= 0.85
            self.beat_rebound = max(beat_impact * 0.70, self.beat_rebound * 0.78)

            if self.mood == "angry":
                pulse = self.beat_rebound * 10.0
                left_target = self.frown_left + pulse + 2.0
                right_target = self.frown_right + pulse
            else:
                groove_offset = span * (0.14 + self.beat_rebound)
                left_target = self.base + groove_offset + 4.0
                right_target = self.base_right + groove_offset

        else:
            self.vocal_energy *= 0.90
            self.beat_rebound *= 0.80
            self.mood_energy *= 0.85
            self.mood = "neutral"
            self._mood_hold = 0
            left_target = float(self.base)
            right_target = float(self.base_right)

        self.last_left += (left_target - self.last_left) * 0.50
        self.last_right += (right_target - self.last_right) * 0.50
        return int(round(self.last_left)), int(round(self.last_right))


EyebrowExpression = MusicalEyebrows


class SingBenchmark:
    """Telemetría y benchmarking: evalúa la predicción analítica DSP contra el Ground Truth (LRC)."""

    def __init__(self, log_path: str = "logs/sing_benchmark.csv", enabled: bool = True):
        self.log_path = log_path
        self.enabled = enabled
        self.tp = 0  # True Positive:  LRC=voz, DSP=voz
        self.tn = 0  # True Negative:  LRC=silencio, DSP=silencio
        self.fp = 0  # False Positive: LRC=silencio, DSP=voz (abrió por error en instrumentos)
        self.fn = 0  # False Negative: LRC=voz, DSP=silencio (se quedó mudo con voz)
        self.total_frames = 0
        self._file = None
        self._writer = None

    def toggle(self) -> bool:
        self.enabled = not self.enabled
        return self.enabled

    def _ensure_file(self) -> None:
        if self._file is None and self.enabled:
            os.makedirs(os.path.dirname(self.log_path) or ".", exist_ok=True)
            new_file = not os.path.exists(self.log_path)
            self._file = open(self.log_path, "a", newline="", encoding="utf-8")
            self._writer = csv.writer(self._file)
            if new_file:
                self._writer.writerow([
                    "timestamp", "track", "lrc_vocal", "dsp_vocal",
                    "mid_rms", "side_rms", "vocal_rms", "vad_prob",
                    "mouth_angle", "result"
                ])
                self._file.flush()

    def record(
        self,
        track_info: str,
        lrc_has_lyrics: bool,
        lrc_vocal: Optional[bool],
        dsp_vocal: bool,
        mid_rms: float,
        side_rms: float,
        vocal_rms: float,
        vad_prob: float,
        mouth_angle: int,
    ) -> None:
        if not lrc_has_lyrics or lrc_vocal is None:
            return

        self.total_frames += 1
        truth = bool(lrc_vocal)
        pred = bool(dsp_vocal)

        if truth and pred:
            self.tp += 1
            result = "TP"
        elif not truth and not pred:
            self.tn += 1
            result = "TN"
        elif not truth and pred:
            self.fp += 1
            result = "FP"
        else:
            self.fn += 1
            result = "FN"

        if self.enabled:
            self._ensure_file()
            if self._writer:
                self._writer.writerow([
                    datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3],
                    track_info,
                    1 if truth else 0,
                    1 if pred else 0,
                    f"{mid_rms:.4f}",
                    f"{side_rms:.4f}",
                    f"{vocal_rms:.4f}",
                    f"{vad_prob:.2f}",
                    mouth_angle,
                    result,
                ])
                if self.total_frames % 25 == 0:
                    self._file.flush()

    @property
    def accuracy(self) -> float:
        return ((self.tp + self.tn) / self.total_frames * 100.0) if self.total_frames > 0 else 0.0

    @property
    def precision(self) -> float:
        denom = self.tp + self.fp
        return (self.tp / denom * 100.0) if denom > 0 else 0.0

    @property
    def recall(self) -> float:
        denom = self.tp + self.fn
        return (self.tp / denom * 100.0) if denom > 0 else 0.0

    def get_dashboard_summary(self) -> str:
        if self.total_frames == 0:
            status = "Grabando" if self.enabled else "En pausa"
            return f"Esperando rola con LRC... [{status}]"
        status = "Grabando" if self.enabled else "Pausa"
        total_s = self.total_frames * FRAME_S
        return (
            f"Puntería: {self.accuracy:4.1f}% | Prec: {self.precision:4.1f}% | "
            f"Rec: {self.recall:4.1f}% | Muestras: {total_s:.1f}s ({self.total_frames}f) [{status}]"
        )

    def close(self) -> None:
        if self._file:
            try:
                self._file.flush()
                self._file.close()
            except Exception:
                pass
            self._file = None

    def print_summary(self) -> None:
        if self.total_frames == 0:
            return
        total_time_s = self.total_frames * FRAME_S
        print("\n" + "=" * 70)
        print("        REPORTE DE BENCHMARK DE DETECCIÓN (DSP vs LRC)          ")
        print("=" * 70)
        print(f" Tiempo analizado con letras : {total_time_s:.1f}s ({self.total_frames} frames a 50Hz)")
        print(f" Puntería General (Accuracy) : {self.accuracy:.1f}%")
        print(f" Precisión (Sin Falsos Pos)  : {self.precision:.1f}%")
        print(f" Cobertura (Recall / Sensib) : {self.recall:.1f}%")
        print("-" * 70)
        print(f" [TP] Aciertos Cantando      : {self.tp} frames ({self.tp * FRAME_S:.1f}s)")
        print(f" [TN] Aciertos en Silencio   : {self.tn} frames ({self.tn * FRAME_S:.1f}s)")
        print(f" [FP] Falsos Positivos       : {self.fp} frames ({self.fp * FRAME_S:.1f}s) <- Abrió con instrumentos")
        print(f" [FN] Falsos Negativos       : {self.fn} frames ({self.fn * FRAME_S:.1f}s) <- Se calló cantando")
        if self.enabled:
            print(f"\n [LOG] Datos guardados en: {self.log_path}")
        print("=" * 70 + "\n")


class SystemAudioCapture:
    """Captura estéreo PipeWire nativa con selección de dispositivo en caliente."""

    def __init__(self, fixed_source: Optional[str], latency_ms: int):
        self.fixed_source = fixed_source
        self.latency_ms = latency_ms
        self.current_source: Optional[str] = None
        self.current_label: str = "Iniciando..."
        self.sinks: list[Tuple[str, str]] = []  # [(sink_name, description), ...]
        self.selected_idx: int = 0              # 0 = Auto, 1..N = Dispositivo específico
        self.switch_event = asyncio.Event()

    async def refresh_sinks(self) -> list[Tuple[str, str]]:
        """Obtiene la lista de salidas de audio con nombres legibles."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "pactl", "list", "sinks",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await proc.communicate()
            sinks: list[Tuple[str, str]] = []
            curr_name = ""
            curr_desc = ""
            for raw_line in out.decode().splitlines():
                line = raw_line.strip()
                if line.startswith("Sink #"):
                    if curr_name and curr_desc:
                        sinks.append((curr_name, curr_desc))
                    curr_name, curr_desc = "", ""
                elif line.startswith("Name:"):
                    curr_name = line.split(":", 1)[1].strip()
                elif line.startswith("Description:"):
                    curr_desc = line.split(":", 1)[1].strip()
            if curr_name and curr_desc:
                sinks.append((curr_name, curr_desc))
            self.sinks = sinks
            return sinks
        except Exception:
            return []

    def cycle_device(self, step: int = 1) -> None:
        """Avanza al siguiente dispositivo de audio en vivo."""
        total_options = 1 + len(self.sinks)  # 0 es Auto
        self.selected_idx = (self.selected_idx + step) % max(1, total_options)
        self.switch_event.set()

    async def _resolve_target(self) -> Tuple[Optional[str], str]:
        if self.fixed_source:
            src = self.fixed_source if self.fixed_source.endswith(".monitor") else f"{self.fixed_source}.monitor"
            return src, f"Fijo: {self.fixed_source}"

        await self.refresh_sinks()

        # Selección Manual
        if 0 < self.selected_idx <= len(self.sinks):
            sink_name, sink_desc = self.sinks[self.selected_idx - 1]
            idx_tag = f"[{self.selected_idx}/{len(self.sinks)}]"
            return f"{sink_name}.monitor", f"{idx_tag} Manual: {sink_desc}"

        # Modo Auto (índice 0): 1) Buscar si hay algún sink en RUNNING
        proc_short = await asyncio.create_subprocess_exec(
            "pactl", "list", "short", "sinks",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out_short, _ = await proc_short.communicate()
        running_sink = None
        for line in out_short.decode().splitlines():
            parts = line.split()
            if len(parts) >= 5 and parts[4] == "RUNNING":
                running_sink = parts[1]
                break

        if running_sink:
            desc = next((d for n, d in self.sinks if n == running_sink), running_sink)
            return f"{running_sink}.monitor", f"[Auto] Activo: {desc}"

        # Fallback a default sink
        proc_def = await asyncio.create_subprocess_exec(
            "pactl", "get-default-sink",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out_def, _ = await proc_def.communicate()
        def_sink = out_def.decode().strip()
        if def_sink:
            desc = next((d for n, d in self.sinks if n == def_sink), def_sink)
            return f"{def_sink}.monitor", f"[Auto] Default: {desc}"

        return None, "Sin audio"

    async def frames(self) -> AsyncIterator[Optional[Tuple[np.ndarray, np.ndarray]]]:
        """Entrega cuadros float32 (mid, side). None = sin audio."""
        loop = asyncio.get_running_loop()
        nbytes = HOP * 2 * 2  # 2 canales, int16 = 1280 bytes
        backoff = 0.5

        while True:
            self.switch_event.clear()
            source, label = await self._resolve_target()
            self.current_source = source
            self.current_label = label

            if not source:
                yield None
                await asyncio.sleep(backoff)
                backoff = min(3.0, backoff * 1.5)
                continue

            proc = await asyncio.create_subprocess_exec(
                "parec", "-d", source, f"--latency-msec={self.latency_ms}",
                f"--rate={SAMPLE_RATE}", "--channels=2", "--format=s16le",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )

            last_auto_check = loop.time()
            try:
                while True:
                    if self.switch_event.is_set():
                        break

                    try:
                        data = await asyncio.wait_for(proc.stdout.readexactly(nbytes), timeout=0.1)
                    except asyncio.TimeoutError:
                        yield None
                        continue

                    backoff = 0.5
                    stereo = np.frombuffer(data, dtype=np.int16).reshape(-1, 2).astype(np.float32) / 32768.0
                    left, right = stereo[:, 0], stereo[:, 1]
                    mid = 0.5 * (left + right)
                    side = 0.5 * (left - right)
                    yield mid, side

                    # En modo Auto, verificar si la música cambió de salida cada 1.5s
                    if self.selected_idx == 0 and not self.fixed_source and (loop.time() - last_auto_check > 1.5):
                        last_auto_check = loop.time()
                        new_source, new_label = await self._resolve_target()
                        if new_source and new_source != source:
                            break
            except asyncio.IncompleteReadError:
                yield None
                await asyncio.sleep(backoff)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()


class SingEngine:
    """
    Motor desacoplado de articulación física en tiempo real para canto y música.
    Calcula DSP, VAD, dinámica y envía comandos a los servos emitiendo telemetría.
    """

    def __init__(
        self,
        config: Optional[AppConfig] = None,
        enable_bench: bool = True,
        on_telemetry: Optional[Callable[[SingTelemetry], None]] = None,
    ):
        self.config = config or load_config("config/config.yaml")
        self.sc = self.config.sing
        self.enable_bench = enable_bench
        self.on_telemetry = on_telemetry

        # Parámetros dinámicos en caliente
        self.voice_threshold = self.sc.voice_threshold
        self.side_cancel = self.sc.side_cancel
        self.mouth_curve = self.sc.mouth_curve
        self.vibrato_depth = self.sc.vibrato_depth
        self.vad_threshold = self.sc.vad_threshold

        self.initial_voice = self.voice_threshold
        self.initial_cancel = self.side_cancel
        self.initial_curve = self.mouth_curve
        self.initial_vibrato = self.vibrato_depth
        self.initial_vad = self.vad_threshold

        self.controller: Optional[SkullRobotController] = None
        self.bench = SingBenchmark(enabled=enable_bench)
        self.capture = SystemAudioCapture(self.sc.source, self.sc.latency_ms)
        self.lyrics_sync = LyricsSync()
        self.lyrics_state = LyricsState()
        self.lrc_enabled = True
        self._last_lrc_track: Tuple[str, str] = ("", "")

        self._running = False
        self._stop_event = asyncio.Event()

    def cycle_device(self, step: int = 1) -> None:
        self.capture.cycle_device(step)

    def toggle_lrc(self) -> bool:
        self.lrc_enabled = not self.lrc_enabled
        return self.lrc_enabled

    def toggle_bench(self) -> bool:
        return self.bench.toggle()

    def adjust_voice_threshold(self, delta: float) -> float:
        self.voice_threshold = min(0.0300, max(0.0005, round(self.voice_threshold + delta, 4)))
        return self.voice_threshold

    def adjust_vad_threshold(self, delta: float) -> float:
        self.vad_threshold = min(0.95, max(0.10, round(self.vad_threshold + delta, 2)))
        return self.vad_threshold

    def adjust_side_cancel(self, delta: float) -> float:
        self.side_cancel = min(1.50, max(0.20, round(self.side_cancel + delta, 2)))
        return self.side_cancel

    def adjust_mouth_curve(self, delta: float) -> float:
        self.mouth_curve = min(1.50, max(0.20, round(self.mouth_curve + delta, 2)))
        return self.mouth_curve

    def adjust_vibrato_depth(self, delta: float) -> float:
        self.vibrato_depth = min(0.40, max(0.00, round(self.vibrato_depth + delta, 2)))
        return self.vibrato_depth

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()

    def get_calibration_diff(self) -> Dict[str, Tuple[float, float]]:
        """Devuelve diccionario con parámetros modificados respecto al inicio."""
        diff = {}
        if self.voice_threshold != self.initial_voice:
            diff["voice_threshold"] = (self.initial_voice, self.voice_threshold)
        if self.side_cancel != self.initial_cancel:
            diff["side_cancel"] = (self.initial_cancel, self.side_cancel)
        if self.mouth_curve != self.initial_curve:
            diff["mouth_curve"] = (self.initial_curve, self.mouth_curve)
        if self.vibrato_depth != self.initial_vibrato:
            diff["vibrato_depth"] = (self.initial_vibrato, self.vibrato_depth)
        if self.vad_threshold != self.initial_vad:
            diff["vad_threshold"] = (self.initial_vad, self.vad_threshold)
        return diff

    def save_calibration(self, yaml_path: str = "config/config.yaml") -> bool:
        """Persiste los parámetros calibrados en config.yaml."""
        try:
            with open(yaml_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}

            if "sing" not in data:
                data["sing"] = {}

            data["sing"]["voice_threshold"] = float(self.voice_threshold)
            data["sing"]["side_cancel"] = float(self.side_cancel)
            data["sing"]["mouth_curve"] = float(self.mouth_curve)
            data["sing"]["vibrato_depth"] = float(self.vibrato_depth)
            data["sing"]["vad_threshold"] = float(self.vad_threshold)

            with open(yaml_path, "w", encoding="utf-8") as f:
                yaml.dump(data, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

            return True
        except Exception:
            return False

    async def run(self) -> None:
        """Bucle principal de procesamiento de audio y control cinemático."""
        missing = [b for b in ("parec", "pactl") if shutil.which(b) is None]
        if missing:
            raise RuntimeError(f"Faltan herramientas del sistema: {', '.join(missing)}")

        own_controller = False
        if self.controller is None:
            self.controller = SkullRobotController(self.config)
            await self.controller.initialize()
            own_controller = True

        from faster_whisper.vad import get_vad_model
        vad = get_vad_model()

        is_mock = isinstance(self.controller.transport, MockTransport)
        hw_status = "Modo Mock (sin hardware)" if is_mock else f"Conectado ({self.config.servos.serial_port})"

        max_hangover_frames = max(1, int((self.sc.vad_hangover_ms / 1000.0) / FRAME_S))
        dsp_hangover_frames = 0
        prev_vocal_rms = 0.0

        band_mid = VocalBandFilter(self.sc.band_low_hz, self.sc.band_high_hz)
        band_side = VocalBandFilter(self.sc.band_low_hz, self.sc.band_high_hz)
        beat_detector = BassBeatDetector()
        envelope = VocalEnvelope(self.config.servos.mouth.max, self.sc.agc_window_s, self.mouth_curve, self.vibrato_depth, min_mouth=self.config.servos.mouth.min)
        m_rng = self.config.servos.mouth
        l_rng = self.config.servos.eyebrow_left
        r_rng = self.config.servos.eyebrow_right

        brows = MusicalEyebrows(
            base=l_rng.neutral,
            peak=l_rng.max - 6,
            base_right=r_rng.neutral,
            frown_left=l_rng.min + 2,
            frown_right=r_rng.min + 2,
        )
        vad_buf = np.zeros(VAD_WINDOW, dtype=np.float32)

        frame_count = 0
        idle_sent = False
        self._running = True
        self._stop_event.clear()

        try:
            async for frame in self.capture.frames():
                if self._stop_event.is_set():
                    break

                envelope.curve = self.mouth_curve
                envelope.vibrato_depth = self.vibrato_depth

                if frame is None:
                    if not idle_sent:
                        envelope.reset()
                        await self.controller.to_neutral()
                        idle_sent = True

                    frame_count += 1
                    if self.on_telemetry and frame_count % 5 == 0:
                        if self.lyrics_state.has_lyrics:
                            track_info = f"[LRC] {self.lyrics_state.artist} - {self.lyrics_state.title}"
                            lyric_line = f"\"{self.lyrics_state.current_line}\"" if self.lyrics_state.current_line else "(Instrumental)"
                        elif self.lyrics_state.player_active:
                            track_info = f"[DSP] {self.lyrics_state.artist} - {self.lyrics_state.title}"
                            lyric_line = "(Detección analítica DSP)"
                        else:
                            track_info = "[DSP] Sin reproductor detectado"
                            lyric_line = "(Silencio / Esperando audio)"

                        self.on_telemetry(SingTelemetry(
                            source=self.capture.current_source or "@DEFAULT_SINK@.monitor",
                            device_label=self.capture.current_label or "Sin audio detectado",
                            track_info=track_info,
                            lyric_line=lyric_line,
                            hw_status=hw_status,
                            mid_rms=0.0,
                            side_rms=0.0,
                            vocal_rms=0.0,
                            prob=0.0,
                            vad_thresh=self.vad_threshold,
                            voice_thresh=self.voice_threshold,
                            side_cancel=self.side_cancel,
                            active=False,
                            floor=envelope.floor or 0.0,
                            peak=envelope.peak,
                            level=0.0,
                            curve=self.mouth_curve,
                            vibrato=self.vibrato_depth,
                            mouth=m_rng.neutral,
                            max_mouth=m_rng.max,
                            brow_left=100,
                            brow_right=100,
                            bench_summary=self.bench.get_dashboard_summary(),
                        ))
                    continue
                idle_sent = False


                mid, side = frame

                # Detección de ritmo percusivo en bajos (<160 Hz)
                beat_impact = beat_detector.process(mid)

                # Filtrado pasa-banda
                mid_filt = band_mid.process(mid)
                side_filt = band_side.process(side)

                mid_rms = float(np.sqrt(np.mean(mid_filt ** 2)))
                side_rms = float(np.sqrt(np.mean(side_filt ** 2)))

                # Consultar MPRIS cada 8 cuadros (~160 ms)
                if frame_count % 8 == 0:
                    self.lyrics_state = await self.lyrics_sync.poll()
                    current_track = (self.lyrics_state.artist, self.lyrics_state.title)
                    if self.lyrics_state.title and current_track != self._last_lrc_track:
                        self._last_lrc_track = current_track
                        self.lrc_enabled = True

                # Cancelación Mid/Side
                vocal_rms = max(0.0, mid_rms - (self.side_cancel * side_rms))

                # Silero VAD
                vad_buf = np.concatenate((vad_buf[HOP:], mid))
                prob = float(vad(vad_buf)[0])

                # Ancho estéreo y transientes
                stereo_width = side_rms / (mid_rms + 1e-6)
                is_percussive = (vocal_rms > 0.015) and (vocal_rms > prev_vocal_rms * 2.8) and (prob < 0.65)
                prev_vocal_rms = vocal_rms

                # Decisión analítica pura DSP
                dsp_is_vocal = (
                    (prob >= self.vad_threshold)
                    and (vocal_rms >= self.voice_threshold)
                    and (stereo_width < 0.85)
                    and not is_percussive
                )
                if dsp_is_vocal:
                    dsp_hangover_frames = max_hangover_frames
                else:
                    dsp_hangover_frames = max(0, dsp_hangover_frames - 1)
                dsp_voice_active = (dsp_hangover_frames > 0) and (vocal_rms >= self.voice_threshold * 0.4)

                # Decisión física final acoplada a letras
                use_lrc = self.lrc_enabled and self.lyrics_state.has_lyrics
                if use_lrc:
                    if not self.lyrics_state.is_vocal_section:
                        voice_active = False
                    else:
                        voice_active = (vocal_rms >= self.voice_threshold * 0.5) and not is_percussive
                else:
                    voice_active = dsp_voice_active

                mouth, level = envelope.process(vocal_rms, voice_active)
                music_playing = mid_rms > 0.006
                brow_l, brow_r = brows.update(level, voice_active, beat_impact, music_playing, frame=mid, mid_rms=mid_rms)

                if use_lrc:
                    self.bench.record(
                        track_info=f"{self.lyrics_state.artist} - {self.lyrics_state.title}",
                        lrc_has_lyrics=self.lyrics_state.has_lyrics,
                        lrc_vocal=self.lyrics_state.is_vocal_section,
                        dsp_vocal=dsp_voice_active,
                        mid_rms=mid_rms,
                        side_rms=side_rms,
                        vocal_rms=vocal_rms,
                        vad_prob=prob,
                        mouth_angle=mouth,
                    )

                cmd = ServoCommand(
                    mouth=int(np.clip(mouth, m_rng.min, m_rng.max)),
                    eyebrow_left=int(np.clip(brow_l, l_rng.min, l_rng.max)),
                    eyebrow_right=int(np.clip(brow_r, r_rng.min, r_rng.max)),
                )
                await self.controller.transport.send(cmd)

                frame_count += 1
                if self.on_telemetry and frame_count % 5 == 0:
                    if self.lyrics_state.has_lyrics:
                        track_info = f"[LRC] {self.lyrics_state.artist} - {self.lyrics_state.title}"
                        lyric_line = f"\"{self.lyrics_state.current_line}\"" if self.lyrics_state.current_line else "(Instrumental)"
                    elif self.lyrics_state.player_active:
                        track_info = f"[DSP] {self.lyrics_state.artist} - {self.lyrics_state.title} (sin LRC)"
                        lyric_line = "(Detección analítica DSP)"
                    else:
                        track_info = "[DSP] Sin reproductor detectado"
                        lyric_line = "(Detección analítica DSP)"

                    telemetry = SingTelemetry(
                        source=self.capture.current_source or "@DEFAULT_SINK@.monitor",
                        device_label=self.capture.current_label,
                        track_info=track_info,
                        lyric_line=lyric_line,
                        hw_status=hw_status,
                        mid_rms=mid_rms,
                        side_rms=side_rms,
                        vocal_rms=vocal_rms,
                        prob=prob,
                        vad_thresh=self.vad_threshold,
                        voice_thresh=self.voice_threshold,
                        side_cancel=self.side_cancel,
                        active=voice_active,
                        floor=envelope.floor or 0.0,
                        peak=envelope.peak,
                        level=level,
                        curve=self.mouth_curve,
                        vibrato=self.vibrato_depth,
                        mouth=cmd.mouth,
                        max_mouth=m_rng.max,
                        brow_left=cmd.eyebrow_left,
                        brow_right=cmd.eyebrow_right,
                        bench_summary=self.bench.get_dashboard_summary(),
                    )
                    self.on_telemetry(telemetry)

        finally:
            self.bench.close()
            if own_controller and self.controller:
                await self.controller.shutdown()

