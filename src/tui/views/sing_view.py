"""
Vista TUI para Modo Canto (Karaoke / DSP PipeWire Monitor).
Renderiza el dashboard analítico de extracción Mid/Side, VAD, dinámica y servos.
"""
from typing import List
from src.common.types import SingTelemetry
from src.tui.terminal import bar, B_GREEN, B_YELLOW, B_CYAN, B_MAGENTA, B_WHITE, GREEN, YELLOW, CYAN, RESET, DIM


def render_sing_lines(t: SingTelemetry, max_width: int = 76) -> List[str]:
    """Genera las líneas de texto para el panel central de Canto."""
    gate_badge = f"{B_GREEN}[  VOZ DETECTADA  ]{RESET}" if t.active else f"{B_YELLOW}[ INSTRUMENTAL / SILENCIO ]{RESET}"

    lines = [
        f" Salida activa  : {B_CYAN}{t.device_label[:36]:<36}{RESET} {YELLOW}[D: Cambiar]{RESET}",
        f" Pista / Modo   : {B_MAGENTA}{t.track_info[:46]:<46}{RESET}",
        f" Letra karaoke  : {B_GREEN}{t.lyric_line[:46]:<46}{RESET}",
        f" Hardware ESP32 : {t.hw_status:<46}",
        "",
        f"{B_YELLOW} [1] EXTRACCIÓN ESTÉREO (MID/SIDE){RESET}",
        f"     Centro (Mid)     : [{bar(t.mid_rms, 0.05, 14)}] {t.mid_rms:.4f}  (Voz + Centro)",
        f"     Lados (Side)     : [{bar(t.side_rms, 0.05, 14)}] {t.side_rms:.4f}  (Guitarras/Synths)",
        f"     Voz aislada      : [{bar(t.vocal_rms, 0.05, 14)}] {B_GREEN}{t.vocal_rms:.4f}{RESET}  (Mid - Lados)",
        "",
        f"{B_YELLOW} [2] DETECCIÓN Y DISCRIMINACIÓN (ANTI-INSTRUMENTOS){RESET}",
        f"     Umbral de Voz    : {B_WHITE}{t.voice_thresh:.4f}{RESET}  {CYAN}[V/v: +/- 0.0005]{RESET}",
        f"     Prob. Silero VAD : [{bar(t.prob, 1.0, 14)}] {t.prob:.2f}  (Umbral: {t.vad_thresh:.2f}) {CYAN}[A/a: +/- 0.05]{RESET}",
        f"     Cancelación Side : {B_WHITE}{t.side_cancel:.2f}{RESET}  {CYAN}[C/c: +/- 0.05]{RESET}",
        f"     Estado Vocal     : {gate_badge}",
        "",
        f"{B_YELLOW} [3] ENVOLVENTE Y DINÁMICA{RESET}",
        f"     Piso / Pico AGC  : {t.floor:.4f} / {t.peak:.4f}",
        f"     Nivel relativo   : [{bar(t.level, 1.0, 14)}] {t.level:.2f}",
        f"     Curva boca       : {B_WHITE}{t.curve:.2f}{RESET}  {CYAN}[S/s: +/- 0.05]{RESET}",
        f"     Vibrato (4.2 Hz) : {B_WHITE}{t.vibrato:.2f}{RESET}  {CYAN}[M/m: +/- 0.02]{RESET}",
        "",
        f"{B_YELLOW} [4] MOVIMIENTO DE SERVOS{RESET}",
        f"     Mandíbula (0-{t.max_mouth:02d}°) : [{bar(t.mouth, t.max_mouth, 14)}] {B_GREEN}{t.mouth:02d}°{RESET}",
        f"     Cejas Izq / Der  : {t.brow_left:03d}° / {t.brow_right:03d}°",
        "",
        f"{B_YELLOW} [5] TELEMETRÍA BENCHMARK (DSP vs LRC GROUND TRUTH){RESET}",
        f"     {t.bench_summary if t.bench_summary else 'Iniciando benchmark...'}",
    ]
    return lines
