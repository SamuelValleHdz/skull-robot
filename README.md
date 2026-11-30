# Skull Robot: Emmett Bouns

> *"Una mente brillante atrapada en un cráneo de papel... con ESP32, IA local y muy poca paciencia para tus preguntas."*

**Emmett Bouns** es un cráneo animatrónico de 3 servos que conversa contigo por voz en tiempo real, cambia de expresión facial según su humor y canta siguiendo la música de tu computadora. Corre con modelos locales (sin depender de la nube) y combina robótica física con procesamiento de audio en tiempo real.

---

## Demos en Video

> *Mañana se enlazan los videos finales grabados sobre el hardware real.*

### Modo Conversación (Español)
| Escenario | Qué hace Emmett | Video |
| :--- | :--- | :--- |
| **Presentación** | *"¿Quién eres y qué haces?"* — Se presenta con su personalidad cínica mientras sincroniza mandíbula y cejas. | *[Pendiente: enlace al video]* |
| **Pregunta divertida** | *"¿Por qué mi código siempre tiene bugs?"* — Respuesta técnica directa con remate ácido y cambio de emoción por frase. | *[Pendiente: enlace al video]* |

### Modo Canto (Audio del Sistema -> Servos)
| Canción | Qué demuestra | Video |
| :--- | :--- | :--- |
| **This Is Halloween** | Transición orgánica entre *Modo Cantante* y *Modo Instrumental/Groove* en las cejas. | *[Pendiente: enlace al video]* |
| **Gangnam Style** | Respuesta en BPM rápido, seguimiento de pulso grave (<160 Hz) y estabilidad mecánica sin temblor. | *[Pendiente: enlace al video]* |

---

## Capturas de la TUI

Interfaz de consola unificada (`python main.py`) con vistas para **Chat (IA)**, **Canto (DSP/LRC)** y **Catálogo de Voces**:

![TUI Modo Canto (DSP/LRC)](docs/images/tui_sing.jpg)

*Vista de Modo Canto mostrando extracción Mid/Side, probabilidad Silero VAD, estado LRC/karaoke sincronizado, ángulos de servos en tiempo real y telemetría de benchmark.*

> *Pendiente añadir capturas de las vistas **Chat (IA)** (`docs/images/tui_chat.jpg`) y **Voces** (`docs/images/tui_voices.jpg`).*

---

## Arquitectura

El sistema está dividido en módulos independientes para desacoplar la lógica de IA del control físico de los servos:

```mermaid
flowchart LR
    MIC[Micrófono] --> STT[faster-whisper STT]
    STT --> LLM[LM Studio Local]
    LLM --> BUF[SentenceBuffer + EmotionParser]
    BUF --> TTS[TTS: Kokoro / Piper / Edge-TTS]
    TTS --> CTRL[Controller: RMSLipSync + Cejas]
    SYS[Audio del Sistema + LRCLIB] --> SING[SingEngine: Mid/Side + Silero VAD]
    SING --> CTRL
    CTRL -->|Serial USB o Wi-Fi/MQTT| ESP[ESP32 Firmware 50 Hz]
```

### Estructura del Proyecto

```text
skull_Robot/
├── .agents/                  # Reglas de arquitectura, convenciones y diseño (AGENTS.md)
├── config/
│   └── config.yaml           # Configuración central (LM Studio, TTS, STT, servos, modo canto)
├── docs/
│   └── images/               # Capturas de la TUI
├── esp32_firmware/           # Firmware C++ (PlatformIO) para ESP32 con suavizado a 50 Hz
├── src/
│   ├── common/               # Tipos de datos, logger de latencias (T0-T3) y cargador de config
│   ├── brain/                # STT (faster-whisper), LLM streaming, emociones y TTS (Strategy Pattern)
│   ├── controller/           # Lip-sync RMS, SingEngine, sincronización LRC y transporte Serial/MQTT
│   └── tui/                  # Interfaz TUI unificada (Chat, Canto y Catálogo de Voces)
├── tests/                    # Pruebas unitarias con pytest
├── main.py                   # Punto de entrada principal de la TUI unificada
├── run_voice_chat.py         # Bucle completo de conversación por voz
├── run_sing_monitor.py       # Modo canto en tiempo real (captura PipeWire/PulseAudio)
└── run_speech_demo.py        # Demo interactiva por texto para medir latencias
```

---

## Características Principales

- **Pipeline conversacional local:** Transcripción offline con `faster-whisper`, inferencia en streaming contra LM Studio y síntesis de voz intercambiable (`Kokoro`, `Piper` o `Edge-TTS`).
- **Emociones dinámicas por frase:** El parser extrae etiquetas (`[enojado]`, `[sorprendido]`, `[neutral]`) en tiempo real para cambiar las cejas a mitad de una misma respuesta.
- **Modo canto híbrido:**
  - Prioriza letras sincronizadas en RAM mediante **LRCLIB** (sin cookies ni autenticación).
  - Fallback analítico en tiempo real con cancelación **Mid/Side** + **Silero VAD** calibrado para mezclas musicales + detector de pulso grave (<160 Hz) para el groove de las cejas.
- **Control mecánico estable:** Escalamiento dinámico al rango físico real de la mandíbula (`50° - 80°`), zona muerta (*deadband*) anti-temblor y *failsafe* automático a posición neutral tras 2 segundos sin señal.
- **Transporte dual:** Autodetección por puerto Serial (`/dev/ttyUSB*`, `/dev/ttyACM*`), MQTT/Wi-Fi o `MockTransport` para pruebas sin hardware.

---

## Compatibilidad

| Área | Soportado | Notas |
| :--- | :--- | :--- |
| **Sistema Operativo y Audio** | Linux con **PipeWire / PulseAudio** (`pactl`, `parec`) | Detección automática de sinks en estado `RUNNING` y cambio en caliente con `[D]` en la TUI. |
| **Reproductores Nativos (MPRIS)** | **Spotify**, **VLC**, **mpv** | Prioridad directa vía `playerctl` para posición y metadata. |
| **Navegadores (YouTube Music / YouTube)** | **Brave**, **Chromium**, **Google Chrome**, **Firefox** | En KDE Plasma se recomienda mantener activo `plasma-browser-integration`: el sistema fusiona el artista/título limpio de Plasma con la posición y duración reales del navegador. |
| **Sincronización de Letras** | **LRCLIB** (API abierta sin cookies ni autenticación) | Ranking por título, artista y duración; si no hay LRC confiable, cae automáticamente al fallback analítico **DSP** (Mid/Side + Silero VAD). |
| **IA y Voz** | **LM Studio** (`localhost:1234`), **faster-whisper**, **Kokoro / Piper / Edge-TTS** | Inferencia y STT locales; Edge-TTS requiere conexión a internet. |
| **Hardware** | **ESP32** vía Serial USB (`/dev/ttyUSB*`, `/dev/ttyACM*`) o **Wi-Fi/MQTT** | Incluye `MockTransport` para probar sin placa conectada. |

---

## Hardware (ESP32)

| Componente | Pin GPIO | Notas |
| :--- | :--- | :--- |
| Servo Mandíbula (`SF006C`) | `GPIO 21` | Rango `50°` (cerrada) a `95°` máx. |
| Servo Ceja Izquierda (`SF006C`) | `GPIO 18` | Neutral `100°` |
| Servo Ceja Derecha (`SF006C`) | `GPIO 19` | Neutral `85°` (invertida mecánicamente) |

> **Nota:** Alimentar los servos con fuente externa de 5V compartiendo GND con el ESP32 para evitar reinicios (*brownouts*) por picos de corriente.

---

## Instalación y Uso

### 1. Requisitos previos
- **Python 3.11**
- **LM Studio** corriendo en modo servidor local (`Local Server` en puerto `1234`) con un modelo cargado (ej. `llama-3.2-3b-instruct`).
- **PlatformIO** (solo si vas a compilar o flashear `esp32_firmware/`).

### 2. Entorno Python
```bash
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 3. Ejecutar
- **Interfaz TUI unificada (Chat, Canto y Voces):**
  ```bash
  python main.py
  ```
- **Chat de voz completo:**
  ```bash
  python run_voice_chat.py
  ```
- **Modo canto (reproduce música en tu PC y el robot la sigue):**
  ```bash
  python run_sing_monitor.py
  ```
- **Demo rápida por consola (texto -> voz + servos):**
  ```bash
  python run_speech_demo.py
  ```
- **Pruebas unitarias:**
  ```bash
  pytest tests/
  ```

---

## Pendientes (Roadmap)
- Soporte multi-idioma (perfil de configuración en inglés para STT, prompt del LLM y TTS).
- Activación de servo de cuello (`GPIO 22`) y LEDs en ojos (`GPIO 23`) ya reservados en el firmware.

---

## Desarrollo Asistido por IA

Este proyecto fue desarrollado bajo un flujo de **ingeniería guiada por especificaciones (*spec-driven*)**:
- **Dirección humana:** Arquitectura de módulos desacoplados, diseño e integración física del hardware, calibración de límites mecánicos de servos, captura de benchmarks reales y definición de restricciones en `.agents/AGENTS.md`.
- **Asistencia de IA:** Implementación de código, refactorización, suite de pruebas unitarias y documentación bajo las reglas definidas en el repositorio.
