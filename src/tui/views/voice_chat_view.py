"""
Vista TUI para Dr. Bones Voice Chat (Diálogo con IA, Expresiones y Servos).
Renderiza el estado del pipeline conversacional, telemetría física y el historial de charla.
"""
from typing import List
from src.common.types import VoiceChatTelemetry
from src.tui.terminal import bar, B_GREEN, B_YELLOW, B_CYAN, B_MAGENTA, B_WHITE, B_RED, GREEN, YELLOW, CYAN, MAGENTA, RESET, DIM


def render_voice_chat_lines(t: VoiceChatTelemetry, max_width: int = 76) -> List[str]:
    """Genera las líneas de texto para el panel central de Voice Chat."""
    # Badge de estado dinámico
    if t.is_muted:
        state_badge = f"{B_RED}[  MICRÓFONO SILENCIADO (MUTED)  ]{RESET}"
    elif t.state_label == "ESCUCHANDO":
        state_badge = f"{B_GREEN}[  ESCUCHANDO... HABLA CUANDO QUIERAS  ]{RESET}"
    elif t.state_label == "PROCESANDO_STT":
        state_badge = f"{B_YELLOW}[  PROCESANDO AUDIO (WHISPER STT)  ]{RESET}"
    elif t.state_label == "PENSANDO_LLM":
        state_badge = f"{B_CYAN}[  DR. BONES PENSANDO RESPUESTA...  ]{RESET}"
    elif t.state_label == "HABLANDO":
        state_badge = f"{B_MAGENTA}[  HABLANDO Y ARTICULANDO SERVOS  ]{RESET}"
    else:
        state_badge = f"{B_WHITE}[  {t.state_label}  ]{RESET}"

    # Formateo de emoción
    emotion_tag = f"{B_MAGENTA}[ {t.current_emotion.upper()} ]{RESET}"

    # Limitar texto de diálogo a ancho disponible
    prompt_display = t.last_user_prompt if t.last_user_prompt else "(Esperando tu primera pregunta...)"
    reply_display = t.last_robot_reply if t.last_robot_reply else "(En silencio... esperando para insultar)"

    lines = [
        f" Estado Robot   : {state_badge}",
        f" Perfil de Voz  : {B_CYAN}{t.tts_profile}{RESET} {YELLOW}[V: Alternar Voz]{RESET}",
        f" Modelo LLM     : {B_WHITE}{t.llm_model}{RESET}",
        f" Hardware ESP32 : {t.transport_status}",
        "",
        f"{B_YELLOW} [1] MICRÓFONO & CAPTURA DE AUDIO{RESET}",
        f"     Volumen Mic      : [{bar(t.mic_rms, 0.04, 14)}] {t.mic_rms:.4f}  (Umbral: {t.mic_energy_threshold:.4f})",
        f"     Micrófono        : {B_RED if t.is_muted else B_GREEN}{'MUTEADO' if t.is_muted else 'ACTIVO'}{RESET} {CYAN}[M: Mute/Unmute]{RESET}",
        "",
        f"{B_YELLOW} [2] EXPRESIÓN FACIAL & CONTROL DE SERVOS{RESET}",
        f"     Mandíbula (0-{t.max_mouth:02d}°) : [{bar(t.mouth, t.max_mouth, 14)}] {B_GREEN}{t.mouth:02d}°{RESET}",
        f"     Cejas Izq / Der  : {t.brow_left:03d}° / {t.brow_right:03d}°",
        f"     Emoción Activa   : {emotion_tag}",
        "",
        f"{B_YELLOW} [3] DIÁLOGO CONVERSACIONAL RECIENTE{RESET}",
        f"     {CYAN}TÚ:{RESET} \"{prompt_display[:65]}\"",
    ]

    # Multilínea para la respuesta del robot
    words = reply_display.split()
    chunk_size = 10
    reply_chunks = [" ".join(words[i : i + chunk_size]) for i in range(0, len(words), chunk_size)]
    if not reply_chunks:
        reply_chunks = ["..."]

    lines.append(f"     {MAGENTA}BONES:{RESET} \"{reply_chunks[0]}")
    for next_chunk in reply_chunks[1:4]:
        lines.append(f"             {next_chunk}")
    lines[-1] += "\""

    if t.latency_summary:
        lines.extend([
            "",
            f"{B_YELLOW} [4] TELEMETRÍA DE LATENCIA{RESET}",
            f"     {DIM}{t.latency_summary}{RESET}",
        ])

    return lines
