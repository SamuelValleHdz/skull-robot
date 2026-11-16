# Tareas Inmediatas (Tasks) - Skull Robot

## Estado: Fases 1-3 + Modo Canto Híbrido Completadas

- [x] Crear estructura base de `.agents/` (`AGENTS.md`, `ARCHITECTURE.md`, `ROADMAP.md`, `TASKS.md`).
- [x] Crear entorno virtual con Python 3.11 (`venv`) e instalar dependencias base.
- [x] Configurar LM Studio local con streaming y memoria conversacional en ventana corrediza.
- [x] Implementar módulo de escucha STT offline con `faster-whisper` (`stt_engine.py` y `mic_listener.py`).
- [x] Demostradores interactivos funcionales: `run_speech_demo.py`, `run_stt_demo.py`, `run_voice_chat.py` y `run_sing_monitor.py`.
- [x] Arquitectura de TTS modularizada con Strategy Pattern (`src/brain/tts/`): Kokoro, Piper, Edge-TTS.
- [x] Módulo `controller` completo (`src/controller/`):
  - [x] Cálculo de RMS en ventanas de 40 ms con suavizado exponencial y compuerta de ruido (`RMSLipSync`).
  - [x] Mapeo de volumen RMS escalado al rango físico real de mandíbula (`50° - 80°`, neutral `50°`).
  - [x] Filtro anti-temblor (*deadband* y compuerta de despegue) para microservos `SF006C`.
  - [x] Mapeo de emociones por frase a cejas (CI / CD) sincronizado con el firmware C++ del ESP32.
  - [x] Capa de transporte desacoplada (`BaseTransport`) con `SerialTransport`, `MockTransport` y `MqttTransport`.
  - [x] Detección inteligente de puerto serial (`/dev/ttyUSB*`, `/dev/ttyACM*`) y fallback en caliente a Mock.
- [x] Firmware ESP32 (`esp32_firmware/`) con interpolación suave a 50 Hz, *failsafe* de 2 s y soporte dual Serial + Wi-Fi/MQTT.
- [x] Modo Canto Híbrido (`sing_engine.py`, `lyrics_sync.py`): letras LRC en RAM vía LRCLIB + fallback DSP (Mid/Side + Silero-VAD + groove de cejas).
- [x] Pruebas unitarias pasando con `pytest tests/`.

## Próximos Pasos (Pendientes)

- [ ] Enlazar videos de muestra (Español: Conversación + *This Is Halloween* + *Gangnam Style*) en `README.md`.
- [ ] Soporte multi-idioma: perfil de configuración en inglés (`stt.language: "en"`, `tts.kokoro.lang`, `system_prompt` en inglés).
- [ ] Hardware reservado en `esp32_firmware/include/Config.h`: activar servo de cuello (`GPIO 22`) y LEDs en ojos (`GPIO 23`).
