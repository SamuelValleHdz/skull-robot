# Reglas y Convenciones del Proyecto Skull Robot

## 1. Filosofía y Desacoplamiento
- El proyecto se divide en 4 módulos estrictamente independientes:
  1. `esp32_firmware` (C++/Arduino): Hardware puro y control de 3 servos (boca, ceja izquierda, ceja derecha).
  2. `brain` (Python): STT, LLM (LM Studio) y TTS (edge-tts). No tiene conocimiento de hardware ni servos.
  3. `controller` (Python): Único módulo con acceso al transporte del ESP32. Calcula RMS de audio para lip-sync y mapea emociones a cejas.
  4. `audio_monitor` (Python): Solo detecta (Silero-VAD), expone estado (voz, música, silencio) y administra el flag `ROBOT_SPEAKING` (anti-eco).
- Ningún módulo debe importar módulos hermanos directamente; la comunicación se realiza mediante colas (`asyncio.Queue`) o eventos (`asyncio.Event`), facilitando la migración futura a MQTT o sockets.

## 2. Manejo de Puntos de Ejecución en Runtime
- Toda dependencia de hardware o red (puertos seriales, URLs de LM Studio, dispositivos de audio) debe tener:
  - Verificación de disponibilidad al arranque.
  - Mensajes de error claros `[ERROR]` en lugar de excepciones no capturadas.
  - Mecanismos de reintento o fallback seguro (e.g. dispositivo de audio por defecto si el Bluetooth falla; posición neutral en ESP32 tras 2 segundos sin señal).

## 3. Concurrencia y Rendimiento
- **Cero bloqueos en el Event Loop**: Operaciones de red, audio o serial deben ser asíncronas (`asyncio`) o ejecutarse en `run_in_executor`.
- **Telemetría de Latencia**: Todo el pipeline de habla debe registrar marcas de tiempo precisas para medir:
  - T0: Envío del prompt al LLM.
  - T1: Recepción del primer token de LM Studio.
  - T2: Primera oración completa delimitada por el buffer.
  - T3: Primer bloque de audio sintetizado por TTS listo para reproducir.

## 4. Estilo de Código y Tipado
- Usar tipado estricto en Python (`typing`, `dataclasses`).
- Configuraciones centralizadas en `config/config.yaml`. Prohibido hardcodear IPs, puertos o nombres de voces.
- Pruebas unitarias para cada módulo antes de declararlo listo.
