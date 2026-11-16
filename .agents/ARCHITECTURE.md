# Arquitectura del Sistema - Skull Robot

## Visión General de los Módulos

```text
       +-------------------------------------------------------------+
       |                            brain                            |
       |  - STT: faster-whisper (offline, con pausa anti-eco)        |
       |  - LLM: LM Studio (OpenAI API local con memoria corta)      |
       |  - Extracción de emoción por frase: [enojado], [sorprendido]|
       |  - Buffer de oraciones por streaming (SentenceBuffer)       |
       |  - TTS (Strategy Pattern): Kokoro, Piper, Edge-TTS          |
       +------------------------------+------------------------------+
                                      | AudioChunk + Emotion
                                      v
       +-------------------------------------------------------------+
       |                     controller / sing                       |
       |  - Modo Habla: RMSLipSync en ventanas de 40 ms              |
       |  - Modo Canto: LRCLIB en RAM + fallback Mid/Side + Silero   |
       |  - Escalamiento dinámico al rango físico (50°-80°, neut 50°)|
       |  - Filtro anti-temblor (deadband >= 2° y compuerta)         |
       |  - Mapeo de emociones / groove musical a cejas (CI, CD)     |
       |  - Compensación de latencia Bluetooth (bt_delay_ms)         |
       |  - Envía comandos mediante BaseTransport                    |
       +------------------------------+------------------------------+
                                      | BaseTransport
                                      | (Serial USB, MQTT/WiFi, Mock)
                                      v
       +-------------------------------------------------------------+
       |                       esp32_firmware                        |
       |  - Recibe: "M:<50-95>,CI:<0-180>,CD:<0-180>\n"              |
       |  - Controla 3 servos SF006C (ESP32Servo) a 50 Hz            |
       |  - Límites PWM seguros: 1000-2000 us                        |
       |  - Failsafe: Regresa a neutral si pasan 2 s sin comandos    |
       +-------------------------------------------------------------+
```

---

## Contratos de Datos e Interfaces

### 1. Etiquetas de Emoción
El LLM inicia cada oración con una etiqueta entre corchetes:
- `[enojado]`
- `[sorprendido]`
- `[neutral]`
*(También soportadas por el parser: `[feliz]`, `[triste]`).*

Si el LLM no incluye la etiqueta, el parser asigna `[neutral]` por defecto.

### 2. Contrato entre Brain y Controller (`SpeechSentence` / `AudioChunk`)
```python
@dataclass
class AudioChunk:
    pcm_data: bytes          # Audio en PCM lineal 16-bit mono
    sample_rate: int         # Tasa de muestreo (ej. 24000 Hz en Kokoro)
    emotion: str             # "enojado", "sorprendido", "neutral", etc.
    sentence_index: int      # Índice de la oración en el turno de habla
    is_final: bool           # True si es el último chunk del turno
```

### 3. Protocolo hacia el ESP32
Formato de línea terminado en `\n`:
`M:<50-95>,CI:<0-180>,CD:<0-180>\n`
- `M`: Ángulo de apertura de la mandíbula (`50` = cerrada/neutral, `80` = apertura estándar en habla, `95` = tope físico máximo).
- `CI`: Ángulo de la ceja izquierda (`0` a `180°`, neutral `100°`).
- `CD`: Ángulo de la ceja derecha (`0` a `180°`, neutral `85°`).

### 4. Capa de Transporte Desacoplada (`BaseTransport`)
Permite cambiar el medio físico sin modificar el controlador:
- `SerialTransport`: Escribe directo al puerto serial (`/dev/ttyUSB*`, `/dev/ttyACM*`).
- `MqttTransport`: Publica el payload al topic `skull/servos` mediante broker MQTT.
- `MockTransport`: Imprime los valores en consola para pruebas sin hardware.

### 5. Control Anti-eco en Conversación (`run_voice_chat.py`)
- Mientras el STT transcribe, el LLM genera y el TTS reproduce en bocina física, se pausa la captura de micrófono (`mic.pause_listening()`) para evitar retroalimentación acústica con la propia voz del robot.
