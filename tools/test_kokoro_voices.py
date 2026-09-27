#!/usr/bin/env python3
"""Herramienta interactiva para probar combinaciones y presets de voz en Kokoro TTS."""
import argparse
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

try:
    import kokoro_onnx
    import sounddevice as sd
except ImportError as e:
    print(f"[ERROR] Dependencia faltante: {e}. Asegúrate de usar el venv del proyecto.")
    sys.exit(1)

# Frase de prueba adecuada para la personalidad del robot
DEFAULT_SAMPLE_TEXT = (
    "¿Quién se atreve a perturbar mi genialidad? Si tan solo tuviera brazos, ya habría dominado el laboratorio."
)

# Catálogo de recetas predefinidas para Skull Robot con contraste acústico real
PRESETS = {
    "1": {
        "name": "dr_bones_ultragrave",
        "desc": "Ultra grave, cavernoso e imponente (Onyx 75% + Alex 25%)",
        "blend": {"am_onyx": 0.75, "em_alex": 0.25},
    },
    "2": {
        "name": "cientifico_desquiciado",
        "desc": "Ronca, áspera y enojona (Fenrir 70% + Santa 30%)",
        "blend": {"am_fenrir": 0.7, "em_santa": 0.3},
    },
    "3": {
        "name": "teatral_misterioso",
        "desc": "Cadencia británica dramática y engolada (Fable 70% + Alex 30%)",
        "blend": {"bm_fable": 0.7, "em_alex": 0.3},
    },
    "4": {
        "name": "calavera_burlon",
        "desc": "Aguda, sarcástica y ágil (Puck 70% + Alex 30%)",
        "blend": {"am_puck": 0.7, "em_alex": 0.3},
    },
    "5": {
        "name": "pure_onyx",
        "desc": "100% Onyx hablando español (lo más profundo y oscuro del motor)",
        "blend": {"am_onyx": 1.0},
    },
    "6": {
        "name": "pure_fenrir",
        "desc": "100% Fenrir hablando español (carraspeo y textura al máximo)",
        "blend": {"am_fenrir": 1.0},
    },
    "7": {
        "name": "todas_masculinas",
        "desc": "FUSIÓN TOTAL: Promedio de las 25 voces masculinas de Kokoro",
        "blend": "ALL_MALES",
    },
    "8": {
        "name": "glados_femenina",
        "desc": "Fría, sarcástica y robótica (Dora 50% + Bella 50%)",
        "blend": {"ef_dora": 0.5, "af_bella": 0.5},
    },
    "9": {
        "name": "alex_referencia",
        "desc": "Voz base original en español (Alex puro, para comparar la diferencia)",
        "blend": {"em_alex": 1.0},
    },
    "10": {
        "name": "bones_publicitario",
        "desc": "Joven maker / entusiasta publicitario (Liam 70% + Alex 30%)",
        "blend": {"am_liam": 0.7, "em_alex": 0.3},
    },
}


def get_all_male_blend(kokoro: kokoro_onnx.Kokoro) -> dict:
    """Detecta dinámicamente todas las voces masculinas del modelo."""
    males = [v for v in kokoro.get_voices() if len(v) > 2 and v[1] == "m"]
    weight = 1.0 / len(males)
    return {v: weight for v in males}


def build_voice_style(kokoro: kokoro_onnx.Kokoro, blend):
    if blend == "ALL_MALES":
        blend = get_all_male_blend(kokoro)

    combined_style = None
    for voice_name, weight in blend.items():
        clean_name = voice_name.strip()
        style = kokoro.get_voice_style(clean_name)
        if combined_style is None:
            combined_style = float(weight) * style
        else:
            combined_style += float(weight) * style
    return combined_style, blend


def play_blend(kokoro: kokoro_onnx.Kokoro, blend, text: str, speed: float = 1.0) -> None:
    style, effective_blend = build_voice_style(kokoro, blend)
    if len(effective_blend) > 4:
        print(f"[INFO] Sintetizando con fusión de {len(effective_blend)} voces masculinas...")
    else:
        print(f"[INFO] Sintetizando con blend: {effective_blend}")

    samples, sr = kokoro.create(text, voice=style, speed=speed, lang="es")
    print(f"[SUCCESS] Reproduciendo audio ({len(samples)/sr:.2f}s)...")
    sd.play(samples, sr)
    sd.wait()
    print("[SUCCESS] Fin de reproducción.\n")


def interactive_menu(kokoro: kokoro_onnx.Kokoro, text: str) -> None:
    while True:
        print("=" * 75)
        print("       CATÁLOGO DE VOCES KOKORO - SKULL ROBOT (CONTRAS-TEST)")
        print("=" * 75)
        for key, p in PRESETS.items():
            print(f" [{key}] {p['name']:<24} -> {p['desc']}")
        print(" [t] Cambiar texto de prueba")
        print(" [q] Salir")
        print("-" * 75)

        try:
            choice = input("Elige una opción para escuchar: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\n[INFO] Saliendo del explorador de voces.")
            break

        if choice in ("q", "quit", "exit"):
            print("[INFO] Saliendo del explorador de voces.")
            break
        elif choice == "t":
            try:
                new_text = input("Escribe la nueva frase: ").strip()
                if new_text:
                    text = new_text
            except (EOFError, KeyboardInterrupt):
                print()
            continue
        elif choice in PRESETS:
            preset = PRESETS[choice]
            print(f"\n>>> Probando: {preset['name']}")
            print(f">>> Frase: \"{text}\"")
            play_blend(kokoro, preset["blend"], text)
        else:
            print("[WARNING] Opción no válida.\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Probador de voces y mezclas de Kokoro TTS")
    parser.add_argument("--preset", type=str, help="Nombre del preset directo (ej: dr_bones_ultragrave)")
    parser.add_argument("--text", type=str, default=DEFAULT_SAMPLE_TEXT, help="Texto de prueba")
    parser.add_argument("--speed", type=float, default=1.0, help="Velocidad de habla (default 1.0)")
    args = parser.parse_args()

    model_p = ROOT_DIR / "models/kokoro/kokoro-v1.0.onnx"
    voices_p = ROOT_DIR / "models/kokoro/voices-v1.0.bin"

    if not model_p.exists() or not voices_p.exists():
        print(f"[ERROR] No se encontraron los modelos en {model_p}")
        return

    print("[INFO] Cargando modelo Kokoro en memoria...")
    kokoro = kokoro_onnx.Kokoro(str(model_p), str(voices_p))

    if args.preset:
        matched = None
        for p in PRESETS.values():
            if p["name"] == args.preset:
                matched = p
                break
        if matched:
            play_blend(kokoro, matched["blend"], args.text, speed=args.speed)
        else:
            print(f"[ERROR] Preset '{args.preset}' no encontrado.")
    else:
        interactive_menu(kokoro, args.text)


if __name__ == "__main__":
    main()
