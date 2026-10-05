"""Pruebas unitarias para el módulo LyricsSync."""
import pytest
from src.controller.lyrics_sync import LyricsSync, LyricsInterval


def test_clean_metadata():
    sync = LyricsSync()

    # YouTube video con sufijos típicos
    t, a = sync.clean_metadata("Queen - Bohemian Rhapsody (Official Video)", "")
    assert t == "Bohemian Rhapsody"
    assert a == "Queen"

    # Con corchetes y 'en vivo'
    t, a = sync.clean_metadata("La Incondicional [En Vivo]", "Luis Miguel")
    assert t == "La Incondicional"
    assert a == "Luis Miguel"

    # Con barra vertical y video oficial
    t, a = sync.clean_metadata("Tu Fan | Video Oficial", "Mafalda Cardenal")
    assert t == "Tu Fan"
    assert a == "Mafalda Cardenal"


def test_parse_lrc_intervals():
    sync = LyricsSync()
    sample_lrc = """
    [00:10.00] Primera linea de prueba
    [00:15.00] Segunda linea
    [00:25.00] Tercera linea tras pausa instrumental larga
    """
    intervals = sync.parse_lrc(sample_lrc)
    assert len(intervals) == 3

    # Línea 1: 10.0s a 15.0s
    assert intervals[0].start_s == 10.0
    assert intervals[0].end_s == 15.0
    assert intervals[0].text == "Primera linea de prueba"

    # Línea 2: 15.0s pero la siguiente empieza en 25.0s (pausa de 10s).
    # La frase no debe estirarse hasta 25s, debe terminar antes para respetar el instrumental
    assert intervals[1].start_s == 15.0
    assert intervals[1].end_s < 24.0

    # Línea 3: 25.0s
    assert intervals[2].start_s == 25.0


def test_intervals_empty_or_instrumental_ignored():
    sync = LyricsSync()
    sample = """
    [00:00.00] [Instrumental]
    [00:12.50]
    [00:15.00] Hola mundo
    """
    intervals = sync.parse_lrc(sample)
    assert len(intervals) == 1
    assert intervals[0].text == "Hola mundo"
