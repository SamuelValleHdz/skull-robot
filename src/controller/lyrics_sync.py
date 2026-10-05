"""
lyrics_sync.py: Sincronización de letras LRC en tiempo real vía MPRIS (Spotify / Brave / Chrome) y LRCLIB.

Mantiene un caché 100% en memoria RAM (cero archivos en disco).
"""
import asyncio
from dataclasses import dataclass
import json
import logging
import re
from typing import Dict, List, Optional, Tuple
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)


@dataclass
class LyricsInterval:
    start_s: float
    end_s: float
    text: str


@dataclass
class LyricsState:
    player_active: bool = False
    player_name: str = ""
    title: str = ""
    artist: str = ""
    position_s: float = 0.0
    has_lyrics: bool = False
    is_vocal_section: Optional[bool] = None  # None = sin letra (fallback a DSP), True = cantando, False = instrumental
    current_line: str = ""


class LyricsSync:
    """Consulta la posición de reproducción por MPRIS y mapea contra letras sincronizadas."""

    def __init__(self, request_timeout: float = 2.5):
        self.request_timeout = request_timeout
        # Caché en RAM: key = "artist_title" -> List[LyricsInterval] (o None si no existe)
        self._cache: Dict[str, Optional[List[LyricsInterval]]] = {}
        self._last_track_key: str = ""
        self._fetching_key: Optional[str] = None
        self._fetch_task: Optional[asyncio.Task] = None

    @staticmethod
    def clean_metadata(title: str, artist: str) -> Tuple[str, str]:
        """Limpia nombres sucios de YouTube como 'Artista - Canción (Video Oficial)'."""
        clean_title = title.strip()
        clean_artist = artist.strip()

        # Si el artista viene vacío o es genérico, intentar separar 'Artista - Canción'
        if " - " in clean_title and (not clean_artist or clean_artist.lower() in ("youtube", "brave", "chromium", "firefox")):
            parts = clean_title.split(" - ", 1)
            clean_artist = parts[0].strip()
            clean_title = parts[1].strip()

        # Quitar sufijos de video de YouTube
        clean_title = re.sub(r"(?i)\s*[\(\[](?:official|video|audio|lyric|remastered|en vivo|live).*?[\)\]]", "", clean_title)
        clean_title = re.sub(r"(?i)\s*\|\s*(?:video|audio)\s*oficial.*", "", clean_title)
        return clean_title.strip(), clean_artist.strip()

    @staticmethod
    def parse_lrc(lrc_text: str) -> List[LyricsInterval]:
        """Parsea texto estándar LRC con timestamps [mm:ss.xx]."""
        lines: List[Tuple[float, str]] = []
        pattern = re.compile(r"\[(\d{1,2}):(\d{2}(?:\.\d+)?)\]\s*(.*)")
        for raw in lrc_text.splitlines():
            m = pattern.match(raw.strip())
            if m:
                t = int(m.group(1)) * 60 + float(m.group(2))
                text = m.group(3).strip()
                lines.append((t, text))

        intervals: List[LyricsInterval] = []
        for i, (t, text) in enumerate(lines):
            # Ignorar líneas vacías o etiquetas instrumentales
            if not text or text.lower().startswith("[instrumental"):
                continue
            next_t = lines[i + 1][0] if i + 1 < len(lines) else t + 4.0
            gap = next_t - t
            if gap <= 6.0:
                end_t = next_t
            else:
                # Si hay una pausa mayor a 6 segundos, respetar el espacio instrumental
                phrase_dur = max(2.5, len(text) * 0.16)
                end_t = min(next_t, t + phrase_dur)
            intervals.append(LyricsInterval(start_s=round(t, 2), end_s=round(end_t, 2), text=text))
        return intervals

    def _fetch_from_lrclib(self, artist: str, title: str) -> Optional[List[LyricsInterval]]:
        """Petición a LRCLIB: primero get exacto, luego fallback a search difuso."""
        # 1. Búsqueda exacta
        url = f"https://lrclib.net/api/get?artist_name={urllib.parse.quote(artist)}&track_name={urllib.parse.quote(title)}"
        req = urllib.request.Request(url, headers={"User-Agent": "SkullRobot/1.0 (Linux; Animatronics)"})
        try:
            with urllib.request.urlopen(req, timeout=self.request_timeout) as resp:
                data = json.loads(resp.read().decode())
                synced = data.get("syncedLyrics")
                if synced:
                    return self.parse_lrc(synced)
        except Exception:
            pass

        # 2. Búsqueda difusa (para colaboraciones, 'feat.' o artistas múltiples en créditos)
        q = f"{artist} {title}".strip()
        url_search = f"https://lrclib.net/api/search?q={urllib.parse.quote(q)}"
        req_search = urllib.request.Request(url_search, headers={"User-Agent": "SkullRobot/1.0 (Linux; Animatronics)"})
        try:
            with urllib.request.urlopen(req_search, timeout=self.request_timeout) as resp:
                results = json.loads(resp.read().decode())
                for item in results:
                    synced = item.get("syncedLyrics")
                    if synced:
                        return self.parse_lrc(synced)
        except Exception:
            pass

        return None

    async def poll(self) -> LyricsState:
        """Consulta el estado actual de MPRIS y devuelve el veredicto vocal."""
        # 1. Obtener metadata de playerctl
        try:
            proc = await asyncio.create_subprocess_exec(
                "playerctl", "metadata", "--format", "{{playerName}}|{{status}}|{{artist}}|{{title}}|{{position}}",
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await proc.communicate()
            raw_meta = out.decode().strip()
        except Exception:
            return LyricsState()

        if not raw_meta:
            return LyricsState()

        parts = raw_meta.split("|")
        if len(parts) < 5:
            return LyricsState()

        player_name, status, raw_artist, raw_title, raw_pos = parts[0], parts[1], parts[2], parts[3], parts[4]

        # Convertir posición en microsegundos a segundos
        try:
            pos_s = float(raw_pos) / 1_000_000.0
        except ValueError:
            pos_s = 0.0

        title, artist = self.clean_metadata(raw_title, raw_artist)
        if not title:
            return LyricsState(player_active=True, player_name=player_name, position_s=pos_s)

        track_key = f"{artist.lower()}::{title.lower()}"

        # 2. Si cambió de canción, gestionar la búsqueda en RAM
        if track_key != self._last_track_key:
            self._last_track_key = track_key
            if track_key not in self._cache and (self._fetch_task is None or self._fetch_task.done()):
                # Lanzar fetch en background sin bloquear
                loop = asyncio.get_running_loop()

                async def _do_fetch(k: str, a: str, t: str):
                    res = await loop.run_in_executor(None, self._fetch_from_lrclib, a, t)
                    self._cache[k] = res

                self._fetch_task = asyncio.create_task(_do_fetch(track_key, artist, title))

        intervals = self._cache.get(track_key)
        if intervals is None:
            # Aún no hay letra en caché o la rola no existe en LRCLIB -> fallback a DSP
            return LyricsState(
                player_active=(status == "Playing"),
                player_name=player_name,
                title=title,
                artist=artist,
                position_s=pos_s,
                has_lyrics=False,
                is_vocal_section=None,
            )

        # 3. Mapear posición actual contra los intervalos de letra
        is_vocal = False
        current_line = ""
        for interval in intervals:
            if interval.start_s <= pos_s <= interval.end_s:
                is_vocal = True
                current_line = interval.text
                break

        return LyricsState(
            player_active=(status == "Playing"),
            player_name=player_name,
            title=title,
            artist=artist,
            position_s=pos_s,
            has_lyrics=True,
            is_vocal_section=is_vocal,
            current_line=current_line,
        )
