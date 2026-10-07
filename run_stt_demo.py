#!/usr/bin/env python3
"""
Demostrador Interactivo de Reconocimiento de Voz (STT) para Dr. Bones.
Captura audio desde el micrófono, detecta el fin de oración y transcribe con faster-whisper.
"""
import asyncio
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.common.config import load_config
from src.common.logger import setup_logger
from src.brain.stt_engine import STTEngine
from src.brain.mic_listener import MicListener


async def main_async() -> None:
    logger = setup_logger("skull_stt_demo")
    print("=" * 70)
    print("      DR. BONES - DEMO INTERACTIVA DE ESCUCHA (STT OFFLINE)       ")
    print("=" * 70)

    config = load_config()
    print(f"[INFO] Motor STT: faster-whisper")
    print(f"[INFO] Modelo Whisper: '{config.stt.model_size}' (device={config.stt.device}, compute={config.stt.compute_type})")
    print(f"[INFO] Frecuencia de muestreo: {config.mic.sample_rate} Hz")
    print(f"[INFO] Umbral de volumen (RMS): {config.mic.energy_threshold}")
    print(f"[INFO] Ventana de silencio: {config.mic.silence_duration_s} s")
    print("-" * 70)

    print("[INFO] Cargando modelo Whisper en memoria RAM...")
    stt = STTEngine(config.stt, logger=logger)
    mic = MicListener(config.mic, logger=logger)

    await mic.start()

    print("\n[SUCCESS] Dr. Bones está escuchando. Habla por tu micrófono.")
    print("[TIP] Cuando termines una frase y hagas una pequeña pausa, verás la transcripción.")
    print("[TIP] Di 'salir' o presiona Ctrl+C para terminar.\n")
    print("-" * 70)

    try:
        while True:
            print("\n[ESCUCHANDO...] (esperando que hables)")
            audio = await mic.listen_sentence()

            if audio is None or len(audio) == 0:
                continue

            mic.pause_listening()
            try:
                duration = len(audio) / config.mic.sample_rate
                print(f"[PROCESANDO...] Audio recibido ({duration:.2f}s). Transcribiendo con Whisper...")

                t0 = time.time()
                text = await stt.transcribe(audio)
                elapsed = time.time() - t0

                if text:
                    print(f"\n>>> TÚ DIJISTE ({elapsed:.2f}s): \"{text}\"")
                    if text.lower().strip() in ["salir", "exit", "adiós", "adios"]:
                        print("\n[INFO] Comando de salida detectado. Cerrando demo.")
                        break
                else:
                    print("[INFO] No se reconoció texto claro en el audio capturado.")
            finally:
                mic.resume_listening()

    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\n\n[INFO] Deteniendo escucha...")
    finally:
        await mic.stop()
        print("[SUCCESS] Micrófono liberado. Demo finalizada.\n")


def main() -> None:
    try:
        asyncio.run(main_async())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
