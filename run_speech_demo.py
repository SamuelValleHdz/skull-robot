#!/usr/bin/env python3
"""
Demostrador Interactivo del Módulo de Habla (Brain) para Skull Robot.
Conecta: Prompt -> LM Studio (streaming) -> Buffer -> Emotion Parser -> Piper TTS (Cortana) -> Audio Playback.
"""
import asyncio
import sys
from pathlib import Path
from typing import Optional

# Asegurar que el directorio raíz esté en el PYTHONPATH
ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.common.config import load_config
from src.common.logger import setup_logger
from src.brain.speech_pipeline import SpeechPipeline


async def interactive_chat():
    logger = setup_logger("skull_demo")
    print("=" * 70)
    print("       SKULL ROBOT - DEMO INTERACTIVA DE HABLA (FASE 1)       ")
    print("=" * 70)

    config = load_config()
    pipeline = SpeechPipeline(config, logger=logger)

    print(f"[INFO] Conectando a LM Studio en: {config.llm.base_url}")
    print(f"[INFO] Modelo LLM: {config.llm.model}")
    print(f"[INFO] Motor TTS: {config.tts.engine.upper()}")
    if config.tts.engine == "kokoro":
        print(f"[INFO] Modelo Kokoro: {Path(config.tts.kokoro.model_path).name}")
        print(f"[INFO] Voz Híbrida Dr. Bones: {config.tts.kokoro.blend} (Idioma: {config.tts.kokoro.lang}, Vel: {config.tts.kokoro.speed}x)")
    elif config.tts.engine == "piper":
        print(f"[INFO] Voz Piper: {Path(config.tts.piper.model_path).name}")
        print(f"[INFO] Parámetros fonéticos:")
        print(f"       - Hablante (Speaker ID): {config.tts.piper.speaker_id}")
        print(f"       - Escala de Ruido:       {config.tts.piper.noise_scale}")
        print(f"       - Escala de Longitud:    {config.tts.piper.length_scale}")
        print(f"       - Ruido W:               {config.tts.piper.noise_w}")
    else:
        print(f"[INFO] Voz edge-tts: {config.tts.edge_tts.voice}")
    print("-" * 70)

    ok = await pipeline.initialize()
    if not ok:
        print("[ERROR] No se pudo verificar la conexión con LM Studio.")
        print("[INFO] Asegúrate de que LM Studio esté abierto y el servidor local iniciado.")
        return

    print("\n[SUCCESS] Sistema listo y en línea. Escribe lo que quieras decirle al robot.")
    print("Comandos especiales:")
    print("  'salir' o 'exit' -> Terminar la demo")
    print("-" * 70)

    loop = asyncio.get_running_loop()

    while True:
        try:
            user_input = await loop.run_in_executor(None, input, "\nTú > ")
            user_input = user_input.strip()

            if not user_input:
                continue

            if user_input.lower() in ["salir", "exit", "quit", "q"]:
                print("[INFO] Saliendo de la demo. ¡Hasta luego!")
                break

            print("\n[ROBOT PENSANDO Y HABLANDO...]")

            # Procesar en paralelo: reproducir una frase mientras se sintetiza la siguiente
            playback_task: Optional[asyncio.Task] = None
            async for chunk in pipeline.process_text_prompt(user_input, play_audio_locally=False):
                print(
                    f"  -> Frase #{chunk.sentence_index} lista | "
                    f"Emoción: [{chunk.emotion.value.upper()}] | "
                    f"Duración: {chunk.duration_ms:.0f} ms | "
                    f"Final: {chunk.is_final}"
                )
                if playback_task and not playback_task.done():
                    await playback_task
                playback_task = asyncio.create_task(pipeline.tts.play_chunk(chunk))

            if playback_task and not playback_task.done():
                await playback_task

        except (KeyboardInterrupt, EOFError):
            print("\n[INFO] Interrupción detectada. Saliendo limpiamente...")
            break
        except Exception as e:
            logger.error(f"[ERROR] Ocurrió un error inesperado: {e}", exc_info=True)


def main():
    try:
        asyncio.run(interactive_chat())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
