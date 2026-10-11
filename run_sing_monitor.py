"""
run_sing_monitor.py: Modo canto v3 con extracción Mid/Side y micro-modulación vocal.

Captura el monitor estéreo de PipeWire (sin micrófono) y aísla la voz cancelando
los instrumentos abiertos a los lados (guitarras, synths, reverb).

Controles en caliente:
  [V/v] Subir / bajar umbral de voz mínima (+/- 0.0005)
  [C/c] Ajustar cancelación estéreo (Mid/Side contrast)
  [S/s] Sensibilidad / curva de apertura de boca
  [M/m] Profundidad de vibrato en notas largas
  [R/r] Reiniciar AGC
  [Q/q] Salir y preguntar si guardar en config.yaml
"""
import asyncio
import csv
from datetime import datetime
import math
import os
import re
import select
import shutil
import sys
import termios
import tty
from typing import AsyncIterator, Optional, Tuple

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi

from src.common.config import load_config
from src.common.types import ServoCommand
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
    """Cejas con inteligencia musical: siguen el ritmo en solos y la tensión al cantar."""

    def __init__(self, base: int = 98, peak: int = 124):
        self.base = base
        self.peak = peak
        self.vocal_energy = 0.0
        self.beat_rebound = 0.0
        self.tick = 0

    def reset(self) -> None:
        self.vocal_energy = 0.0
        self.beat_rebound = 0.0
        self.tick = 0

    def update(
        self,
        voice_level: float,
        voice_active: bool,
        beat_impact: float = 0.0,
        music_playing: bool = True,
    ) -> Tuple[int, int]:
        self.tick += 1
        span = self.peak - self.base

        if voice_active:
            # 1. Modo Cantante: Sigue el esfuerzo vocal con ataque rápido
            alpha = 0.30 if voice_level > self.vocal_energy else 0.08
            self.vocal_energy += (voice_level - self.vocal_energy) * alpha

            # Gesto de cantante: arqueo asimétrico en notas altas (> 50% de volumen)
            asym = (self.vocal_energy ** 2) * 5.0

            left_target = self.base + (span * self.vocal_energy) + asym
            right_target = self.base + (span * self.vocal_energy) - (asym * 0.3)

        elif music_playing:
            # 2. Modo Instrumental / Groove: Rebota con el bombo y pone cara de atención
            self.vocal_energy *= 0.85

            # El bombo levanta un resorte que decae suavemente
            self.beat_rebound = max(beat_impact * 0.45, self.beat_rebound * 0.75)

            # Ceja izquierda ligeramente arqueada ("escuchando el solo") + rebote de compás
            groove_offset = span * (0.12 + self.beat_rebound)
            left_target = self.base + groove_offset + 3.0
            right_target = self.base + groove_offset

        else:
            # 3. Silencio total: reposo neutro
            self.vocal_energy *= 0.90
            self.beat_rebound *= 0.80
            left_target = float(self.base)
            right_target = float(self.base)

        return int(round(left_target)), int(round(right_target))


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


class RawTerminal:
    """Modo cbreak para lectura de teclas en vivo sin parpadeo."""

    def __init__(self):
        self.is_tty = sys.stdin.isatty()
        self.fd = sys.stdin.fileno() if self.is_tty else None
        self.old_settings = None

    def __enter__(self):
        if self.is_tty and self.fd is not None:
            self.old_settings = termios.tcgetattr(self.fd)
            tty.setcbreak(self.fd)
            sys.stdout.write("\033[?25l\033[2J\033[H")
            sys.stdout.flush()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.is_tty and self.fd is not None and self.old_settings is not None:
            termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old_settings)
            sys.stdout.write("\033[?25h\033[0m\n")
            sys.stdout.flush()

    def get_key(self) -> Optional[str]:
        if self.is_tty and self.fd is not None:
            r, _, _ = select.select([self.fd], [], [], 0)
            if r:
                return sys.stdin.read(1)
        return None


def bar(val: float, max_val: float, width: int = 14) -> str:
    if max_val <= 0:
        filled = 0
    else:
        ratio = min(1.0, max(0.0, val / max_val))
        filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


def render_dashboard(
    source: str,
    device_label: str,
    track_info: str,
    lyric_line: str,
    hw_status: str,
    mid_rms: float,
    side_rms: float,
    vocal_rms: float,
    prob: float,
    vad_thresh: float,
    voice_thresh: float,
    side_cancel: float,
    active: bool,
    floor: float,
    peak: float,
    level: float,
    curve: float,
    vibrato: float,
    mouth: int,
    max_mouth: int,
    brow_left: int,
    brow_right: int,
    bench_summary: str = "",
) -> None:
    gate_badge = "\033[1;32m[  VOZ DETECTADA  ]\033[0m" if active else "\033[1;33m[ INSTRUMENTAL / SILENCIO ]\033[0m"

    out = (
        "\033[H"
        "\033[1;36m╔══════════════════════════════════════════════════════════════════════╗\033[0m\n"
        "\033[1;36m║     SKULL ROBOT — MODO CANTO v3 (MID/SIDE & MICRO-MODULACIÓN)        ║\033[0m\n"
        "\033[1;36m╚══════════════════════════════════════════════════════════════════════╝\033[0m\n"
        f" Salida activa  : \033[1;36m{device_label[:46]:<46}\033[0m \033[0;33m[D: Cambiar]\033[0m\n"
        f" Pista / Modo   : \033[1;35m{track_info[:46]:<46}\033[0m\n"
        f" Letra karaoke  : \033[1;32m{lyric_line[:46]:<46}\033[0m\n"
        f" Hardware ESP32 : {hw_status:<48}\n\n"
        "\033[1;33m [1] EXTRACCIÓN ESTÉREO (MID/SIDE)\033[0m\n"
        f"     Centro (Mid)     : [{bar(mid_rms, 0.05)}] {mid_rms:.4f}  (Voz + Centro)\n"
        f"     Lados (Side)     : [{bar(side_rms, 0.05)}] {side_rms:.4f}  (Guitarras/Synths)\n"
        f"     Voz aislada      : [{bar(vocal_rms, 0.05)}] \033[1;32m{vocal_rms:.4f}\033[0m  (Mid - Lados)\n\n"
        "\033[1;33m [2] DETECCIÓN Y DISCRIMINACIÓN (ANTI-INSTRUMENTOS)\033[0m\n"
        f"     Umbral de Voz    : \033[1;37m{voice_thresh:.4f}\033[0m  \033[0;36m[V/v: +/- 0.0005]\033[0m\n"
        f"     Prob. Silero VAD : [{bar(prob, 1.0)}] {prob:.2f}  (Umbral: {vad_thresh:.2f}) \033[0;36m[A/a: +/- 0.05]\033[0m\n"
        f"     Cancelación Side : \033[1;37m{side_cancel:.2f}\033[0m  \033[0;36m[C/c: +/- 0.05]\033[0m\n"
        f"     Estado Vocal     : {gate_badge}\n\n"
        "\033[1;33m [3] ENVOLVENTE Y DINÁMICA\033[0m\n"
        f"     Piso / Pico AGC  : {floor:.4f} / {peak:.4f}\n"
        f"     Nivel relativo   : [{bar(level, 1.0)}] {level:.2f}\n"
        f"     Curva boca       : \033[1;37m{curve:.2f}\033[0m  \033[0;36m[S/s: +/- 0.05]\033[0m\n"
        f"     Vibrato (4.2 Hz) : \033[1;37m{vibrato:.2f}\033[0m  \033[0;36m[M/m: +/- 0.02]\033[0m\n\n"
        "\033[1;33m [4] MOVIMIENTO DE SERVOS\033[0m\n"
        f"     Mandíbula (0-{max_mouth}°) : [{bar(mouth, max_mouth)}] \033[1;32m{mouth:02d}°\033[0m\n"
        f"     Cejas Izq / Der  : {brow_left:03d}° / {brow_right:03d}°\n\n"
        f"\033[1;33m [5] TELEMETRÍA BENCHMARK (DSP vs LRC GROUND TRUTH)\033[0m\n"
        f"     {bench_summary}\n\n"
        "\033[0;37m──────────────────────────────────────────────────────────────────────\033[0m\n"
        "\033[1;37m Controles:\033[0m \033[0;32m[D/d]\033[0m Salida | \033[0;32m[B/b]\033[0m Log Bench | \033[0;32m[V/v]\033[0m Umbral Voz | \033[0;32m[A/a]\033[0m VAD | \033[0;32m[C/c]\033[0m Cancelación | \033[0;32m[S/s]\033[0m Curva | \033[0;32m[M/m]\033[0m Vibrato | \033[0;32m[R/r]\033[0m Reset | \033[0;31m[Q/q]\033[0m Salir \033[K\n"
    )
    sys.stdout.write(out)
    sys.stdout.flush()


def save_calibration_to_yaml(
    voice_thresh: float,
    side_cancel: float,
    curve: float,
    vibrato: float,
    vad_threshold: float,
    yaml_path: str = "config/config.yaml",
) -> bool:
    try:
        with open(yaml_path, "r", encoding="utf-8") as f:
            content = f.read()

        content = re.sub(r"(voice_threshold:\s*)[0-9.]+", rf"\g<1>{voice_thresh:.4f}", content)
        content = re.sub(r"(side_cancel:\s*)[0-9.]+", rf"\g<1>{side_cancel:.2f}", content)
        content = re.sub(r"(mouth_curve:\s*)[0-9.]+", rf"\g<1>{curve:.2f}", content)
        content = re.sub(r"(vibrato_depth:\s*)[0-9.]+", rf"\g<1>{vibrato:.2f}", content)
        content = re.sub(r"(vad_threshold:\s*)[0-9.]+", rf"\g<1>{vad_threshold:.2f}", content)

        with open(yaml_path, "w", encoding="utf-8") as f:
            f.write(content)
        return True
    except Exception as e:
        print(f"[ERROR] No se pudo guardar config.yaml: {e}")
        return False


async def run_sing(enable_bench: bool = True) -> None:
    config = load_config("config/config.yaml")
    sc = config.sing

    missing = [b for b in ("parec", "pactl") if shutil.which(b) is None]
    if missing:
        print(f"[ERROR] Faltan herramientas: {', '.join(missing)}")
        return

    print("[INFO] Cargando modelo Silero VAD...")
    from faster_whisper.vad import get_vad_model
    vad = get_vad_model()

    controller = SkullRobotController(config)
    await controller.initialize()
    is_mock = isinstance(controller.transport, MockTransport)
    hw_status = "Modo Mock (sin hardware)" if is_mock else f"Conectado ({config.servos.serial_port})"

    # Parámetros calibrables
    current_voice_thresh = sc.voice_threshold
    current_side_cancel = sc.side_cancel
    current_curve = sc.mouth_curve
    current_vibrato = sc.vibrato_depth
    current_vad_thresh = sc.vad_threshold

    initial_voice = current_voice_thresh
    initial_cancel = current_side_cancel
    initial_curve = current_curve
    initial_vibrato = current_vibrato
    initial_vad = current_vad_thresh

    max_hangover_frames = max(1, int((sc.vad_hangover_ms / 1000.0) / FRAME_S))
    hangover_frames = 0
    dsp_hangover_frames = 0
    prev_vocal_rms = 0.0

    band_mid = VocalBandFilter(sc.band_low_hz, sc.band_high_hz)
    band_side = VocalBandFilter(sc.band_low_hz, sc.band_high_hz)
    beat_detector = BassBeatDetector()
    envelope = VocalEnvelope(config.servos.mouth.max, sc.agc_window_s, current_curve, current_vibrato, min_mouth=config.servos.mouth.min)
    brows = MusicalEyebrows(sc.eyebrow_base, sc.eyebrow_peak)
    bench = SingBenchmark(enabled=enable_bench)
    vad_buf = np.zeros(VAD_WINDOW, dtype=np.float32)

    m_rng, l_rng, r_rng = config.servos.mouth, config.servos.eyebrow_left, config.servos.eyebrow_right
    capture = SystemAudioCapture(sc.source, sc.latency_ms)
    lyrics_sync = LyricsSync()
    lyrics_state = LyricsState()

    frame_count = 0
    idle_sent = False

    with RawTerminal() as term:
        try:
            async for frame in capture.frames():
                key = term.get_key()
                if key:
                    if key in ("q", "Q", "\x03"):
                        break
                    elif key in ("d", "D", "\t"):
                        capture.cycle_device()
                    elif key in ("b", "B"):
                        bench.toggle()
                    elif key == "V":
                        current_voice_thresh = min(0.0300, round(current_voice_thresh + 0.0005, 4))
                    elif key == "v":
                        current_voice_thresh = max(0.0005, round(current_voice_thresh - 0.0005, 4))
                    elif key == "A":
                        current_vad_thresh = min(0.95, round(current_vad_thresh + 0.05, 2))
                    elif key == "a":
                        current_vad_thresh = max(0.10, round(current_vad_thresh - 0.05, 2))
                    elif key == "C":
                        current_side_cancel = min(1.50, round(current_side_cancel + 0.05, 2))
                    elif key == "c":
                        current_side_cancel = max(0.20, round(current_side_cancel - 0.05, 2))
                    elif key == "S":
                        current_curve = min(1.50, round(current_curve + 0.05, 2))
                        envelope.curve = current_curve
                    elif key == "s":
                        current_curve = max(0.20, round(current_curve - 0.05, 2))
                        envelope.curve = current_curve
                    elif key == "M":
                        current_vibrato = min(0.40, round(current_vibrato + 0.02, 2))
                        envelope.vibrato_depth = current_vibrato
                    elif key == "m":
                        current_vibrato = max(0.00, round(current_vibrato - 0.02, 2))
                        envelope.vibrato_depth = current_vibrato
                    elif key in ("r", "R"):
                        envelope.reset()

                if frame is None:
                    if not idle_sent:
                        envelope.reset()
                        await controller.to_neutral()
                        idle_sent = True
                    continue
                idle_sent = False

                mid, side = frame

                # 0. Detección de impacto de bombo / percusión en graves (< 160 Hz)
                beat_impact = beat_detector.process(mid)

                # Pasa-banda 300-3000 Hz
                mid_filt = band_mid.process(mid)
                side_filt = band_side.process(side)

                mid_rms = float(np.sqrt(np.mean(mid_filt ** 2)))
                side_rms = float(np.sqrt(np.mean(side_filt ** 2)))

                # Consultar sincronía de letras vía MPRIS cada 8 cuadros (~160 ms)
                if frame_count % 8 == 0:
                    lyrics_state = await lyrics_sync.poll()

                # Aislamiento vocal del centro
                vocal_rms = max(0.0, mid_rms - (current_side_cancel * side_rms))

                # 1. Silero VAD sobre canal central (bloquea piano, guitarras y flautas)
                vad_buf = np.concatenate((vad_buf[HOP:], mid))
                prob = float(vad(vad_buf)[0])

                # 2. Ancho estéreo (rechaza instrumentos abiertos a los lados)
                stereo_width = side_rms / (mid_rms + 1e-6)

                # 3. Detector de transientes percusivos (caza-tambores y martillazo de piano)
                is_percussive = (vocal_rms > 0.015) and (vocal_rms > prev_vocal_rms * 2.8) and (prob < 0.65)
                prev_vocal_rms = vocal_rms

                # 4. Decisión Analítica Pura del DSP (para comparar contra LRC o usar en fallback)
                dsp_is_vocal = (
                    (prob >= current_vad_thresh)
                    and (vocal_rms >= current_voice_thresh)
                    and (stereo_width < 0.85)
                    and not is_percussive
                )
                if dsp_is_vocal:
                    dsp_hangover_frames = max_hangover_frames
                else:
                    dsp_hangover_frames = max(0, dsp_hangover_frames - 1)
                dsp_voice_active = (dsp_hangover_frames > 0) and (vocal_rms >= current_voice_thresh * 0.4)

                # Decisión final de articulación física
                if lyrics_state.has_lyrics:
                    if not lyrics_state.is_vocal_section:
                        # CANDADO KARAOKE: Silencio instrumental 100% garantizado
                        voice_active = False
                    else:
                        # Sección con letra: modula con el audio real
                        voice_active = (vocal_rms >= current_voice_thresh * 0.5) and not is_percussive
                else:
                    voice_active = dsp_voice_active

                mouth, level = envelope.process(vocal_rms, voice_active)
                music_playing = mid_rms > 0.006
                brow_l, brow_r = brows.update(level, voice_active, beat_impact, music_playing)

                # Telemetría de benchmarking: compara predicción DSP vs verdad de LRC
                if lyrics_state.has_lyrics:
                    bench.record(
                        track_info=f"{lyrics_state.artist} - {lyrics_state.title}",
                        lrc_has_lyrics=lyrics_state.has_lyrics,
                        lrc_vocal=lyrics_state.is_vocal_section,
                        dsp_vocal=dsp_voice_active,
                        mid_rms=mid_rms,
                        side_rms=side_rms,
                        vocal_rms=vocal_rms,
                        vad_prob=prob,
                        mouth_angle=mouth,
                    )

                await controller.transport.send(ServoCommand(
                    mouth=int(np.clip(mouth, m_rng.min, m_rng.max)),
                    eyebrow_left=int(np.clip(brow_l, l_rng.min, l_rng.max)),
                    eyebrow_right=int(np.clip(brow_r, r_rng.min, r_rng.max)),
                ))

                frame_count += 1
                if frame_count % 5 == 0:
                    if lyrics_state.has_lyrics:
                        track_info = f"[LRC] {lyrics_state.artist} - {lyrics_state.title}"
                        lyric_line = f"\"{lyrics_state.current_line}\"" if lyrics_state.current_line else "(Instrumental)"
                    elif lyrics_state.player_active:
                        track_info = f"[DSP] {lyrics_state.artist} - {lyrics_state.title} (sin LRC)"
                        lyric_line = "(Detección analítica DSP)"
                    else:
                        track_info = "[DSP] Sin reproductor detectado"
                        lyric_line = "(Detección analítica DSP)"

                    render_dashboard(
                        source=capture.current_source or "@DEFAULT_SINK@.monitor",
                        device_label=capture.current_label,
                        track_info=track_info,
                        lyric_line=lyric_line,
                        hw_status=hw_status,
                        mid_rms=mid_rms,
                        side_rms=side_rms,
                        vocal_rms=vocal_rms,
                        prob=prob,
                        vad_thresh=current_vad_thresh,
                        voice_thresh=current_voice_thresh,
                        side_cancel=current_side_cancel,
                        active=voice_active,
                        floor=envelope.floor or 0.0,
                        peak=envelope.peak,
                        level=level,
                        curve=current_curve,
                        vibrato=current_vibrato,
                        mouth=mouth,
                        max_mouth=m_rng.max,
                        brow_left=brow_l,
                        brow_right=brow_r,
                        bench_summary=bench.get_dashboard_summary(),
                    )
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
        finally:
            bench.close()
            await controller.shutdown()

    print("\n[SUCCESS] Modo canto detenido. Servos en neutral.")
    bench.print_summary()

    changed = (
        (current_voice_thresh != initial_voice)
        or (current_side_cancel != initial_cancel)
        or (current_curve != initial_curve)
        or (current_vibrato != initial_vibrato)
        or (current_vad_thresh != initial_vad)
    )
    if changed:
        print("\n[INFO] Parámetros calibrados en esta sesión:")
        print(f"  - voice_threshold: {current_voice_thresh:.4f} (inicial: {initial_voice:.4f})")
        print(f"  - vad_threshold:   {current_vad_thresh:.2f} (inicial: {initial_vad:.2f})")
        print(f"  - side_cancel:     {current_side_cancel:.2f} (inicial: {initial_cancel:.2f})")
        print(f"  - mouth_curve:     {current_curve:.2f} (inicial: {initial_curve:.2f})")
        print(f"  - vibrato_depth:   {current_vibrato:.2f} (inicial: {initial_vibrato:.2f})")
        try:
            ans = input("\n¿Deseas guardar estos valores en config/config.yaml? [s/N]: ").strip().lower()
            if ans in ("s", "si", "y", "yes"):
                if save_calibration_to_yaml(current_voice_thresh, current_side_cancel, current_curve, current_vibrato, current_vad_thresh):
                    print("[SUCCESS] Guardado en config/config.yaml.")
        except (EOFError, KeyboardInterrupt):
            pass


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Skull Robot - Modo Canto v3")
    parser.add_argument("--no-bench", action="store_true", help="Desactivar registro de telemetría a logs/sing_benchmark.csv")
    args = parser.parse_args()

    try:
        asyncio.run(run_sing(enable_bench=not args.no_bench))
    except KeyboardInterrupt:
        pass
