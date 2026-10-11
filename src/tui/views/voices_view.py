"""
Vista TUI para Selección y Gestión de Voces en Caliente.
Permite navegar y activar perfiles de Kokoro, Piper y Edge-TTS.
"""
from typing import List
from src.brain.voice_catalog import VOICE_CATALOG, VoiceProfile
from src.tui.terminal import B_GREEN, B_YELLOW, B_CYAN, B_MAGENTA, B_WHITE, GREEN, YELLOW, CYAN, RESET, DIM, BOLD


def render_voices_lines(active_profile_id: str, cursor_idx: int = 0, max_width: int = 76) -> List[str]:
    """Genera las líneas de texto para el panel central de Voces."""
    lines = [
        f" {BOLD}CATÁLOGO DE PERFILES DE VOZ DISPONIBLES{RESET}",
        f" {DIM}Navega con [↑/↓] o teclas [J/K], activa con [ENTER] o cambia rápido con [V]{RESET}",
        "",
    ]

    for idx, profile in enumerate(VOICE_CATALOG):
        is_active = (profile.id == active_profile_id)
        is_selected = (idx == cursor_idx)

        prefix = " > " if is_selected else "   "
        active_tag = f" {B_GREEN}[ACTIVO]{RESET}" if is_active else ""

        if is_selected:
            title_str = f"{B_CYAN}{prefix}{idx + 1}. {profile.name}{RESET}{active_tag}"
        else:
            title_str = f"{prefix}{idx + 1}. {profile.name}{active_tag}"

        desc_str = f"       {DIM}Motor: {profile.engine.upper()} | {profile.description}{RESET}"

        lines.append(title_str)
        lines.append(desc_str)
        lines.append("")

    lines.extend([
        f"{YELLOW} [INFO] Kokoro corre offline por ONNX con pesos mezclados en RAM.{RESET}",
        f"{YELLOW} [INFO] Edge-TTS requiere conexión a internet.{RESET}",
        f"{YELLOW} [INFO] Piper funciona 100% offline y usa mínimos recursos.{RESET}",
    ])

    return lines
