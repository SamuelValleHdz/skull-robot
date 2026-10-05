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
    system_prompt: Optional[str] = None


@dataclass
class KokoroConfig:
    model_path: str = "models/kokoro/kokoro-v1.0.onnx"
    voices_path: str = "models/kokoro/voices-v1.0.bin"
    lang: str = "es"
    speed: float = 1.0
    blend: Dict[str, float] = field(default_factory=lambda: {"em_santa": 0.3, "em_alex": 0.7})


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
    engine: str = "kokoro"  # "kokoro", "piper" o "edge_tts"
    kokoro: KokoroConfig = field(default_factory=KokoroConfig)
    piper: PiperConfig = field(default_factory=PiperConfig)
    edge_tts: EdgeTTSConfig = field(default_factory=EdgeTTSConfig)


@dataclass
class STTConfig:
    enabled: bool = True
    model_size: str = "base"
    download_root: str = "models/whisper"
    device: str = "cpu"
    compute_type: str = "int8"
    language: str = "es"
    beam_size: int = 5
    vad_filter: bool = True
    no_speech_threshold: float = 0.6  # Descartar segmento si prob_no_habla > este valor


@dataclass
class MicConfig:
    input_device: Optional[str] = None
    sample_rate: int = 16000
    energy_threshold: float = 0.015
    silence_duration_s: float = 0.8
    max_speech_duration_s: float = 15.0


@dataclass
class AudioConfig:
    output_device: Optional[str] = None
    sample_rate: int = 24000
    bt_delay_ms: int = 150


@dataclass
class ServoRange:
    min: int
    max: int
    neutral: int


@dataclass
class ServosConfig:
    transport: str = "auto"
    serial_port: str = "/dev/ttyUSB0"
    baudrate: int = 115200
    timeout_neutral_ms: int = 2000
    mqtt_broker: str = "localhost"
    mqtt_port: int = 1883
    mqtt_topic: str = "skull/servos"
    mouth: ServoRange = field(default_factory=lambda: ServoRange(min=0, max=12, neutral=0))
    eyebrow_left: ServoRange = field(default_factory=lambda: ServoRange(min=75, max=125, neutral=100))
    eyebrow_right: ServoRange = field(default_factory=lambda: ServoRange(min=75, max=125, neutral=100))


@dataclass
class SingConfig:
    source: Optional[str] = None          # None = monitor de la salida activa
    latency_ms: int = 20
    band_low_hz: float = 300.0
    band_high_hz: float = 3000.0
    voice_threshold: float = 0.0025
    vad_threshold: float = 0.5
    vad_hangover_ms: int = 150
    agc_window_s: float = 2.0
    mouth_curve: float = 0.7
    side_cancel: float = 0.85
    vibrato_depth: float = 0.15
    eyebrow_base: int = 112
    eyebrow_peak: int = 122


@dataclass
class AppConfig:
    system: SystemConfig = field(default_factory=SystemConfig)
    llm: LLMConfig = field(default_factory=LLMConfig)
    tts: TTSConfig = field(default_factory=TTSConfig)
    stt: STTConfig = field(default_factory=STTConfig)
    mic: MicConfig = field(default_factory=MicConfig)
    audio: AudioConfig = field(default_factory=AudioConfig)
    servos: ServosConfig = field(default_factory=ServosConfig)
    sing: SingConfig = field(default_factory=SingConfig)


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
    kokoro_raw = tts_raw.get("kokoro", {})
    piper_raw = tts_raw.get("piper", {})
    edge_raw = tts_raw.get("edge_tts", {})
    stt_raw = raw.get("stt", {})
    mic_raw = raw.get("mic", {})
    audio_raw = raw.get("audio", {})
    servos_raw = raw.get("servos", {})
    sing_raw = raw.get("sing", {}) or {}
    band = sing_raw.get("band_hz", [300, 3000])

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
            system_prompt=llm_raw.get("system_prompt"),
        ),
        tts=TTSConfig(
            engine=tts_raw.get("engine", "kokoro"),
            kokoro=KokoroConfig(
                model_path=kokoro_raw.get("model_path", "models/kokoro/kokoro-v1.0.onnx"),
                voices_path=kokoro_raw.get("voices_path", "models/kokoro/voices-v1.0.bin"),
                lang=kokoro_raw.get("lang", "es"),
                speed=float(kokoro_raw.get("speed", 1.0)),
                blend=kokoro_raw.get("blend", {"em_santa": 0.3, "em_alex": 0.7}),
            ),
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
        stt=STTConfig(
            enabled=bool(stt_raw.get("enabled", True)),
            model_size=stt_raw.get("model_size", "base"),
            download_root=stt_raw.get("download_root", "models/whisper"),
            device=stt_raw.get("device", "cpu"),
            compute_type=stt_raw.get("compute_type", "int8"),
            language=stt_raw.get("language", "es"),
            beam_size=int(stt_raw.get("beam_size", 5)),
            vad_filter=bool(stt_raw.get("vad_filter", True)),
            no_speech_threshold=float(stt_raw.get("no_speech_threshold", 0.6)),
        ),
        mic=MicConfig(
            input_device=mic_raw.get("input_device"),
            sample_rate=int(mic_raw.get("sample_rate", 16000)),
            energy_threshold=float(mic_raw.get("energy_threshold", 0.015)),
            silence_duration_s=float(mic_raw.get("silence_duration_s", 0.8)),
            max_speech_duration_s=float(mic_raw.get("max_speech_duration_s", 15.0)),
        ),
        audio=AudioConfig(
            output_device=audio_raw.get("output_device"),
            sample_rate=int(audio_raw.get("sample_rate", 24000)),
            bt_delay_ms=int(audio_raw.get("bt_delay_ms", 150)),
        ),
        servos=ServosConfig(
            transport=servos_raw.get("transport", "auto"),
            serial_port=servos_raw.get("serial_port", "/dev/ttyUSB0"),
            baudrate=int(servos_raw.get("baudrate", 115200)),
            timeout_neutral_ms=int(servos_raw.get("timeout_neutral_ms", 2000)),
            mqtt_broker=str(servos_raw.get("mqtt_broker", "localhost")),
            mqtt_port=int(servos_raw.get("mqtt_port", 1883)),
            mqtt_topic=str(servos_raw.get("mqtt_topic", "skull/servos")),
            mouth=ServoRange(
                min=mouth_raw.get("min", 0),
                max=mouth_raw.get("max", 12),
                neutral=mouth_raw.get("neutral", 0),
            ),
            eyebrow_left=ServoRange(
                min=el_raw.get("min", 75),
                max=el_raw.get("max", 125),
                neutral=el_raw.get("neutral", 100),
            ),
            eyebrow_right=ServoRange(
                min=er_raw.get("min", 75),
                max=er_raw.get("max", 125),
                neutral=er_raw.get("neutral", 100),
            ),
        ),
        sing=SingConfig(
            source=sing_raw.get("source"),
            latency_ms=int(sing_raw.get("latency_ms", 20)),
            band_low_hz=float(band[0]),
            band_high_hz=float(band[1]),
            voice_threshold=float(sing_raw.get("voice_threshold", 0.0025)),
            vad_threshold=float(sing_raw.get("vad_threshold", 0.5)),
            vad_hangover_ms=int(sing_raw.get("vad_hangover_ms", 150)),
            agc_window_s=float(sing_raw.get("agc_window_s", 2.0)),
            mouth_curve=float(sing_raw.get("mouth_curve", 0.7)),
            side_cancel=float(sing_raw.get("side_cancel", 0.85)),
            vibrato_depth=float(sing_raw.get("vibrato_depth", 0.15)),
            eyebrow_base=int(sing_raw.get("eyebrow_base", 112)),
            eyebrow_peak=int(sing_raw.get("eyebrow_peak", 122)),
        ),
    )
