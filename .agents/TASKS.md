# Tareas Inmediatas (Tasks) - Skull Robot

## Estado: Fase 1 y Fase 2 Completadas

- [x] Crear estructura base de `.agents/` (AGENTS.md, ARCHITECTURE.md, ROADMAP.md, TASKS.md)
- [x] Crear entorno virtual con Python 3.11 (`venv`) e instalar dependencias base
- [x] Configurar LM Studio local en `http://localhost:1234/v1` con streaming
- [x] Implementar módulo de escucha STT offline con `faster-whisper` (`stt_engine.py` y `mic_listener.py`)
- [x] Demostradores interactivos funcionales: `run_speech_demo.py`, `run_stt_demo.py` y `run_voice_chat.py`
- [x] Arquitectura de TTS modularizada con Strategy Pattern (`src/brain/tts/`): Kokoro, Piper, Edge-TTS
- [x] Módulo `controller` completo (`src/controller/`):
  - [x] Cálculo de RMS en ventanas de 40 ms con suavizado exponencial y compuerta de ruido (`RMSLipSync`).
  - [x] Mapeo de volumen RMS a apertura de boca (0-60°).
  - [x] Mapeo de emociones a cejas (CI / CD) idéntico al firmware C++ del ESP32.
  - [x] Capa de transporte desacoplada (`BaseTransport`) con `SerialTransport`, `MockTransport` y `MqttTransport`.
  - [x] Detección inteligente de puerto serial (`/dev/ttyUSB*`, `/dev/ttyACM*`) y fallback en caliente a Mock.
  - [x] Compensación de retardo Bluetooth (`bt_delay_ms`) y regreso automático a neutral.
  - [x] Integración en `run_voice_chat.py` y `run_announcer.py`.
- [x] 18 pruebas unitarias pasando al 100% (`pytest tests/`).

## Próximos Pasos (Fase 3 - Inalámbrico MQTT y Audio Monitor):
- [ ] Migración de transporte a WiFi/MQTT (`MqttTransport` activo en ESP32 y Python).
- [ ] Módulo `audio_monitor` con Silero-VAD para clasificación de audio (voz, música, silencio).
