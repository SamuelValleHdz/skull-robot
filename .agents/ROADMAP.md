# Hoja de Ruta (Roadmap) - Skull Robot

Este documento registra el avance del proyecto por etapas modulares. Cada etapa debe ser probada y validada de forma aislada antes de integrarse.

---

## [ACTIVA] Etapa 1: Módulo de Habla (`brain` - LLM + Emociones + Buffer + TTS)
- [x] Levantar y verificar conectividad con LM Studio local.
- [ ] Implementar utilitario de consulta y prueba de voces (`list_voices.py`).
- [ ] Implementar `emotion_parser.py` para detectar emociones `[feliz]`, `[triste]`, etc.
- [ ] Implementar `sentence_buffer.py` para cortar texto en oraciones completas en streaming.
- [ ] Implementar `tts_engine.py` con `edge-tts` para generar stream de audio.
- [ ] Implementar `llm_client.py` con streaming local hacia LM Studio.
- [ ] Implementar `speech_pipeline.py` y script interactivo `run_speech_demo.py`.
- [ ] Pruebas unitarias de segmentación y parser.

---

## [PENDIENTE] Etapa 2: Módulo Controlador (`controller` - RMS + Lip-sync + Cejas)
- [ ] Calcular RMS en ventanas de 40 ms con suavizado exponencial.
- [ ] Mapeo de RMS a grados de boca (0-60°).
- [ ] Mapeo de emociones a ángulos de cejas (CI, CD).
- [ ] Compensación de delay de Bluetooth (`BT_DELAY_MS`).
- [ ] Capa de transporte (`TransportInterface`) con `SerialTransport` y `MqttTransport`.
- [ ] Mock de visualización en consola para probar lip-sync sin servos.

---

## [PENDIENTE] Etapa 3: Firmware del ESP32 (`esp32_firmware`)
- [ ] Código C++ en PlatformIO / Arduino con biblioteca `ESP32Servo`.
- [ ] Parser de comandos seriales `M:<0-60>,CI:<0-180>,CD:<0-180>\n`.
- [ ] Interpolación suave entre pasos para evitar movimientos bruscos de servos.
- [ ] Watchdog / Timeout de 2 segundos para regreso a posición neutral.
- [ ] Versión alternativa opcional con conexión Wi-Fi / MQTT.

---

## [PENDIENTE] Etapa 4: Monitor de Audio y Anti-eco (`audio_monitor`)
- [ ] Integración con `silero-vad` para clasificar "voz", "música" y "silencio".
- [ ] Manejo del flag `ROBOT_SPEAKING` para mutear micrófono durante la reproducción.
- [ ] Compuerta para mover la boca únicamente si el robot está hablando.

---

## [PENDIENTE] Etapa 5: Entrada de Voz (`brain` - STT) e Integración Total
- [ ] Transcripción en tiempo real con `faster-whisper` en español.
- [ ] Enlace del pipeline completo: Mic -> VAD -> STT -> LLM -> TTS -> Controller -> ESP32.
- [ ] Medición de latencia end-to-end (desde que el usuario calla hasta que el robot empieza a hablar).
