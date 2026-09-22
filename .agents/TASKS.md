# Tareas Inmediatas (Tasks) - Skull Robot

## Estado: Fase 1 (Módulo Brain: Habla, Escucha y Motores Modulares) Completada

- [x] Crear estructura base de `.agents/` (AGENTS.md, ARCHITECTURE.md, ROADMAP.md, TASKS.md)
- [x] Crear entorno virtual con Python 3.11 (`venv`) e instalar dependencias base
- [x] Configurar LM Studio local en `http://localhost:1234/v1` con streaming
- [x] Implementar módulo de escucha STT offline con `faster-whisper` (`stt_engine.py` y `mic_listener.py`)
- [x] Demostradores interactivos funcionales: `run_speech_demo.py`, `run_stt_demo.py` y `run_voice_chat.py`
- [x] Arquitectura de TTS modularizada con Strategy Pattern (`src/brain/tts/`):
  - `KokoroTTSAdapter`: motor principal con blends dinámicos (perfiles masculino, femenino y Dr. Bones)
  - `PiperTTSAdapter`: motor ligero offline local con modelo Cortana
  - `EdgeTTSAdapter`: motor gratuito online en la nube con Dalia Neural
  - Entrada estandarizada (`SpeechSentence`) y salida garantizada (`AudioChunk` PCM int16)
- [x] Limpieza de modelos huérfanos (`es_ES-davefx-medium` y caché `whisper-base`, ~213 MB liberados)
- [x] 13 pruebas unitarias pasando al 100% (`pytest tests/`)

## Próximos Pasos (Fase 2 - Controller):
- [ ] Implementar módulo `controller`:
  - Cálculo de RMS en ventanas de 40 ms con suavizado exponencial.
  - Mapeo de RMS a grados de apertura de boca (0-60°).
  - Mapeo de emociones a cejas (CI: 0-180°, CD: 0-180°).
  - Compensación de retardo de bocina Bluetooth (`bt_delay_ms`).
  - Capa de transporte (`TransportInterface`) con `SerialTransport` y `MqttTransport`.
