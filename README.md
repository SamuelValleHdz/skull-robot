# Skull Robot - Sistema de Control Modular

Sistema de control y animación para una cabeza robótica parlanchina (2 cejas + 1 boca, 3 servos con ESP32).

El proyecto está diseñado bajo una arquitectura de 4 módulos completamente desacoplados que se comunican mediante colas asíncronas (`asyncio.Queue`) y una capa de transporte intercambiable (`Serial` o `MQTT/Wi-Fi`).

---

## Estructura del Proyecto

```text
skull_Robot/
├── .agents/                 # Documentación viva, arquitectura, reglas y backlog
│   ├── AGENTS.md            # Reglas de desarrollo y convenciones del sistema
│   ├── ARCHITECTURE.md      # Especificación formal de los 4 módulos y contratos
│   ├── ROADMAP.md           # Hoja de ruta por fases y compuertas de prueba
│   └── TASKS.md             # Tareas inmediatas y estado del backlog
├── config/
│   └── config.yaml          # Configuración central (LM Studio, TTS, audio, servos)
├── src/
│   ├── common/              # Modelos de datos, logger de latencias y cargador de config
│   │   ├── types.py         # Emotion, SpeechSentence, AudioChunk, ServoCommand
│   │   ├── logger.py        # Telemetría de latencias (T0 -> T1 -> T2 -> T3)
│   │   └── config.py        # Configuración tipada
│   ├── brain/               # MÓDULO 2: Inteligencia, emociones y habla
│   │   ├── list_voices.py   # Herramienta para consultar y escuchar voces edge-tts
│   │   ├── llm_client.py    # Cliente streaming para LM Studio (OpenAI API local)
│   │   ├── emotion_parser.py# Extracción de [feliz], [triste], etc., y sanitización
│   │   ├── sentence_buffer.py# Segmentación de oraciones en tiempo real
│   │   ├── tts_engine.py    # Síntesis edge-tts y decodificación en memoria
│   │   └── speech_pipeline.py# Orquestador del turno de habla
│   ├── controller/          # MÓDULO 3: RMS de audio y control de servos (Fase 2)
│   ├── audio_monitor/       # MÓDULO 4: Silero-VAD y anti-eco (Fase 4)
│   └── esp32_firmware/      # MÓDULO 1: Firmware C++/Arduino para ESP32 (Fase 3)
├── tests/                   # Pruebas unitarias y de integración
├── requirements.txt         # Dependencias de Python
└── run_speech_demo.py       # Script interactivo de consola
```

---

## Requisitos Previos

1. **Python 3.11** (recomendado para librerías de audio y ML).
2. **LM Studio**:
   - Descárgalo y ábrelo.
   - Carga cualquier modelo de tu preferencia (ej. `llama-3.2-3b-instruct` o `qwen`).
   - Ve a la pestaña **Local Server** y haz clic en **Start Server** (puerto por defecto: `1234`).

---

## Instalación

1. Activa el entorno virtual:
   ```bash
   source venv/bin/activate
   ```
   *(Si necesitas recrearlo: `python3.11 -m venv venv && ./venv/bin/pip install -r requirements.txt`)*

2. Verifica que las dependencias estén al día:
   ```bash
   pip install -r requirements.txt
   ```

---

## Explorar y Probar Voces de edge-tts

Para consultar qué voces en español están disponibles y escuchar una muestra:

- **Listar voces de México**:
  ```bash
  python -m src.brain.list_voices --lang es-MX
  ```
- **Listar todas las voces en español**:
  ```bash
  python -m src.brain.list_voices --lang es
  ```
- **Escuchar una muestra de audio**:
  ```bash
  python -m src.brain.list_voices --test es-MX-DaliaNeural
  python -m src.brain.list_voices --test es-MX-JorgeNeural
  ```

Para cambiar la voz de forma permanente, edita `config/config.yaml`:
```yaml
tts:
  voice: "es-MX-DaliaNeural"
```

---

## Probar la Demo Interactiva de Habla

Con LM Studio corriendo:

```bash
python run_speech_demo.py
```

Escribe cualquier mensaje en la consola. Verás en tiempo real:
1. **T0**: Prompt enviado a LM Studio.
2. **T1**: Milisegundos transcurridos hasta el primer token generado.
3. **T2**: Primera frase detectada y emoción extraída (`[FELIZ]`, `[TRISTE]`, etc.).
4. **T3**: Audio sintetizado y reproducido inmediatamente en tu salida de audio.

---

## Ejecutar Pruebas Automatizadas

```bash
pytest tests/
```
