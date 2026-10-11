#!/usr/bin/env python3
"""
sing_monitor.py: Modo Canto directo para Skull Robot (Karaoke / DSP PipeWire).
Permite ejecutar el monitor de canto de manera independiente.
"""
import argparse
import asyncio
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.common.config import load_config
from src.controller.sing_engine import SingEngine
from src.tui.terminal import RawTerminal
from src.tui.views.sing_view import render_sing_lines
from src.tui.layout import GlobalLayout


async def main_async(enable_bench: bool = True) -> None:
    config = load_config("config/config.yaml")
    latest_telemetry = None
    last_frame = ""


    def on_telem(t):
        nonlocal latest_telemetry
        latest_telemetry = t

    engine = SingEngine(config=config, enable_bench=enable_bench, on_telemetry=on_telem)
    task = asyncio.create_task(engine.run())

    with RawTerminal() as term:
        sys.stdout.write("\033[?1049h\033[H")
        sys.stdout.flush()

        try:
            while not task.done():
                key = term.get_key()
                if key:
                    if key in ("q", "Q", "\x03"):
                        engine.stop()
                        break
                    elif key in ("d", "D", "\t"):
                        engine.cycle_device()
                    elif key in ("b", "B"):
                        engine.toggle_bench()
                    elif key == "V":
                        engine.adjust_voice_threshold(0.0005)
                    elif key == "v":
                        engine.adjust_voice_threshold(-0.0005)
                    elif key == "A":
                        engine.adjust_vad_threshold(0.05)
                    elif key == "a":
                        engine.adjust_vad_threshold(-0.05)
                    elif key == "C":
                        engine.adjust_side_cancel(0.05)
                    elif key == "c":
                        engine.adjust_side_cancel(-0.05)
                    elif key == "S":
                        engine.adjust_mouth_curve(0.05)
                    elif key == "s":
                        engine.adjust_mouth_curve(-0.05)
                    elif key == "M":
                        engine.adjust_vibrato_depth(0.02)
                    elif key == "m":
                        engine.adjust_vibrato_depth(-0.02)

                if latest_telemetry:
                    center_lines = render_sing_lines(latest_telemetry)
                    frame = GlobalLayout.render(
                        active_view_idx=2,
                        view_title="Modo Canto (DSP/LRC)",
                        hw_status=latest_telemetry.hw_status,
                        active_voice_name="Modo Canto",
                        center_lines=center_lines,
                        custom_footer=" Controles: [D] Salida Audio | [B] Bench | [V/A/C/S/M] Ajustes | [Q] Salir",
                    )
                    if frame != last_frame:
                        sys.stdout.write(frame)
                        sys.stdout.flush()
                        last_frame = frame

                await asyncio.sleep(0.10)


        finally:
            engine.stop()
            if not task.done():
                await task
            sys.stdout.write("\033[?1049l\033[?25h\n")
            sys.stdout.flush()

    diff = engine.get_calibration_diff()
    if diff:
        print("\n[INFO] Parámetros modificados en la sesión:")
        for k, (init, fin) in diff.items():
            print(f"  - {k}: {fin:.4f} (inicial: {init:.4f})")
        try:
            ans = input("\n¿Deseas guardar estos cambios en config/config.yaml? [s/N]: ").strip().lower()
            if ans in ("s", "si", "y", "yes"):
                if engine.save_calibration():
                    print("[SUCCESS] Guardado en config/config.yaml.")
        except (EOFError, KeyboardInterrupt):
            pass


def main():
    parser = argparse.ArgumentParser(description="Skull Robot - Modo Canto Directo")
    parser.add_argument("--no-bench", action="store_true", help="Desactivar registro de benchmark")
    args = parser.parse_args()

    try:
        asyncio.run(main_async(enable_bench=not args.no_bench))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
