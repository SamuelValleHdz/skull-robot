"""Cargador y validador de configuración para Skull Robot."""
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Dict, Any
import yaml


@dataclass
class SystemConfig:
    log_level: str = "INFO"


@dataclass
class LLMConfig:
    base_url: str = "http://localhost:1234/v1"
    api_key: str = "lm-studio"
    model: str = "llama-3.2-3b-instruct"
    temperature: float = 0.7
    max_tokens: int = 250
    timeout_seconds: int = 30


@dataclass
class PiperConfig:
    model_path: str = "models/piper/es_MX-cortana-19669-epoch-high.onnx"
    config_path: str = "models/piper/es_MX-cortana-19669-epoch-high.onnx.json"
    speaker_id: int = 0
    noise_scale: float = 0.667
    length_scale: float = 1.0
    noise_w: float = 0.8


@dataclass
class EdgeTTSConfig:
    voice: str = "es-MX-DaliaNeural"
    rate: str = "+0%"
    volume: str = "+0%"
    pitch: str = "+0Hz"


@dataclass
class TTSConfig:
    engine: str = "piper"  # "piper" o "edge_tts"
    piper: PiperConfig = field(default_factory=PiperConfig)
    edge_tts: EdgeTTSConfig = field(default_factory=EdgeTTSConfig)


@dataclass
class AudioConfig:
    output_device: Optional[str] = None
    sample_rate: int = 22050
    bt_delay_ms: int = 150


@dataclass
class ServoRange:
    min: int
    max: int
    neutral: int


@dataclass
class ServosConfig:
    transport: str = "mock"
    serial_port: str = "/dev/ttyUSB0"
    baudrate: int = 115200
    timeout_neutral_ms: int = 2000
    mouth: ServoRange = field(default_factory=lambda: ServoRange(min=0, max=60, neutral=0))
    eyebrow_left: ServoRange = field(default_factory=lambda: ServoRange(min=0, max=180, neutral=90))
    eyebrow_right: ServoRange = field(default_factory=lambda: ServoRange(min=0, max=180, neutral=90))


@dataclass
class AppConfig:
    system: SystemConfig = field(default_factory=SystemConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    servos: ServosConfig = field(default_factory=ServosConfig)


def load_config(config_path: Optional[str] = None) -> AppConfig:
    """Carga config.yaml o retorna valores por defecto si no existe."""
    if config_path is None:
        config_path = str(Path(__file__).resolve().parent.parent.parent / "config" / "config.yaml")

    path = Path(config_path)
    if not path.is_file():
        return AppConfig()

    with open(path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    sys_raw = raw.get("system", {})
    llm_raw = raw.get("llm", {})
    tts_raw = raw.get("tts", {})
    piper_raw = tts_raw.get("piper", {})
    edge_raw = tts_raw.get("edge_tts", {})
    audio_raw = raw.get("audio", {})
    servos_raw = raw.get("servos", {})

    mouth_raw = servos_raw.get("mouth", {})
    el_raw = servos_raw.get("eyebrow_left", {})
    er_raw = servos_raw.get("eyebrow_right", {})

    return AppConfig(
        system=SystemConfig(log_level=sys_raw.get("log_level", "INFO")),
        llm=LLMConfig(
            base_url=llm_raw.get("base_url", "http://localhost:1234/v1"),
            api_key=llm_raw.get("api_key", "lm-studio"),
            model=llm_raw.get("model", "llama-3.2-3b-instruct"),
            temperature=float(llm_raw.get("temperature", 0.7)),
            max_tokens=int(llm_raw.get("max_tokens", 250)),
            timeout_seconds=int(llm_raw.get("timeout_seconds", 30)),
        ),
        tts=TTSConfig(
            engine=tts_raw.get("engine", "piper"),
            piper=PiperConfig(
                model_path=piper_raw.get("model_path", "models/piper/es_MX-cortana-19669-epoch-high.onnx"),
                config_path=piper_raw.get("config_path", "models/piper/es_MX-cortana-19669-epoch-high.onnx.json"),
                speaker_id=int(piper_raw.get("speaker_id", 0)),
                noise_scale=float(piper_raw.get("noise_scale", 0.667)),
                length_scale=float(piper_raw.get("length_scale", 1.0)),
                noise_w=float(piper_raw.get("noise_w", 0.8)),
            ),
            edge_tts=EdgeTTSConfig(
                voice=edge_raw.get("voice", "es-MX-DaliaNeural"),
                rate=edge_raw.get("rate", "+0%"),
                volume=edge_raw.get("volume", "+0%"),
                pitch=edge_raw.get("pitch", "+0Hz"),
            ),
        ),
        audio=AudioConfig(
            output_device=audio_raw.get("output_device"),
            sample_rate=int(audio_raw.get("sample_rate", 22050)),
            bt_delay_ms=int(audio_raw.get("bt_delay_ms", 150)),
        ),
        servos=ServosConfig(
            transport=servos_raw.get("transport", "mock"),
            serial_port=servos_raw.get("serial_port", "/dev/ttyUSB0"),
            baudrate=int(servos_raw.get("baudrate", 115200)),
            timeout_neutral_ms=int(servos_raw.get("timeout_neutral_ms", 2000)),
            mouth=ServoRange(
                min=mouth_raw.get("min", 0),
                max=mouth_raw.get("max", 60),
                neutral=mouth_raw.get("neutral", 0),
            ),
            eyebrow_left=ServoRange(
                min=el_raw.get("min", 0),
                max=el_raw.get("max", 180),
                neutral=el_raw.get("neutral", 90),
            ),
            eyebrow_right=ServoRange(
                min=er_raw.get("min", 0),
                max=er_raw.get("max", 180),
                neutral=er_raw.get("neutral", 90),
            ),
        ),
    )
