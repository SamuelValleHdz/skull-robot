"""
Catálogo de perfiles de voces para cambio en caliente en Skull Robot.
Define presets de Kokoro, Piper y Edge-TTS.
"""
from dataclasses import dataclass
from typing import Dict, List, Optional


@dataclass
class VoiceProfile:
    """Representa un perfil de voz seleccionable en la TUI."""
    id: str
    name: str
    engine: str                        # "kokoro", "piper", "edge_tts"
    description: str
    kokoro_blend: Optional[Dict[str, float]] = None
    edge_voice: Optional[str] = None
    piper_speaker_id: Optional[int] = None


VOICE_CATALOG: List[VoiceProfile] = [
    VoiceProfile(
        id="kokoro_female",
        name="Kokoro - Femenino (Sky + Bella)",
        engine="kokoro",
        description="Voz natural femenina y expresiva (Offline Neuronal)",
        kokoro_blend={"af_sky": 0.4, "af_bella": 0.6},
    ),
    VoiceProfile(
        id="kokoro_bones",
        name="Kokoro - Dr. Bones Grave (Santa + Alex)",
        engine="kokoro",
        description="Voz grave, rasposa y pedante (Dr. House)",
        kokoro_blend={"em_santa": 0.3, "em_alex": 0.7},
    ),
    VoiceProfile(
        id="kokoro_maker",
        name="Kokoro - Joven Maker (Liam + Alex)",
        engine="kokoro",
        description="Voz juvenil y rápida (Offline Neuronal)",
        kokoro_blend={"am_liam": 0.7, "em_alex": 0.3},
    ),
    VoiceProfile(
        id="kokoro_fable",
        name="Kokoro - Teatral (Fable + Alex)",
        engine="kokoro",
        description="Tono dramático y solemne",
        kokoro_blend={"bm_fable": 0.7, "em_alex": 0.3},
    ),
    VoiceProfile(
        id="piper_cortana",
        name="Piper - Cortana MX (Offline)",
        engine="piper",
        description="Voz ligera sintética es_MX (Ultra bajo consumo)",
        piper_speaker_id=0,
    ),
    VoiceProfile(
        id="edge_dalia",
        name="Edge-TTS - Dalia (México)",
        engine="edge_tts",
        description="Voz online mexicana neutra y fluida",
        edge_voice="es-MX-DaliaNeural",
    ),
    VoiceProfile(
        id="edge_jorge",
        name="Edge-TTS - Jorge (México)",
        engine="edge_tts",
        description="Voz online masculina mexicana",
        edge_voice="es-MX-JorgeNeural",
    ),
]


def get_profile_by_id(profile_id: str) -> Optional[VoiceProfile]:
    """Busca un perfil por ID."""
    for p in VOICE_CATALOG:
        if p.id == profile_id:
            return p
    return None


def get_next_profile(current_id: str) -> VoiceProfile:
    """Devuelve el siguiente perfil en el ciclo circular."""
    for idx, p in enumerate(VOICE_CATALOG):
        if p.id == current_id:
            next_idx = (idx + 1) % len(VOICE_CATALOG)
            return VOICE_CATALOG[next_idx]
    return VOICE_CATALOG[0]
