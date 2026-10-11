#!/usr/bin/env python3
"""
Herramienta interactiva de diagnóstico, calibración y prueba de micrófono y Whisper para Dr. Bones.
Permite:
1. Listar y seleccionar dispositivos de entrada de audio (ALSA, PipeWire, Pulse).
2. Monitorear el volumen RMS en tiempo real con VU-meter y calibrar el umbral de energía.
3. Grabar y reproducir (loopback) 3 segundos para validar calidad acústica.
4. Probar la captura completa de oraciones con transcripción offline en faster-whisper.
5. Guardar el dispositivo y umbral calibrado directamente en config/config.yaml.
"""
import asyncio
import os
import re
import sys
import time
from pathlib import Path
from typing import List, Optional, Tuple
import numpy as np

# Configurar ROOT_DIR para importar módulos del proyecto
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    import sounddevice as sd
except ImportError:
    print("[ERROR] 'sounddevice' no está instalado. Ejecuta con: ./venv/bin/python tools/test_mic.py")
    sys.exit(1)

from src.common.config import load_config, AppConfig
from src.common.logger import setup_logger
from src.brain.mic_listener import MicListener
from src.brain.stt_engine import STTEngine

# Códigos ANSI para colores de consola
RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
CYAN = "\033[36m"
B_GREEN = "\033[1;32m"
B_YELLOW = "\033[1;33m"
B_RED = "\033[1;31m"
B_CYAN = "\033[1;36m"
B_WHITE = "\033[1;37m"


def get_input_devices() -> List[Tuple[int, str, dict]]:
    """Obtiene la lista de dispositivos que soportan entrada de audio."""
    devices = sd.query_devices()
    inputs = []
    for idx, dev in enumerate(devices):
        if dev.get("max_input_channels", 0) > 0:
            inputs.append((idx, dev["name"], dev))
    return inputs


def draw_bar(val: float, max_val: float, threshold: float, width: int = 40) -> str:
    """Genera una barra ASCII coloreada con indicador del umbral."""
    norm_val = min(1.0, max(0.0, val / max_val))
    norm_thresh = min(1.0, max(0.0, threshold / max_val))

    filled = int(round(norm_val * width))
    thresh_pos = int(round(norm_thresh * width))

    bar_chars = []
    for i in range(width):
        if i == thresh_pos:
            char = "|"
        elif i < filled:
            char = "█"
        else:
            char = " "
        bar_chars.append(char)

    bar_str = "".join(bar_chars)
    if val >= threshold:
        return f"{B_GREEN}[{bar_str}]{RESET} {B_GREEN}¡VOZ DETECTADA!{RESET}"
    else:
        return f"{DIM}[{bar_str}]{RESET} {DIM}Silencio/Ruido{RESET}"


def save_mic_to_yaml(config_path: Path, device_name: Optional[str], threshold: float) -> bool:
    """Actualiza mic.input_device y mic.energy_threshold preservando comentarios en config.yaml."""
    if not config_path.is_file():
        return False

    with open(config_path, "r", encoding="utf-8") as f:
        content = f.read()

    dev_str = f'"{device_name}"' if device_name else "null"
    content = re.sub(
        r"(input_device:\s*)([^\n#]+)",
        rf"\g<1>{dev_str} ",
        content
    )
    content = re.sub(
        r"(energy_threshold:\s*)([0-9\.]+)",
        rf"\g<1>{threshold:.4f}",
        content
    )

    with open(config_path, "w", encoding="utf-8") as f:
        f.write(content)

    return True


class MicTester:
    def __init__(self):
        self.config_path = ROOT_DIR / "config" / "config.yaml"
        self.app_config: AppConfig = load_config(str(self.config_path))
        self.logger = setup_logger("tools.test_mic")

        self.input_devices = get_input_devices()
        self.selected_device_idx: Optional[int] = None
        self.selected_device_name: Optional[str] = self.app_config.mic.input_device
        self.threshold: float = self.app_config.mic.energy_threshold
        self.sample_rate: int = self.app_config.mic.sample_rate

        self._resolve_initial_device()
        self._stt_engine: Optional[STTEngine] = None

    def _resolve_initial_device(self) -> None:
        """Determina el dispositivo inicial según config o default del sistema."""
        if self.selected_device_name:
            for idx, name, _ in self.input_devices:
                if self.selected_device_name.lower() in name.lower():
                    self.selected_device_idx = idx
                    return

        # Fallback al default de sounddevice
        try:
            default_in = sd.default.device[0]
            if default_in is not None and default_in >= 0:
                self.selected_device_idx = default_in
                for idx, name, _ in self.input_devices:
                    if idx == default_in:
                        self.selected_device_name = name
                        return
        except Exception:
            pass

        if self.input_devices:
            self.selected_device_idx = self.input_devices[0][0]
            self.selected_device_name = self.input_devices[0][1]

    def get_stt_engine(self) -> STTEngine:
        """Carga perezosa del modelo Whisper para no retrasar el inicio de la herramienta."""
        if self._stt_engine is None:
            print(f"\n{CYAN}[INFO] Cargando modelo Whisper '{self.app_config.stt.model_size}' en memoria...{RESET}")
            self._stt_engine = STTEngine(self.app_config.stt, logger=self.logger)
        return self._stt_engine

    def print_header(self) -> None:
        print("\033[H\033[J", end="")
        print(f"{B_CYAN}╔════════════════════════════════════════════════════════════════════════════╗{RESET}")
        print(f"{B_CYAN}║     CALIBRADOR Y DIAGNÓSTICO DE MICRÓFONO + WHISPER — DR. BONES            ║{RESET}")
        print(f"{B_CYAN}╚════════════════════════════════════════════════════════════════════════════╝{RESET}")
        dev_display = f"[{self.selected_device_idx}] {self.selected_device_name}" if self.selected_device_name else "Por defecto del sistema"
        print(f" Micrófono Activo : {B_WHITE}{dev_display}{RESET}")
        print(f" Tasa Muestreo    : {B_WHITE}{self.sample_rate} Hz{RESET} (Nativo Whisper)")
        print(f" Umbral RMS VAD   : {B_YELLOW}{self.threshold:.4f}{RESET} (Marcador '|')")
        print(f"{DIM}────────────────────────────────────────────────────────────────────────────{RESET}")

    def menu_select_device(self) -> None:
        """Muestra lista de dispositivos y permite elegir uno."""
        self.print_header()
        print(f"\n{BOLD}Dispositivos de Entrada Detectados:{RESET}\n")

        for i, (idx, name, dev) in enumerate(self.input_devices, 1):
            mark = f"{B_GREEN}* (ACTIVO){RESET}" if idx == self.selected_device_idx else ""
            chans = dev.get("max_input_channels", 1)
            sr = int(dev.get("default_samplerate", 44100))
            print(f"  {B_WHITE}[{i}]{RESET} ID:{idx:<2} | {name:<42} | {chans}ch {sr}Hz {mark}")

        print(f"\n  {B_WHITE}[0]{RESET} Predeterminado del sistema (PipeWire / PulseAudio)")
        print(f"  {B_WHITE}[C]{RESET} Cancelar / Volver")

        choice = input(f"\n{BOLD}Selecciona una opción:{RESET} ").strip().lower()
        if choice == "0":
            self.selected_device_idx = None
            self.selected_device_name = None
            print(f"{B_GREEN}[OK] Seleccionado predeterminado del sistema.{RESET}")
            time.sleep(1)
        elif choice.isdigit():
            num = int(choice)
            if 1 <= num <= len(self.input_devices):
                idx, name, _ = self.input_devices[num - 1]
                self.selected_device_idx = idx
                self.selected_device_name = name
                print(f"{B_GREEN}[OK] Dispositivo seleccionado: {name}{RESET}")
                time.sleep(1)

    def run_live_vu_meter(self) -> None:
        """Monitor continuo de volumen en tiempo real para calibrar el umbral."""
        self.print_header()
        print(f"\n{BOLD}MONITOR DE NIVEL EN TIEMPO REAL (VU-METER):{RESET}")
        print(f"{DIM}Habla normalmente para ver la energía. En silencio no debe pasar del marcador '|'.{RESET}")
        print(f"{DIM}Presiona Ctrl+C para volver al menú.{RESET}\n")

        block_size = int(self.sample_rate * 0.05)  # 50 ms
        peak_rms = 0.0
        decay = 0.95

        def callback(indata, frames, time_info, status):
            nonlocal peak_rms
            chunk = indata[:, 0] if indata.ndim > 1 else indata
            rms = float(np.sqrt(np.mean(chunk**2))) if len(chunk) > 0 else 0.0
            peak_rms = max(rms, peak_rms * decay)

            bar = draw_bar(rms, 0.060, self.threshold, width=35)
            sys.stdout.write(
                f"\r RMS: {rms:.4f} | Pico: {peak_rms:.4f}  {bar}    "
            )
            sys.stdout.flush()

        try:
            with sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                blocksize=block_size,
                device=self.selected_device_idx,
                callback=callback,
            ):
                while True:
                    time.sleep(0.05)
        except KeyboardInterrupt:
            print(f"\n\n{B_YELLOW}[INFO] Monitor detenido.{RESET}")
            time.sleep(0.5)
        except Exception as e:
            print(f"\n\n{B_RED}[ERROR] Error al abrir el stream de audio: {e}{RESET}")
            time.sleep(2)

    def run_loopback_test(self) -> None:
        """Graba 3 segundos y los reproduce inmediatamente."""
        self.print_header()
        duration = 3.0
        print(f"\n{BOLD}PRUEBA DE LOOPBACK (3 SEGUNDOS):{RESET}\n")
        print(f"{YELLOW}Prepárate para hablar... Iniciando en 1 segundo...{RESET}")
        time.sleep(1.0)

        print(f"{B_RED}● GRABANDO ({duration:.0f}s)... ¡HABLA AHORA!{RESET}")
        try:
            recording = sd.rec(
                int(duration * self.sample_rate),
                samplerate=self.sample_rate,
                channels=1,
                dtype="float32",
                device=self.selected_device_idx,
            )
            sd.wait()
            print(f"{B_GREEN}✓ Grabación completada.{RESET}")

            max_amp = float(np.max(np.abs(recording)))
            rms = float(np.sqrt(np.mean(recording**2)))
            print(f"  Amplitud Pico : {max_amp:.4f}")
            print(f"  Volumen RMS   : {rms:.4f}")

            if max_amp < 0.005:
                print(f"\n{B_RED}[WARNING] El audio está casi mudo o en silencio total.{RESET}")
                print(f"{DIM}Verifica que el micrófono no esté en 'Mute' en alsamixer/pavucontrol.{RESET}")
            else:
                print(f"{B_GREEN}[INFO] Audio capturado con señal válida.{RESET}")

            print(f"\n{B_CYAN}► REPRODUCIENDO POR BOCINAS... Escucha la calidad.{RESET}")
            sd.play(recording, samplerate=self.sample_rate)
            sd.wait()
            print(f"{B_GREEN}✓ Reproducción finalizada.{RESET}")

        except Exception as e:
            print(f"\n{B_RED}[ERROR] Falló la prueba de grabación/reproducción: {e}{RESET}")

        input(f"\n{DIM}Presiona ENTER para continuar...{RESET}")

    def run_whisper_test(self) -> None:
        """Ejecuta el pipeline completo de MicListener + faster-whisper en vivo."""
        self.print_header()
        stt = self.get_stt_engine()

        print(f"\n{BOLD}PRUEBA DE RECONOCIMIENTO CON WHISPER:{RESET}")
        print(f"{DIM}Simula exactamente la experiencia de run_voice_chat.py.{RESET}")
        print(f"{DIM}Habla una oración completa y haz una pausa natural ({self.app_config.mic.silence_duration_s}s).{RESET}\n")

        # Configuración temporal para el test
        test_mic_cfg = self.app_config.mic
        test_mic_cfg.input_device = self.selected_device_name
        test_mic_cfg.energy_threshold = self.threshold

        listener = MicListener(test_mic_cfg, logger=self.logger)

        async def _test_flow():
            await listener.start()
            print(f"{B_GREEN}[ESCUCHANDO...] Habla ahora...{RESET}")
            t_start = time.time()

            audio = await listener.listen_sentence()
            await listener.stop()

            if audio is None or len(audio) == 0:
                print(f"\n{B_RED}[WARNING] No se capturó ninguna frase o fue demasiado corta (<350ms).{RESET}")
                return

            dur = len(audio) / self.sample_rate
            rms = float(np.sqrt(np.mean(audio**2)))
            print(f"\n{B_CYAN}[AUDIO CAPTURADO]{RESET} {dur:.2f}s | RMS: {rms:.4f} | Muestras: {len(audio)}")
            print(f"{YELLOW}[TRANSCRIBIENDO CON WHISPER...]{RESET}")

            t0 = time.time()
            text = await stt.transcribe(audio)
            elapsed = time.time() - t0

            if text:
                print(f"\n{B_GREEN}╔════════════════════════════════════════════════════════════════════════════╗{RESET}")
                print(f"{B_GREEN}║ RESULTADO WHISPER ({elapsed:.2f}s):                                            ║{RESET}")
                print(f"{B_GREEN}╚════════════════════════════════════════════════════════════════════════════╝{RESET}")
                print(f" {B_WHITE}\"{text}\"{RESET}\n")
            else:
                print(f"\n{B_YELLOW}[INFO] Whisper no reconoció palabras claras o descartó el audio.{RESET}")
                print(f"{DIM}Prueba a hablar más cerca o verificar si hay mucho eco.{RESET}\n")

        try:
            asyncio.run(_test_flow())
        except KeyboardInterrupt:
            print(f"\n{B_YELLOW}[INFO] Prueba cancelada por el usuario.{RESET}")
        except Exception as e:
            print(f"\n{B_RED}[ERROR] Error en prueba Whisper: {e}{RESET}")

        input(f"{DIM}Presiona ENTER para continuar...{RESET}")

    def adjust_threshold_interactive(self) -> None:
        """Ajuste rápido de umbral con confirmación numérica."""
        print(f"\nUmbral actual: {B_YELLOW}{self.threshold:.4f}{RESET}")
        val = input(f"Ingresa nuevo umbral (ej. 0.008 a 0.030) o Enter para mantener: ").strip()
        if val:
            try:
                new_t = float(val)
                if 0.0001 <= new_t <= 0.5:
                    self.threshold = new_t
                    print(f"{B_GREEN}[OK] Umbral ajustado a {self.threshold:.4f}{RESET}")
                    time.sleep(1)
                else:
                    print(f"{B_RED}[ERROR] Valor fuera de rango seguro.{RESET}")
                    time.sleep(1)
            except ValueError:
                print(f"{B_RED}[ERROR] Número inválido.{RESET}")
                time.sleep(1)

    def save_settings(self) -> None:
        """Guarda la calibración en config/config.yaml."""
        ok = save_mic_to_yaml(self.config_path, self.selected_device_name, self.threshold)
        if ok:
            print(f"\n{B_GREEN}[SUCCESS] ¡Configuración guardada exitosamente en config/config.yaml!{RESET}")
            print(f"  mic.input_device     : {self.selected_device_name or 'null'}")
            print(f"  mic.energy_threshold : {self.threshold:.4f}")
        else:
            print(f"\n{B_RED}[ERROR] No se pudo guardar la configuración en {self.config_path}{RESET}")
        time.sleep(2)

    def main_loop(self) -> None:
        """Bucle principal de la interfaz interactiva."""
        while True:
            self.print_header()
            print(f"{BOLD}ACCIONES DISPONIBLES:{RESET}\n")
            print(f"  {B_WHITE}[1]{RESET} Monitor VU-Meter en Vivo {DIM}(calibrar umbral y ver niveles){RESET}")
            print(f"  {B_WHITE}[2]{RESET} Prueba de Loopback {DIM}(grabar 3s y escuchar por bocinas){RESET}")
            print(f"  {B_WHITE}[3]{RESET} Prueba de Transcripción con Whisper {DIM}(hablar y ver texto en vivo){RESET}")
            print(f"  {B_WHITE}[4]{RESET} Seleccionar Dispositivo de Entrada {DIM}(cambiar micrófono){RESET}")
            print(f"  {B_WHITE}[5]{RESET} Modificar Umbral de Energía Manualmente {DIM}(actual: {self.threshold:.4f}){RESET}")
            print(f"  {B_GREEN}[G]{RESET} {B_GREEN}GUARDAR EN CONFIG.YAML{RESET} {DIM}(persiste dispositivo y umbral){RESET}")
            print(f"  {B_RED}[Q]{RESET} Salir\n")

            choice = input(f"{BOLD}Selecciona una opción [1-5, G, Q]:{RESET} ").strip().lower()

            if choice == "1":
                self.run_live_vu_meter()
            elif choice == "2":
                self.run_loopback_test()
            elif choice == "3":
                self.run_whisper_test()
            elif choice == "4":
                self.menu_select_device()
            elif choice == "5":
                self.adjust_threshold_interactive()
            elif choice in ("g", "guardar"):
                self.save_settings()
            elif choice in ("q", "salir", "exit"):
                print(f"\n{B_CYAN}[INFO] Saliendo del probador de micrófono. ¡Hasta luego!{RESET}\n")
                break


def main():
    tester = MicTester()
    try:
        tester.main_loop()
    except KeyboardInterrupt:
        print(f"\n\n{B_CYAN}[INFO] Programa interrumpido.{RESET}\n")


if __name__ == "__main__":
    main()
