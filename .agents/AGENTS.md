# Reglas y Convenciones del Proyecto Skull Robot

## 1. Filosofía y Desacoplamiento
- El proyecto se divide en 4 módulos estrictamente independientes:
  1. `esp32_firmware` (C++/Arduino): Hardware puro y control de 3 servos (boca, ceja izquierda, ceja derecha).
  2. `brain` (Python): STT (faster-whisper), LLM (LM Studio) y TTS modular (Kokoro, Piper, Edge-TTS). No tiene conocimiento de hardware ni servos.
  3. `controller` (Python): Único módulo con acceso al transporte del ESP32. Calcula RMS de audio para lip-sync y mapea emociones a cejas.
  4. `audio_monitor` (Python): Solo detecta (Silero-VAD), expone estado (voz, música, silencio) y administra el flag `ROBOT_SPEAKING` (anti-eco).
- Ningún módulo debe importar módulos hermanos directamente; la comunicación se realiza mediante colas (`asyncio.Queue`) o eventos (`asyncio.Event`), facilitando la migración futura a MQTT o sockets.
- **Arquitectura TTS (Strategy Pattern)**: Los motores de voz deben implementar `BaseTTSAdapter` con carga perezosa (*lazy loading*). El contrato de datos es inmutable: entrada `SpeechSentence` y salida `AudioChunk` (PCM int16 mono). Prohibido inicializar motores inactivos en memoria.
- **Memoria Conversacional**: Todo pipeline de diálogo continuo (`SpeechPipeline`, `run_voice_chat.py`) debe mantener una memoria a corto plazo en ventana corrediza (`conversation_history`, 10-12 mensajes) para preservar el hilo de la charla entre turnos, con soporte para reinicio explícito.
- **Emociones Dinámicas por Frase**: Las expresiones faciales no son estáticas por turno. `SentenceBuffer` y `emotion_parser` deben detectar y propagar etiquetas de emoción en tiempo real por cada frase individual (`SpeechSentence.emotion`), permitiendo que el cráneo cambie de expresión facial a lo largo de una misma respuesta.
- **Contraste Mecánico de Servos**: Los mapeos de ángulos en `EMOTION_EYEBROWS` deben mantener una deflexión contrastante (>= 35°-50° respecto a neutral 90°) para garantizar visibilidad clara de las emociones en el hardware físico.
- **El Principio Dr. House en Prompts Hostiles**: En personajes arrogantes o cínicos de LLM, la hostilidad DEBE ejercerse a través de respuestas objetivas y técnicamente certeras, nunca mediante evasión o insultos vacíos. El modelo debe responder primero la duda con rigor, y rematar humillando la ignorancia del usuario. Se debe proporcionar un catálogo léxico diverso de jerga para evitar que modelos pequeños (3B) repitan los mismos clichés en bucle.
- **Sincronización de Canto Híbrida (LRC en RAM + Fallback DSP)**: En modo canto, la discriminación analítica en tiempo real tiene límites físicos en pistas densas (pianos, percusiones, distorsión). El pipeline debe priorizar candados de letras sincronizadas vía MPRIS + APIs abiertas (LRCLIB), almacenadas 100% en RAM volátil sin tocar disco. Solo si la canción carece de letra, se cae al fallback analítico (Mid/Side + Silero VAD estricto `prob >= 0.50` + detector de transientes).
- **Política de Letras Abiertas (Zero-Cookies / Zero-Auth)**: Prohibido depender de sesiones privadas, cookies de navegador (`sp_dc`) o endpoints con autenticación. La sincronización de letras se limita a APIs públicas en memoria RAM (LRCLIB). Si la canción no cuenta con timestamps abiertos, la ejecución pasa inmediatamente al fallback DSP sin degradar el rendimiento.
- **Expresividad Musical de Cejas**: En modo canto, las cejas deben reaccionar a la música mediante dos estados acoplados a la señal: Modo Cantante (acompaña la potencia vocal y apertura de mandíbula con asimetría expresiva) y Modo Instrumental/Groove (marca el pulso rítmico del bombo/bajos <160Hz con micro-rebote orgánico durante solos y pausas vocales).
- **Comportamiento y Umbrales de VAD en Mezclas Musicales**: Silero VAD reduce drásticamente su probabilidad de salida en presencia de instrumentación compleja (promedio ~0.15 en voz cantada vs ~0.08 en silencio). Prohibido usar umbrales conversacionales estándar (`>= 0.50`) en modo canto; la detección musical debe calibrarse en el rango de `0.12 a 0.20`, delegando el rechazo de instrumentos al cancelador Mid/Side y al detector de transientes.
- **Calibración Basada en Telemetría y Ground Truth**: Toda optimización de umbrales analíticos en `run_sing_monitor.py` debe validarse cuantitativamente con la matriz de confusión (TP, TN, FP, FN) provista por `SingBenchmark`, comparando contra timestamps de letras LRC sincronizadas.
- **Límites de Protocolo para Control Cinemático en Tiempo Real**: Prohibido utilizar MQTT/TCP para streaming de comandos individuales a 50 Hz en conexiones inalámbricas debido a la latencia de ACK y encolamiento en el microcontrolador. La articulación inalámbrica en tiempo real debe implementarse mediante paquetes de secuencia precalculada (`send_sequence`) o sockets UDP sin conexión.
- **Límites de Pulso PWM y Prevención de Desbordamiento en Servos**: Para microservos de hobby (SF006C, SG90, 9g), los límites de pulso en el firmware (`SERVO_MIN_PULSE_US` / `SERVO_MAX_PULSE_US`) deben mantenerse estrictamente en el estándar de la industria (mínimo 1000 µs, máximo 2000-2100 µs). Prohibido asignar pisos inferiores (< 800-1000 µs) como 500 µs cuando una articulación tiene su posición neutral o de reposo en 0° (e.g. mandíbula cerrada), ya que la señal satura el comparador analógico interno y desboca el servo al fin de carrera opuesto (> 180°) durante la inactividad o failsafe.
- **Alineación Dinámica de Límites de Mandíbula (Min/Max Scaling)**: Prohibido asumir que el ángulo mínimo o de reposo de la mandíbula es 0°. Cuando una articulación tiene su cero físico desplazado (ej. 50° cerrado), todo cálculo de envolvente o mapeo de volumen (`VocalEnvelope`, `RMSLipSync`) DEBE escalar sobre el intervalo dinámico real `[min_mouth, max_mouth]`. En silencio o pausas, el retorno debe ser explícitamente `min_mouth` / `neutral`, nunca 0.
- **Estabilidad Mecánica y Filtrado Anti-Temblor (Deadband y Anti-Castañeo)**: En cráneos rígidos, los microservos (SF006C) presentan oscilaciones parásitas si reciben micro-variaciones de 1°-2° a 50 Hz. Todo pipeline de articulación (`VocalEnvelope`, `RMSLipSync`) DEBE implementar: Zona Muerta (Deadband >= 2° sin cambios), Compuerta de Despegue (>= 3° sobre reposo para evitar castañeo de dientes) y Prohibición de Vibrato artificial a 4.2 Hz en estructuras óseas rígidas.


## 2. Manejo de Puntos de Ejecución en Runtime
- Toda dependencia de hardware o red (puertos seriales, URLs de LM Studio, dispositivos de audio) debe tener:
  - Verificación de disponibilidad al arranque.
  - Mensajes de error claros `[ERROR]` en lugar de excepciones no capturadas.
  - Mecanismos de reintento o fallback seguro (e.g. dispositivo de audio por defecto si el Bluetooth falla; posición neutral en ESP32 tras 2 segundos sin señal).
- **Validación de Servicios de Voz**: Para `edge-tts`, usar únicamente voces de la lista pública gratuita de Microsoft Edge; voces exclusivas de Azure Speech fallan por falta de autenticación.
- **Captura de Audio Dinámica (PipeWire/PulseAudio)**: No asumir que `get-default-sink` es el dispositivo de reproducción activo; las aplicaciones se rutean frecuentemente a sinks específicos independientes del default. La resolución debe priorizar sinks en estado `RUNNING`, permitir cambio en caliente (`[D]`) en el event loop sin bloquear servos, y manejar timeouts de lectura en sinks suspendidos.
- **Búsqueda Difusa en Metadatos**: Toda consulta de metadatos musicales a APIs externas debe contar con un fallback de búsqueda difusa (`/api/search?q=...`) tras una búsqueda exacta fallida, para absorber nombres con colaboraciones, remixes o etiquetas de canales ("Topic", "feat.", etc.).

## 3. Concurrencia y Rendimiento
- **Cero bloqueos en el Event Loop**: Operaciones de red, audio o serial deben ser asíncronas (`asyncio`) o ejecutarse en `run_in_executor`.
- **Pipelining de Audio Concurrente**: En cualquier ejecutor o interfaz de voz (`run_speech_demo.py`, `run_voice_chat.py`), la reproducción de audio en bocina física DEBE ejecutarse en segundo plano (`asyncio.create_task`) mientras el pipeline continúa sintetizando la siguiente oración en paralelo. Prohibido reproducir de forma bloqueante sincrónica para evitar pausas de silencio entre frases.
- **Bufferizado Anti-Fragmentación**: `SentenceBuffer` debe exigir un umbral mínimo de acumulación conversacional (`min_chars >= 25-30`) antes de emitir una frase por delimitadores de puntuación. Si una cláusula es menor a dicho umbral (e.g. "¡No!"), debe continuar buscando el siguiente delimitador para no romper la prosodia del TTS. El vaciado final se gestiona exclusivamente mediante `flush()`.
- **Gobierno de Longitud Conversacional**: En interacciones de voz en tiempo real, el prompt del LLM debe exigir cierre de ideas en 1 a 2 oraciones breves (máximo 40-50 palabras) con punto final propio. `max_tokens` actúa como techo de seguridad (100-120), nunca como mecanismo de corte forzado.
- **Telemetría de Latencia**: Todo el pipeline de habla debe registrar marcas de tiempo precisas para medir:
  - T0: Envío del prompt al LLM.
  - T1: Recepción del primer token de LM Studio.
  - T2: Primera oración completa delimitada por el buffer.
  - T3: Primer bloque de audio sintetizado por TTS listo para reproducir.

## 4. Estilo de Código y Tipado
- Usar tipado estricto en Python (`typing`, `dataclasses`).
- Configuraciones centralizadas en `config/config.yaml`. Prohibido hardcodear IPs, puertos o nombres de voces.
- Pruebas unitarias para cada módulo antes de declararlo listo.
