# Hoja de Ruta (Roadmap) - Skull Robot

Este documento registra el avance del proyecto por etapas modulares. Cada etapa debe ser probada y validada de forma aislada antes de integrarse.

---

## [COMPLETADA] Etapa 1: Módulo de Habla (`brain` - LLM + Emociones + Buffer + TTS)
- [x] Levantar y verificar conectividad con LM Studio local.
- [x] Implementar utilitario de consulta y prueba de voces (`list_voices.py`).
- [x] Implementar `emotion_parser.py` para detectar emociones `[enojado]`, `[sorprendido]`, `[neutral]`, etc.
- [x] Implementar `sentence_buffer.py` para cortar texto en oraciones completas en streaming.
- [x] Implementar arquitectura TTS con Strategy Pattern (`Kokoro`, `Piper`, `Edge-TTS`).
- [x] Implementar `llm_client.py` con streaming local hacia LM Studio y memoria conversacional.
- [x] Implementar `speech_pipeline.py` y script interactivo `run_speech_demo.py`.
- [x] Pruebas unitarias de segmentación, parser y generación TTS.

---

## [COMPLETADA] Etapa 2: Módulo Controlador (`controller` - RMS + Lip-sync + Cejas)
- [x] Calcular RMS en ventanas de 40 ms con suavizado exponencial.
- [x] Mapeo de RMS a grados de boca escalado al rango físico real (`50° - 80°`).
- [x] Mapeo de emociones a ángulos de cejas (CI, CD).
- [x] Compensación de delay de Bluetooth (`bt_delay_ms`).
- [x] Capa de transporte (`BaseTransport`) con `SerialTransport`, `MqttTransport` y `MockTransport`.
- [x] Mock de visualización en consola para probar lip-sync sin servos.

---

## [COMPLETADA] Etapa 3: Firmware del ESP32 (`esp32_firmware`)
- [x] Código C++ en PlatformIO / Arduino con biblioteca `ESP32Servo`.
- [x] Parser de comandos seriales `M:<angulo>,CI:<angulo>,CD:<angulo>\n`.
- [x] Interpolación suave a 50 Hz para evitar movimientos bruscos de servos (`SmoothServo.h`).
- [x] Watchdog / Timeout de 2 segundos para regreso a posición neutral.
- [x] Soporte dual Serial USB y Wi-Fi / MQTT con desactivación automática de Wi-Fi ante tráfico serial.

---

## [COMPLETADA] Etapa 4: Monitor de Audio y Anti-eco
- [x] Integración con `silero-vad` para detección de voz en mezclas musicales y habla.
- [x] Concurrencia anti-eco en `run_voice_chat.py` (pausa de captura de micrófono mientras el robot procesa y habla).
- [x] Compuerta para mover la boca únicamente si hay señal vocal activa.

---

## [COMPLETADA] Etapa 5: Entrada de Voz (`brain` - STT) e Integración Total
- [x] Transcripción en tiempo real con `faster-whisper` en español (`stt_engine.py`, `mic_listener.py`).
- [x] Enlace del pipeline completo en `run_voice_chat.py`: Mic -> STT -> LLM -> TTS -> Controller -> ESP32.
- [x] Medición de latencias (T0 -> T1 -> T2 -> T3).

---

## [COMPLETADA] Etapa 6: Modo Canto Híbrido y Calibración Mecánica
- [x] Sincronización de letras LRC en RAM mediante MPRIS + API pública LRCLIB (`lyrics_sync.py`).
- [x] Fallback analítico en tiempo real: cancelación Mid/Side + `silero-vad` calibrado para música (`sing_engine.py`, `run_sing_monitor.py`).
- [x] Expresividad de cejas en modo canto (Modo Cantante vs Modo Instrumental/Groove <160 Hz).
- [x] Recalibración de mandíbula (`50° - 80°`, tope `95°`), límites PWM seguros (`1000-2000 us`) y filtro anti-temblor (*deadband*).

---

## [ACTIVA] Etapa 7: Siguientes Pasos
- [ ] Soporte multi-idioma (perfil de configuración en inglés para STT, prompt del LLM y TTS).
- [ ] Activación de hardware reservado en firmware: servo de cuello (`GPIO 22`) y LEDs RGB en ojos (`GPIO 23`).
- [ ] Publicación de demos en video y limpieza final para GitHub.
