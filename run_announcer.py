#!/usr/bin/env python3
"""
Módulo de Perifoneo y Anuncios (TTS Directo) para Skull Robot.

Permite redactar textos publicitarios o anuncios para locución directa por
bocina, utilizando el motor y perfil configurados en config/config.yaml
sin intermediación de LLM (cero latencia, cero alucinaciones).
"""
import asyncio
import sys
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.common.config import load_config
from src.common.logger import setup_logger
from src.brain.tts_engine import TTSEngine
from src.brain.sentence_buffer import SentenceBuffer
from src.controller.skull_controller import SkullRobotController

SAMPLE_PROMO = (
    "¡Hola a todos! ¿Tienes una idea genial en mente? ¡En Capa 101 la hacemos realidad! "
    "Somos tu laboratorio de impresión 3D favorito. Desde prototipos y refacciones hasta "
    "figuras coleccionables y regalos personalizados, todo con la mejor calidad capa por capa. "
    "¡Pasa a visitarnos y dale vida a tus proyectos hoy mismo!"
)


async def speak_text(text: str, tts: TTSEngine, controller: SkullRobotController, logger) -> None:
    """Divide el texto en oraciones y las sintetiza con pipelining para flujo continuo."""
    buffer = SentenceBuffer()
    sentences = buffer.feed(text) + buffer.flush()

    if not sentences:
        print("[WARNING] Texto vacío o no válido.")
        return

    print(f"\n[ROBOT LOCUTOR ({len(sentences)} oraciones)...]")
    playback_task: Optional[asyncio.Task] = None

    for sent in sentences:
        print(f"  -> Hablando: \"{sent.text}\"")
        # Sintetizar la siguiente oración mientras la anterior suena en la bocina
        chunk = await tts.synthesize(sent)
        if chunk:
            if playback_task and not playback_task.done():
                await playback_task
            playback_task = asyncio.create_task(controller.play_audio_and_move(chunk))

    if playback_task and not playback_task.done():
        await playback_task

    print("[SUCCESS] Fin del anuncio.\n")


async def announcer_loop(initial_text: Optional[str] = None) -> None:
    logger = setup_logger("skull_announcer")
    config = load_config()

    print("=" * 70)
    print("      SKULL ROBOT - MODO PERIFONEO Y PUBLICIDAD (CAPA 101)      ")
    print("=" * 70)
    print(f"[INFO] Motor TTS activo : {config.tts.engine.upper()}")
    if config.tts.engine == "kokoro":
        print(f"[INFO] Blend activo     : {config.tts.kokoro.blend}")
        print(f"[INFO] Velocidad base   : {config.tts.kokoro.speed}x")
    elif config.tts.engine == "piper":
        print(f"[INFO] Modelo Piper     : {Path(config.tts.piper.model_path).name}")
    else:
        print(f"[INFO] Voz edge-tts     : {config.tts.edge_tts.voice}")
    print(f"[INFO] Servos Transport : {config.servos.transport.upper()}")
    print("-" * 70)

    tts = TTSEngine(config.tts, config.audio, logger=logger)
    controller = SkullRobotController(config, logger=logger)
    await controller.initialize()

    # Si se pasó un texto directo como argumento al ejecutar
    if initial_text:
        await speak_text(initial_text, tts, controller, logger)
        await controller.shutdown()
        return

    print("[SUCCESS] Sistema listo. Escribe el texto que quieres que diga el robot.")
    print("Comandos rápidos:")
    print("  Presiona [ENTER] vacío -> Reproduce el anuncio promocional de Capa 101")
    print("  'salir' o 'exit'       -> Terminar el programa")
    print("-" * 70)

    loop = asyncio.get_running_loop()

    while True:
        try:
            user_input = await loop.run_in_executor(None, input, "Texto a vocear > ")
            user_input = user_input.strip()

            if user_input.lower() in ["salir", "exit", "quit", "q"]:
                print("[INFO] Cerrando modo perifoneo. ¡Hasta luego!")
                break

            text_to_speak = user_input if user_input else SAMPLE_PROMO
            await speak_text(text_to_speak, tts, controller, logger)

        except (KeyboardInterrupt, EOFError):
            print("\n[INFO] Interrupción detectada. Saliendo limpiamente...")
            break
        except Exception as e:
            logger.error(f"[ERROR] Error durante la locución: {e}", exc_info=True)
        finally:
            pass
    await controller.shutdown()


def main():
    initial_text = " ".join(sys.argv[1:]).strip() if len(sys.argv) > 1 else None
    try:
        asyncio.run(announcer_loop(initial_text))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
