# Arquitectura del Sistema - Skull Robot

## Visión General de los 4 Módulos

```
       +-------------------------------------------------------------+
       |                        audio_monitor                        |
       |  - Silero-VAD (voz, música, silencio)                       |
       |  - Lee flag ROBOT_SPEAKING (anti-eco: ignora mic si habla)  |
       +------------------------------+------------------------------+
                                      | Audio Mic
                                      v
       +-------------------------------------------------------------+
       |                            brain                            |
       |  - STT: faster-whisper (español)                            |
       |  - LLM: LM Studio (OpenAI API local http://localhost:1234)  |
       |  - Extracción de emoción: [feliz],[triste],[enojado],etc.   |
       |  - Buffer de oraciones por streaming                        |
       |  - TTS: edge-tts (es-MX-DaliaNeural u otra)                 |
       |  - Activa/Desactiva flag ROBOT_SPEAKING                     |
       +------------------------------+------------------------------+
                                      | asyncio.Queue
                                      | (AudioChunk + Emotion)
                                      v
       +-------------------------------------------------------------+
       |                          controller                         |
       |  - Recibe audio + emoción                                   |
       |  - Calcula RMS en ventanas de 40ms con suavizado exponencial|
       |  - Mapea RMS a ángulo de boca (0-60°)                       |
       |  - Mapea emoción a cejas (CI: 0-180°, CD: 0-180°)           |
       |  - Aplica compensación de latencia Bluetooth (BT_DELAY_MS)  |
       |  - Envía comandos mediante TransportInterface               |
       +------------------------------+------------------------------+
                                      | TransportInterface
                                      | (Serial USB o MQTT/WiFi)
                                      v
       +-------------------------------------------------------------+
       |                       esp32_firmware                        |
       |  - Recibe: "M:<0-60>,CI:<0-180>,CD:<0-180>\n"               |
       |  - Controla 3 servos (ESP32Servo) con interpolación suave   |
       |  - Failsafe: Regresa a neutral si pasan 2 s sin comandos    |
       +-------------------------------------------------------------+
```

---

## Contratos de Datos e Interfaces

### 1. Etiquetas de Emoción
El LLM SIEMPRE inicia la respuesta con una etiqueta entre corchetes:
- `[feliz]`
- `[triste]`
- `[enojado]`
- `[sorprendido]`
- `[neutral]`

Si el LLM no incluye la etiqueta, el parser asigna `[neutral]` por defecto.

### 2. Contrato entre Brain y Controller (`SpeechSentence` / `AudioChunk`)
```python
@dataclass
class AudioChunk:
    pcm_data: bytes          # Audio en PCM lineal 16-bit mono a 24kHz o float32
    sample_rate: int         # Tasa de muestreo (ej. 24000)
    emotion: str             # "feliz", "triste", etc.
    sentence_index: int      # Índice de la oración en el turno de habla
    is_final: bool           # True si es el último chunk del turno
```

### 3. Protocolo hacia el ESP32
Formato de línea terminado en `\n`:
`M:<0-60>,CI:<0-180>,CD:<0-180>\n`
- `M`: Ángulo de apertura de la boca (0 = cerrada, 60 = máxima apertura).
- `CI`: Ángulo de la ceja izquierda (0 a 180°).
- `CD`: Ángulo de la ceja derecha (0 a 180°).

### 4. Capa de Transporte Desacoplada (`TransportInterface`)
Permite cambiar sin modificar el controlador:
- `SerialTransport`: Escribe directo al puerto serial (`/dev/ttyUSB0` o `/dev/cu.usbserial*`).
- `MqttTransport`: Publica el payload al topic `skull/servos` mediante broker MQTT.
- `MockTransport`: Imprime los valores en consola o grafica para pruebas sin hardware.

### 5. Flag de Anti-eco (`ROBOT_SPEAKING`)
- Instancia compartida de `asyncio.Event`.
- Mientras `ROBOT_SPEAKING` esté activo:
  1. `audio_monitor` silencia la captura de micrófono para evitar retroalimentación.
  2. `controller` permite el movimiento de la boca en base al RMS del audio del robot.
