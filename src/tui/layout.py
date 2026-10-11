"""
Marco y layout global de la TUI para Skull Robot.
Genera la cuadrícula de terminal con Header, Sidebar, Monitor Central y Footer.
Maneja cálculo de ancho visual ignorando secuencias de escape ANSI.
"""
import re
from typing import List, Tuple, Optional
from src.tui.terminal import (
    get_terminal_size,
    B_CYAN,
    B_GREEN,
    B_WHITE,
    B_YELLOW,
    CYAN,
    DIM,
    GREEN,
    RESET,
    YELLOW,
)

ANSI_REGEX = re.compile(r"\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])")


def strip_ansi(s: str) -> str:
    """Remueve todas las secuencias de escape ANSI de un string."""
    return ANSI_REGEX.sub("", s)


def visual_len(s: str) -> int:
    """Calcula la longitud visual del texto en columnas de terminal."""
    return len(strip_ansi(s))


def pad_line(s: str, width: int) -> str:
    """Rellena una cadena considerando su longitud visual en pantalla."""
    vlen = visual_len(s)
    if vlen > width:
        # Si excede el ancho, recortamos versión sin ANSI para no desalinear
        clean = strip_ansi(s)
        return clean[: width - 1] + "…" if width > 1 else clean[:width]
    return s + " " * (width - vlen)


class GlobalLayout:
    """Orquestador de renderizado del marco de la aplicación."""

    SIDEBAR_WIDTH = 20

    @staticmethod
    def render(
        active_view_idx: int,       # 1: Voice Chat, 2: Canto, 3: Voces
        view_title: str,
        hw_status: str,
        active_voice_name: str,
        center_lines: List[str],
        custom_footer: str = "",
        log_lines: Optional[List[str]] = None,
    ) -> str:
        cols, rows = get_terminal_size()

        # Si la terminal es demasiado pequeña para dibujar cajas
        if cols < 72 or rows < 18:
            return (
                "\033[H"
                f"\n {B_YELLOW}[SKULL ROBOT]{RESET}\n"
                f" Ventana de terminal reducida: ({cols}x{rows})\n"
                f" Por favor agranda la ventana a mínimo 74x20 para ver la interfaz completa.\n"
            )

        sb_w = GlobalLayout.SIDEBAR_WIDTH
        center_w = max(48, cols - sb_w - 3)

        num_logs = 3 if rows >= 23 else 2

        # 8 líneas fijas estructurales + num_logs.
        # body_height = max(7, rows - 9 - num_logs) para que el total sea rows - 1 (cero auto-scroll).
        body_height = max(7, rows - 9 - num_logs)

        # 1. Header superior
        hw_tag = f"HW: {hw_status}"
        header_text = f"  SKULL ROBOT v3.0  │  MODO: {view_title.upper()}  │  {hw_tag}  "
        header_line = f"│{pad_line(header_text, cols - 2)}│"

        # 2. Contenido de la Sidebar
        v1 = f" {B_GREEN}> 1. Chat (IA){RESET}" if active_view_idx == 1 else "   1. Chat (IA)"
        v2 = f" {B_GREEN}> 2. Canto (DSP){RESET}" if active_view_idx == 2 else "   2. Canto (DSP)"
        v3 = f" {B_GREEN}> 3. Voces{RESET}" if active_view_idx == 3 else "   3. Voces"

        sidebar_items = [
            f"{B_CYAN}[VISTAS]{RESET}",
            v1,
            v2,
            v3,
            "",
            f"{B_CYAN}[SISTEMA]{RESET}",
            f"{DIM}Voz Activa:{RESET}",
            f" {active_voice_name[:16]}",
            "",
            f"{DIM}Atajos:{RESET}",
            " [1-3] Vista",
            " [V]   Voz",
            " [M]   Mute",
            " [Q]   Salir",
        ]

        # Rellenar listas para igualar altura del cuerpo exactamente
        padded_sidebar = [pad_line(sidebar_items[i] if i < len(sidebar_items) else "", sb_w) for i in range(body_height)]
        padded_center = [pad_line(center_lines[i] if i < len(center_lines) else "", center_w) for i in range(body_height)]

        # 3. Líneas de separación de caja
        top_border = f"┌{'─' * (cols - 2)}┐"
        header_sep = f"├{'─' * sb_w}┬{'─' * center_w}┤"
        log_sep = f"├{'─' * sb_w}┴{'─' * center_w}┤"
        log_header = f"│{pad_line(f' {B_CYAN}[TELEMETRÍA Y LOGS DEL SISTEMA]{RESET}', cols - 2)}│"

        # 4. Líneas de logs del sistema
        actual_logs = log_lines if log_lines else []
        display_logs = actual_logs[-num_logs:] if actual_logs else []
        while len(display_logs) < num_logs:
            display_logs.insert(0, f"{DIM}(sin eventos recientes){RESET}")

        rendered_logs = []
        for l_txt in display_logs:
            rendered_logs.append(f"│{pad_line(' ' + l_txt, cols - 2)}│")

        footer_sep = f"├{'─' * (cols - 2)}┤"
        bottom_border = f"└{'─' * (cols - 2)}┘"

        # 5. Footer
        default_footer = f" Controles: {B_WHITE}[1-3]{RESET} Vistas | {B_WHITE}[V]{RESET} Siguiente Voz | {B_WHITE}[M]{RESET} Mute Mic | {B_WHITE}[Q]{RESET} Salir"
        footer_content = custom_footer if custom_footer else default_footer
        footer_line = f"│{pad_line(footer_content, cols - 2)}│"

        # 6. Ensamblado del buffer (sin salto final para evitar auto-scroll)
        output_rows = [
            top_border,
            header_line,
            header_sep,
        ]

        for s_line, c_line in zip(padded_sidebar, padded_center):
            output_rows.append(f"│{s_line}│{c_line}│")

        output_rows.append(log_sep)
        output_rows.append(log_header)
        output_rows.extend(rendered_logs)
        output_rows.extend([
            footer_sep,
            footer_line,
            bottom_border,
        ])

        return "\033[H" + "\n".join(output_rows)

