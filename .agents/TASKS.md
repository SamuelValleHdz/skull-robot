# Tareas Inmediatas (Tasks) - Skull Robot

## Estado: Fase 1 (Módulo de Habla con Piper Local) Completada

- [x] Crear estructura base de `.agents/` (AGENTS.md, ARCHITECTURE.md, ROADMAP.md, TASKS.md)
- [x] Crear entorno virtual con Python 3.11 (`venv`) e instalar dependencias base
- [x] Configurar LM Studio local en `http://localhost:1234/v1` con streaming
- [x] Limpieza de modelos sobrantes (`claude`, `gevy`) y organización de Cortana en `models/piper/`
- [x] Integrar Piper TTS como motor offline en `src/brain/tts_engine.py` con `SynthesisConfig`:
  - `speaker_id: 0`
  - `noise_scale: 0.667`
  - `length_scale: 1.0`
  - `noise_w: 0.8`
- [x] Actualizar `config/config.yaml` y `src/common/config.py` con tipado estricto
- [x] Parser de emociones (`[feliz]`, `[triste]`, etc.) y segmentación de oraciones en tiempo real
- [x] Demostrador interactivo `run_speech_demo.py` probado con LM Studio y reproducción de audio
- [x] 8 pruebas unitarias pasando al 100% (`pytest tests/`)

## Próximos Pasos (Fase 2 - Controller):
- [ ] Implementar módulo `controller`:
  - Cálculo de RMS en ventanas de 40 ms con suavizado exponencial.
  - Mapeo de RMS a grados de apertura de boca (0-60°).
  - Mapeo de emociones a cejas (CI: 0-180°, CD: 0-180°).
  - Compensación de retardo de bocina Bluetooth (`bt_delay_ms`).
  - Capa de transporte (`TransportInterface`) con `SerialTransport` y `MqttTransport`.
