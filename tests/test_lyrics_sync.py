"""Pruebas unitarias para el módulo LyricsSync."""
import asyncio
import pytest
from src.controller.lyrics_sync import LyricsSync, LyricsInterval, _MPRIS_DELIM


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


def test_clean_metadata_youtube_music():
    sync = LyricsSync()

    t, a = sync.clean_metadata("Tu Falta De Querer | YouTube Music", "")
    assert t == "Tu Falta De Querer"
    assert a == ""

    t, a = sync.clean_metadata("Mon Laferte - Tu Falta De Querer - YouTube Music", "YouTube Music")
    assert t == "Tu Falta De Querer"
    assert a == "Mon Laferte"

    # Canal '- Topic' y paréntesis de Visualizer / Letra / feat.
    t, a = sync.clean_metadata("De Música Ligera (2007 Remaster) [Visualizer]", "Soda Stereo - Topic")
    assert t == "De Música Ligera"
    assert a == "Soda Stereo"

    # Guión largo (en-dash) y VEVO
    t, a = sync.clean_metadata("Daft Punk – Instant Crush (Official Music Video) feat. Julian Casablancas", "DaftPunkVEVO")
    assert t == "Instant Crush"
    assert a == "DaftPunk"

    t, a = sync.clean_metadata("Daft Punk – Instant Crush (Explicit)", "Brave")
    assert t == "Instant Crush"
    assert a == "Daft Punk"

    # Colaboraciones en español '(con ...)'
    t, a = sync.clean_metadata("Thunderclouds (con Sia, Diplo y Labrinth) | YouTube Music", "")
    assert t == "Thunderclouds"
    assert a == ""


def test_poll_spotify_and_youtube_music_with_pipes():
    sample_intervals = [
        LyricsInterval(start_s=10.0, end_s=20.0, text="Hoy volvi a dormir en nuestra cama"),
    ]

    async def _run():
        # 1. Caso Spotify
        sync_sp = LyricsSync()
        sync_sp._cache["mon laferte::tu falta de querer"] = sample_intervals

        async def _sp_query():
            return _MPRIS_DELIM.join(["spotify", "Playing", "Mon Laferte", "Tu Falta De Querer", "15000000"])

        sync_sp._query_playerctl = _sp_query
        state_sp = await sync_sp.poll()
        assert state_sp.player_active is True
        assert state_sp.has_lyrics is True
        assert state_sp.is_vocal_section is True
        assert state_sp.position_s == 15.0
        assert state_sp.current_line == "Hoy volvi a dormir en nuestra cama"

        # 2. Caso YouTube Music / Brave con '|' en el título y artista vacío
        sync_yt = LyricsSync()
        sync_yt._cache["::tu falta de querer"] = sample_intervals

        async def _yt_query():
            return _MPRIS_DELIM.join(["brave", "Playing", "", "Tu Falta De Querer | YouTube Music", "15000000"])

        sync_yt._query_playerctl = _yt_query
        state_yt = await sync_yt.poll()
        assert state_yt.player_active is True
        assert state_yt.title == "Tu Falta De Querer"
        assert state_yt.position_s == 15.0
        assert state_yt.has_lyrics is True
        assert state_yt.is_vocal_section is True
        assert state_yt.current_line == "Hoy volvi a dormir en nuestra cama"

        # 3. Posición vacía o inválida -> fallback a DSP (no bloquear como instrumental)
        async def _bad_pos_query():
            return _MPRIS_DELIM.join(["brave", "Playing", "", "Tu Falta De Querer | YouTube Music", ""])

        sync_yt._query_playerctl = _bad_pos_query
        state_bad = await sync_yt.poll()
        assert state_bad.has_lyrics is False
        assert state_bad.is_vocal_section is None

        # 4. Lista de intervalos vacía -> fallback a DSP
        sync_empty = LyricsSync()
        sync_empty._cache["::tu falta de querer"] = []
        sync_empty._query_playerctl = _yt_query
        state_empty = await sync_empty.poll()
        assert state_empty.has_lyrics is False
        assert state_empty.is_vocal_section is None

    asyncio.run(_run())


def test_fetch_lrclib_retries_and_skips_get_without_artist(monkeypatch):
    import json
    import urllib.request

    sync = LyricsSync(request_timeout=1.0, max_retries=2, retry_delay_s=0.0)
    called_urls = []

    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def read(self):
            return json.dumps(self._payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def _fake_urlopen(req, timeout=None):
        called_urls.append(req.full_url)
        if len(called_urls) == 1:
            raise TimeoutError("simulated timeout")
        return _FakeResp([
            {
                "trackName": "Gangnam Style",
                "artistName": "PSY",
                "duration": 219,
                "syncedLyrics": "[00:10.00] Oppan Gangnam Style",
            }
        ])

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)

    intervals = sync._fetch_from_lrclib("", "Gangnam Style")
    assert intervals is not None
    assert len(intervals) == 1
    assert intervals[0].text == "Oppan Gangnam Style"
    assert len(called_urls) == 2
    assert all("/api/search?" in u for u in called_urls)


def test_fetch_lrclib_rejects_wrong_song_and_prefers_matching_duration(monkeypatch):
    import json
    import urllib.error
    import urllib.request

    sync = LyricsSync(request_timeout=1.0, max_retries=0, retry_delay_s=0.0)

    class _FakeResp:
        def __init__(self, payload):
            self._payload = payload

        def read(self):
            return json.dumps(self._payload).encode()

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    # 1. Rechazar si el primer resultado es otra canción / otro artista
    def _fake_wrong_results(req, timeout=None):
        if "/api/get?" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        return _FakeResp([
            {
                "trackName": "Canción Totalmente Distinta",
                "artistName": "Otro Artista",
                "duration": 200,
                "syncedLyrics": "[00:05.00] Letra equivocada",
            }
        ])

    monkeypatch.setattr(urllib.request, "urlopen", _fake_wrong_results)
    assert sync._fetch_from_lrclib("Soda Stereo", "De Música Ligera", duration_s=210.0) is None

    # 2. Entre versión Live/corta y versión estudio con duración coincidente, elegir la correcta
    def _fake_ranked_results(req, timeout=None):
        if "/api/get?" in req.full_url:
            raise urllib.error.HTTPError(req.full_url, 404, "Not Found", {}, None)
        return _FakeResp([
            {
                "trackName": "De Música Ligera (Live)",
                "artistName": "Soda Stereo",
                "duration": 290,
                "syncedLyrics": "[00:05.00] Version en vivo incorrecta",
            },
            {
                "trackName": "De Musica Ligera",
                "artistName": "Soda Stereo",
                "duration": 212,
                "syncedLyrics": "[00:05.00] Ella durmio al calor de las masas",
            },
        ])

    monkeypatch.setattr(urllib.request, "urlopen", _fake_ranked_results)
    intervals = sync._fetch_from_lrclib("Soda Stereo", "De Música Ligera", duration_s=213.0)
    assert intervals is not None
    assert intervals[0].text == "Ella durmio al calor de las masas"


def test_poll_rapid_track_change_triggers_new_fetch():
    async def _run():
        sync = LyricsSync()
        fetched = []

        def _fake_fetch(artist, title, duration_s=None):
            fetched.append((artist, title, duration_s))
            if title == "Cancion B":
                return [LyricsInterval(start_s=1.0, end_s=10.0, text="Letra B")]
            return None

        sync._fetch_from_lrclib = _fake_fetch

        current_meta = [_MPRIS_DELIM.join(["brave", "Playing", "Artista A", "Cancion A", "2000000", "180000000"])]

        async def _query():
            return current_meta[0]

        sync._query_playerctl = _query

        # Poll 1: arranca fetch de Cancion A
        await sync.poll()
        # Cambio inmediato a Cancion B antes de terminar A
        current_meta[0] = _MPRIS_DELIM.join(["brave", "Playing", "Artista B", "Cancion B", "3000000", "200000000"])
        await sync.poll()

        if sync._fetch_task is not None:
            await sync._fetch_task

        state_b = await sync.poll()
        assert state_b.has_lyrics is True
        assert state_b.current_line == "Letra B"
        assert ("Artista B", "Cancion B", 200.0) in fetched

    asyncio.run(_run())


def test_poll_merges_plasma_and_brave_metadata():
    async def _run():
        sync = LyricsSync()
        fetched = []

        def _fake_fetch(artist, title, duration_s=None):
            fetched.append((artist, title, duration_s))
            return [LyricsInterval(start_s=10.0, end_s=20.0, text="All I wanna do is love you")]

        sync._fetch_from_lrclib = _fake_fetch

        async def _query():
            line_plasma = _MPRIS_DELIM.join([
                "plasma-browser-integration", "Playing", "LSD", "Thunderclouds", "12000000", "395338365"
            ])
            line_brave = _MPRIS_DELIM.join([
                "brave", "Playing", "", "Thunderclouds (con Sia, Diplo y Labrinth) | YouTube Music", "15000000", "187026666"
            ])
            return f"{line_plasma}\n{line_brave}"

        sync._query_playerctl = _query

        await sync.poll()
        if sync._fetch_task is not None:
            await sync._fetch_task

        state = await sync.poll()
        assert state.artist == "LSD"
        assert state.title == "Thunderclouds"
        assert state.position_s == 15.0
        assert state.has_lyrics is True
        assert fetched == [("LSD", "Thunderclouds", pytest.approx(187.026666))]

    asyncio.run(_run())
