#!/usr/bin/env python3
"""
Conversación de Voz de Punta a Punta para Skull Robot (Dr. Bones).

Flujo completo:
  Micrófono --> faster-whisper (STT) --> LM Studio (LLM) --> Kokoro TTS --> Bocinas

Dependencias en ejecución:
  - LM Studio corriendo en http://localhost:1234 con un modelo conversacional cargado.
  - Micrófono y bocina accesibles por PipeWire/ALSA.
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
from src.brain.stt_engine import STTEngine
from src.brain.mic_listener import MicListener
from src.brain.speech_pipeline import SpeechPipeline
from src.controller.skull_controller import SkullRobotController

# Palabras que disparan el cierre limpio del bucle
EXIT_WORDS = {"salir", "exit", "adiós", "adios", "bye", "quit", "q"}
RESET_WORDS = {"olvida todo", "reiniciar", "reinicia", "olvídalo", "olvidalo", "nueva charla"}


async def voice_chat_loop() -> None:
    logger = setup_logger("skull_voice_chat")

    print("=" * 70)
    print("      SKULL ROBOT - CONVERSACIÓN DE VOZ (DR. BONES)              ")
    print("=" * 70)

    config = load_config()

    # --- Verificación rápida de configuración de salida ---
    print(f"[INFO] Motor TTS         : {config.tts.engine.upper()}")
    print(f"[INFO] Modelo STT        : Whisper '{config.stt.model_size}' ({config.stt.device})")
    print(f"[INFO] LM Studio URL     : {config.llm.base_url}")
    print(f"[INFO] Modelo LLM        : {config.llm.model}")
    print(f"[INFO] Servos Transport  : {config.servos.transport.upper()}")
    print(f"[INFO] Umbral de voz RMS : {config.mic.energy_threshold}")
    print(f"[INFO] Ventana de silencio: {config.mic.silence_duration_s}s")
    print("-" * 70)

    # --- Cargar componentes ---
    print("[INFO] Cargando modelos en memoria (Whisper + TTS + Controller)... espera un momento.")
    stt = STTEngine(config.stt, logger=logger)
    mic = MicListener(config.mic, logger=logger)
    pipeline = SpeechPipeline(config, logger=logger)
    controller = SkullRobotController(config, logger=logger)

    await controller.initialize()

    # --- Verificar LM Studio ---
    print("[INFO] Verificando conexión con LM Studio...")
    ok = await pipeline.initialize()
    if not ok:
        print("[ERROR] No se pudo comunicar con LM Studio.")
        print("[INFO]  1. Abre LM Studio.")
        print("[INFO]  2. Carga un modelo conversacional (ej. llama-3.2-3b-instruct).")
        print("[INFO]  3. Ve a 'Local Server' y presiona 'Start Server' (puerto 1234).")
        return

    # --- Iniciar captura de micrófono ---
    await mic.start()

    print("\n[SUCCESS] Sistema listo. Habla por el micrófono cuando quieras.")
    print(f"[TIP] Di {' / '.join(repr(w) for w in EXIT_WORDS)} o presiona Ctrl+C para salir.")
    print("-" * 70)

    try:
        while True:
            # --- Fase 1: Escuchar ---
            print("\n[ESCUCHANDO...] Habla cuando quieras.")
            audio = await mic.listen_sentence()

            if audio is None or len(audio) == 0:
                logger.debug("[DEBUG] Audio vacío o ruido de fondo descartado.")
                continue

            # Pausar la captura de inmediato: evita capturar audio mientras Whisper y el LLM procesan
            mic.pause_listening()

            try:
                duration_s = len(audio) / config.mic.sample_rate
                print(f"[PROCESANDO...] Audio capturado ({duration_s:.2f}s). Transcribiendo...")

                # --- Fase 2: Transcribir (STT) ---
                user_text = await stt.transcribe(audio)

                if not user_text or not user_text.strip():
                    print("[INFO] No se reconoció texto claro. Volviendo a escuchar.")
                    continue

                print(f"\n>>> TÚ: \"{user_text}\"")

                # Comprobar comando de salida o reinicio de memoria
                cleaned_input = user_text.strip().lower().rstrip(".,!?")
                if cleaned_input in EXIT_WORDS:
                    print("[INFO] Comando de salida detectado. Cerrando sesión...")
                    break
                if cleaned_input in RESET_WORDS:
                    pipeline.reset_history()
                    print("[SUCCESS] Memoria reiniciada. Empezando conversación desde cero.\n")
                    continue

                # --- Fase 3: Generar respuesta LLM + TTS + Reproducir ---
                print("\n[ROBOT PENSANDO Y HABLANDO...]")

                playback_task: Optional[asyncio.Task] = None

                async for chunk in pipeline.process_text_prompt(user_text, play_audio_locally=False):
                    print(
                        f"  -> Frase #{chunk.sentence_index} | "
                        f"Emoción: [{chunk.emotion.value.upper()}] | "
                        f"{chunk.duration_ms:.0f} ms"
                    )
                    # Esperar a que la frase anterior termine de reproducirse
                    # (ya que la siguiente ya está sintetizada y lista en memoria)
                    if playback_task and not playback_task.done():
                        await playback_task

                    # Lanzar reproducción de esta frase en background mientras el
                    # pipeline ya empieza a sintetizar la siguiente de fondo
                    playback_task = asyncio.create_task(
                        controller.play_audio_and_move(chunk)
                    )

                # Esperar a que la última frase termine
                if playback_task and not playback_task.done():
                    await playback_task

            finally:
                # Pequeña pausa de cola para disipar cualquier eco remanente en la habitación
                await asyncio.sleep(0.2)
                # Reactivar captura purgando cualquier audio residual
                mic.resume_listening()

    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\n\n[INFO] Interrupción detectada. Cerrando limpiamente...")
    except Exception as e:
        logger.error(f"[ERROR] Error inesperado en el bucle principal: {e}", exc_info=True)
    finally:
        await controller.shutdown()
        await mic.stop()
        print("[SUCCESS] Recursos liberados. Sesión de voz finalizada.\n")


def main() -> None:
    try:
        asyncio.run(voice_chat_loop())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
