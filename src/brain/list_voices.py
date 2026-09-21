"""Utilitario para consultar, filtrar y probar voces disponibles en edge-tts."""
import argparse
import asyncio
import io
from typing import List, Dict, Any, Optional
import edge_tts
import soundfile as sf
import sounddevice as sd


async def get_voices(locale_filter: Optional[str] = None, gender_filter: Optional[str] = None) -> List[Dict[str, Any]]:
    """Obtiene y filtra la lista de voces de edge-tts."""
    all_voices = await edge_tts.list_voices()
    filtered = []

    for v in all_voices:
        locale = v.get("Locale", "")
        gender = v.get("Gender", "")

        if locale_filter and not locale.lower().startswith(locale_filter.lower()):
            continue
        if gender_filter and gender.lower() != gender_filter.lower():
            continue

        filtered.append({
            "ShortName": v.get("ShortName"),
            "Gender": v.get("Gender"),
            "Locale": v.get("Locale"),
            "FriendlyName": v.get("FriendlyName"),
        })

    return filtered


async def test_voice(voice_name: str, sample_text: str = "Hola, como andas") -> None:
    """Sintetiza y reproduce una muestra de voz."""
    print(f"\n[INFO] Sintetizando muestra con la voz: '{voice_name}'...")
    communicate = edge_tts.Communicate(sample_text, voice_name)
    raw_mp3 = bytearray()

    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            raw_mp3.extend(chunk["data"])

    if not raw_mp3:
        print(f"[ERROR] No se pudo generar audio para la voz '{voice_name}'.")
        return

    data, sr = sf.read(io.BytesIO(raw_mp3), dtype="float32")
    print(f"[SUCCESS] Reproduciendo audio ({len(data)/sr:.1f} s)...")
    sd.play(data, sr)
    sd.wait()
    print("[SUCCESS] Reproducción finalizada.\n")


def print_table(voices: List[Dict[str, Any]]) -> None:
    if not voices:
        print("[WARNING] No se encontraron voces con los f
        
        iltros especificados.")
        return

    print(f"\n{'Voz (ShortName)':<32} | {'Género':<8} | {'Región':<10} | {'Nombre'}")
    print("-" * 80)
    for v in voices:
        print(f"{v['ShortName']:<32} | {v['Gender']:<8} | {v['Locale']:<10} | {v['FriendlyName']}")
    print(f"\nTotal: {len(voices)} voces encontradas.\n")


async def main_async() -> None:
    parser = argparse.ArgumentParser(description="Explorador de voces neuronales para Skull Robot")
    parser.add_argument("--lang", type=str, default="es", help="Filtro de idioma/región (ej: 'es', 'es-MX', 'es-ES', 'es-CO', 'es-AR')")
    parser.add_argument("--gender", type=str, choices=["Female", "Male"], help="Filtro de género ('Female' o 'Male')")
    parser.add_argument("--test", type=str, help="Nombre exacto de la voz para escuchar una muestra (ej: 'es-MX-DaliaNeural')")
    parser.add_argument("--text", type=str, default="Hola, soy la cabeza robótica. Esta es mi voz de prueba.", help="Texto de prueba")

    args = parser.parse_args()

    if args.test:
        await test_voice(args.test, args.text)
    else:
        voices = await get_voices(locale_filter=args.lang, gender_filter=args.gender)
        print_table(voices)
        print("[TIP] Para escuchar una voz, ejecuta:")
        print(f"      python -m src.brain.list_voices --test <NombreDeLaVoz>")


def main() -> None:
    asyncio.run(main_async())


if __name__ == "__main__":
    main()
