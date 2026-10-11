#!/usr/bin/env python3
"""
tools/test_servos.py: Calibrador puramente manual para los 3 servos del ESP32.
Mantiene la posición fija continua (anti-watchdog) sin ningún movimiento automático.
"""
import collections
import glob
import os
import select
import sys
import termios
import threading
import time
import tty
from typing import Optional
import serial
import yaml

# ANSI Colors
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
B_GREEN = "\033[1;32m"
B_CYAN = "\033[1;36m"
B_YELLOW = "\033[1;33m"
B_WHITE = "\033[1;37m"
B_RED = "\033[1;31m"
GREEN = "\033[32m"
CYAN = "\033[36m"
YELLOW = "\033[33m"


def load_config_port() -> tuple[str, int]:
    """Carga configuración por defecto de config/config.yaml."""
    port = "/dev/ttyUSB0"
    baud = 115200
    try:
        with open("config/config.yaml", "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
            port = cfg.get("servos", {}).get("serial_port", port)
            baud = cfg.get("servos", {}).get("baudrate", baud)
    except Exception:
        pass
    return port, baud


def detect_serial_port(preferred_port: str) -> Optional[str]:
    """Valida el puerto preferido o busca puertos compatibles."""
    ports = glob.glob("/dev/ttyUSB*") + glob.glob("/dev/ttyACM*")
    if preferred_port in ports:
        return preferred_port
    return ports[0] if ports else None


def bar(val: float, min_val: float, max_val: float, width: int = 16) -> str:
    """Genera barra de texto normalizada."""
    span = max_val - min_val
    if span <= 0:
        ratio = 0.0
    else:
        ratio = min(1.0, max(0.0, (val - min_val) / span))
    filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


class ServoCalibrator:
    """Controlador y bucle de calibración manual."""

    def __init__(self, ser: serial.Serial, port: str, baud: int):
        self.ser = ser
        self.port = port
        self.baud = baud

        # Ángulos actuales (inician en neutro)
        self.mouth = 0          # 0° a 12° (Límite mecánico estricto)
        self.brow_left = 100    # 0° a 180° (Neutral: 100°)
        self.brow_right = 85    # 0° a 180° (Neutral: 85°)

        self.active_motor = 1   # 1: Boca, 2: Ceja Izq, 3: Ceja Der
        self.running = True
        self.lock = threading.Lock()
        self.esp_logs = collections.deque(maxlen=6)
        self.keepalive_thread = threading.Thread(target=self._keepalive_worker, daemon=True)
        self.reader_thread = threading.Thread(target=self._reader_worker, daemon=True)

    def start(self) -> None:
        self.keepalive_thread.start()
        self.reader_thread.start()

    def stop(self) -> None:
        self.running = False
        self.reset_neutral()
        time.sleep(0.1)

    def reset_neutral(self) -> None:
        """Regresa todos los motores a neutral."""
        with self.lock:
            self.mouth = 0
            self.brow_left = 100
            self.brow_right = 85
        self._send_command()

    def _send_command(self) -> None:
        """Envía el comando serie inmediato."""
        with self.lock:
            line = f"M:{self.mouth},CI:{self.brow_left},CD:{self.brow_right}\n"
        try:
            if self.ser and self.ser.is_open:
                self.ser.write(line.encode("utf-8"))
        except Exception:
            pass

    def _keepalive_worker(self) -> None:
        """
        Envía los ángulos continuamente a 20 Hz (cada 50 ms).
        Esto derrota al watchdog del ESP32 (timeout 2s) y mantiene los motores fijos.
        """
        while self.running:
            self._send_command()
            time.sleep(0.05)

    def _reader_worker(self) -> None:
        """Lee respuestas y logs de telemetría emitidos por el ESP32."""
        while self.running:
            try:
                if self.ser and self.ser.is_open and self.ser.in_waiting > 0:
                    raw = self.ser.readline()
                    if raw:
                        line = raw.decode("utf-8", errors="replace").strip()
                        if line:
                            with self.lock:
                                self.esp_logs.append(line)
            except Exception:
                pass
            time.sleep(0.01)

    def adjust_active(self, delta: int) -> None:
        """Ajusta el ángulo del motor seleccionado."""
        with self.lock:
            if self.active_motor == 1:
                self.mouth = max(0, min(12, self.mouth + delta))
            elif self.active_motor == 2:
                self.brow_left = max(0, min(180, self.brow_left + delta))
            elif self.active_motor == 3:
                self.brow_right = max(0, min(180, self.brow_right + delta))
        self._send_command()

    def set_active_angle(self, angle: int) -> None:
        """Asigna un ángulo exacto al motor activo."""
        with self.lock:
            if self.active_motor == 1:
                self.mouth = max(0, min(12, angle))
            elif self.active_motor == 2:
                self.brow_left = max(0, min(180, angle))
            elif self.active_motor == 3:
                self.brow_right = max(0, min(180, angle))
        self._send_command()

    def render(self) -> str:
        """Renderiza la pantalla de calibración."""
        names = {1: "BOCA / MANDÍBULA", 2: "CEJA IZQUIERDA", 3: "CEJA DERECHA"}
        active_name = names.get(self.active_motor, "DESCONOCIDO")

        m1_mark = f"{B_CYAN}> [1]{RESET}" if self.active_motor == 1 else "  [1]"
        m2_mark = f"{B_CYAN}> [2]{RESET}" if self.active_motor == 2 else "  [2]"
        m3_mark = f"{B_CYAN}> [3]{RESET}" if self.active_motor == 3 else "  [3]"

        m_bar = bar(self.mouth, 0, 12, 16)
        l_bar = bar(self.brow_left, 0, 180, 16)
        r_bar = bar(self.brow_right, 0, 180, 16)

        with self.lock:
            logs = list(self.esp_logs)

        log_lines = ""
        if not logs:
            log_lines = f"   {DIM}(Sin mensajes aún del ESP32...){RESET}\n"
        else:
            for l in logs[-5:]:
                color = B_RED if "BROWNOUT" in l or "ERROR" in l else CYAN
                log_lines += f"   {color}▸ {l}{RESET}\n"

        out = (
            "\033[H"
            f"{B_CYAN}╔══════════════════════════════════════════════════════════════════╗{RESET}\n"
            f"{B_CYAN}║     CALIBRADOR MANUAL DE SERVOS — MODO FIJO (SIN AUTO-MOV)       ║{RESET}\n"
            f"{B_CYAN}╚══════════════════════════════════════════════════════════════════╝{RESET}\n"
            f" Puerto : {B_WHITE}{self.port}{RESET} ({self.baud} baud) | Keepalive: {B_GREEN}ACTIVO (20 Hz){RESET}\n\n"
            f" {BOLD}POSICIONES FIJAS ACTUALES:{RESET}\n\n"
            f" {m1_mark} Boca / Mandíbula : [{m_bar}] {B_GREEN}{self.mouth:02d}°{RESET}   (Neutral: 0°, Límite seguro: 0-12°)\n"
            f" {m2_mark} Ceja Izquierda   : [{l_bar}] {B_GREEN}{self.brow_left:03d}°{RESET}  (Neutral: 100°, Límite: 80-140°)\n"
            f" {m3_mark} Ceja Derecha     : [{r_bar}] {B_GREEN}{self.brow_right:03d}°{RESET}  (Neutral: 85°, Límite: 70-140°)\n\n"
            f" Motor activo seleccionado : {B_YELLOW}{active_name}{RESET}\n"
            f" Comando enviado al ESP32  : {DIM}M:{self.mouth},CI:{self.brow_left},CD:{self.brow_right}{RESET}\n\n"
            f"{DIM}──────────────────────────────────────────────────────────────────{RESET}\n"
            f" {BOLD}Controles manuales:{RESET}\n"
            f"   {B_WHITE}[1 / 2 / 3]{RESET} Seleccionar motor activo (Boca / Ceja Izq / Ceja Der)\n"
            f"   {B_WHITE}[← / →]{RESET}     Alternar motor activo anterior / siguiente\n"
            f"   {B_WHITE}[↑ / ↓]{RESET}     Mover motor activo +/- 1° (Fino)\n"
            f"   {B_WHITE}[W / S]{RESET}     Mover motor activo +/- 5° (Rápido)\n"
            f"   {B_WHITE}[E / e]{RESET}     Escribir ángulo exacto con teclado numérico\n"
            f"   {B_YELLOW}[R / r]{RESET}     {B_YELLOW}REINICIAR TODOS LOS MOTORES A NEUTRAL{RESET}\n"
            f"   {B_RED}[Q / q]{RESET}     Salir limpiamente (regresa a neutral)\n\n"
            f"{DIM}──────────────────────────────────────────────────────────────────{RESET}\n"
            f" {BOLD}TELEMETRÍA EN VIVO DESDE ESP32:{RESET}\n"
            f"{log_lines}\n"
            "\033[K"
        )
        return out


def main() -> None:
    pref_port, baud = load_config_port()
    port = detect_serial_port(pref_port)

    if not port:
        print("[ERROR] No se detectó ningún ESP32 conectado en /dev/ttyUSB* o /dev/ttyACM*")
        sys.exit(1)

    print(f"[INFO] Conectando al ESP32 en {port}...")
    try:
        ser = serial.Serial(port, baudrate=baud, timeout=0.1)
        time.sleep(1.5)  # Estabilizar DTR
        ser.reset_input_buffer()
    except Exception as e:
        print(f"[ERROR] No se pudo abrir el puerto {port}: {e}")
        sys.exit(1)

    calib = ServoCalibrator(ser, port, baud)
    calib.start()

    # Modo cbreak en terminal
    fd = sys.stdin.fileno()
    old_attr = termios.tcgetattr(fd)
    tty.setcbreak(fd)

    # Entrar a alternate screen
    sys.stdout.write("\033[?1049h\033[2J\033[?25l")
    sys.stdout.flush()

    last_render = ""

    try:
        while True:
            # 1. Renderizar si cambió
            frame = calib.render()
            if frame != last_render:
                sys.stdout.write(frame)
                sys.stdout.flush()
                last_render = frame

            # 2. Leer teclado no bloqueante con os.read sin buffer de TextIOWrapper
            r, _, _ = select.select([fd], [], [], 0.05)
            if not r:
                continue

            try:
                raw_bytes = os.read(fd, 32)
            except OSError:
                continue
            if not raw_bytes:
                continue

            seq = raw_bytes.decode("utf-8", errors="ignore")

            # Flechas de dirección ANSI
            if seq == "\x1b[A":     # Flecha Arriba (+1 fino)
                calib.adjust_active(+1)
                last_render = ""
                continue
            elif seq == "\x1b[B":   # Flecha Abajo (-1 fino)
                calib.adjust_active(-1)
                last_render = ""
                continue
            elif seq == "\x1b[C":   # Flecha Derecha (Siguiente motor)
                calib.active_motor = (calib.active_motor % 3) + 1
                last_render = ""
                continue
            elif seq == "\x1b[D":   # Flecha Izquierda (Motor anterior)
                calib.active_motor = 3 if calib.active_motor == 1 else calib.active_motor - 1
                last_render = ""
                continue

            ch = seq[0] if seq else ""

            if ch in ("q", "Q", "\x03"):
                break
            elif ch == "1":
                calib.active_motor = 1
                last_render = ""
            elif ch == "2":
                calib.active_motor = 2
                last_render = ""
            elif ch == "3":
                calib.active_motor = 3
                last_render = ""
            elif ch in ("w", "W", "+"):
                calib.adjust_active(+5 if ch in ("w", "W") else +1)
                last_render = ""
            elif ch in ("s", "S", "-"):
                calib.adjust_active(-5 if ch in ("s", "S") else -1)
                last_render = ""
            elif ch in ("r", "R"):
                calib.reset_neutral()
                last_render = ""
            elif ch in ("e", "E"):
                # Salir temporalmente de cbreak para pedir número
                termios.tcsetattr(fd, termios.TCSADRAIN, old_attr)
                sys.stdout.write("\033[?25h\n")
                sys.stdout.flush()
                try:
                    raw_val = input(f"Ingresa ángulo exacto para el motor [{calib.active_motor}]: ").strip()
                    if raw_val:
                        val = int(raw_val)
                        calib.set_active_angle(val)
                except ValueError:
                    pass
                finally:
                    tty.setcbreak(fd)
                    sys.stdout.write("\033[?25l\033[2J")
                    sys.stdout.flush()
                    last_render = ""

    finally:
        # Restaurar terminal
        termios.tcsetattr(fd, termios.TCSADRAIN, old_attr)
        sys.stdout.write("\033[?1049l\033[?25h\n")
        sys.stdout.flush()

        calib.stop()
        try:
            ser.close()
        except Exception:
            pass
        print("[SUCCESS] Motores regresados a NEUTRAL y puerto cerrado correctamente.")


if __name__ == "__main__":
    main()
