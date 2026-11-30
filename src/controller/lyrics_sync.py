"""
lyrics_sync.py: Sincronización de letras LRC en tiempo real vía MPRIS (Spotify / Brave / Chrome) y LRCLIB.

Mantiene un caché 100% en memoria RAM (cero archivos en disco).
"""
import asyncio
from dataclasses import dataclass
import difflib
import json
import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple
import unicodedata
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


_MPRIS_DELIM = "\x1f"
_MPRIS_FORMAT = (
    f"{{{{playerName}}}}{_MPRIS_DELIM}{{{{status}}}}{_MPRIS_DELIM}"
    f"{{{{artist}}}}{_MPRIS_DELIM}{{{{title}}}}{_MPRIS_DELIM}"
    f"{{{{position}}}}{_MPRIS_DELIM}{{{{mpris:length}}}}"
)

_GENERIC_ARTISTS = frozenset({
    "youtube",
    "youtube music",
    "music.youtube.com",
    "brave",
    "chromium",
    "chrome",
    "google chrome",
    "firefox",
})

_UNWANTED_VERSION_TAGS = (
    "live",
    "en vivo",
    "karaoke",
    "instrumental",
    "remix",
    "sped up",
    "slowed",
    "nightcore",
    "cover",
    "acoustic",
    "acustico",
    "8d",
)


class LyricsSync:
    """Consulta la posición de reproducción por MPRIS y mapea contra letras sincronizadas."""

    def __init__(self, request_timeout: float = 4.0, max_retries: int = 2, retry_delay_s: float = 0.4):
        self.request_timeout = request_timeout
        self.max_retries = max_retries
        self.retry_delay_s = retry_delay_s
        # Caché en RAM: key = "artist_title" -> List[LyricsInterval] (o None si no existe)
        self._cache: Dict[str, Optional[List[LyricsInterval]]] = {}
        self._last_track_key: str = ""
        self._fetching_key: Optional[str] = None
        self._fetch_task: Optional[asyncio.Task] = None

    @staticmethod
    def _clean_artist_name(artist: str) -> str:
        """Limpia sufijos de canales de YouTube ('- Topic', 'VEVO') en el artista."""
        cleaned = artist.strip()
        cleaned = re.sub(r"(?i)\s*[-–—]\s*topic\s*$", "", cleaned)
        cleaned = re.sub(r"(?i)(?<=\S)vevo\s*$", "", cleaned)
        return cleaned.strip()

    @staticmethod
    def clean_metadata(title: str, artist: str) -> Tuple[str, str]:
        """Limpia nombres sucios de YouTube/YT Music como 'Canción | YouTube Music'."""
        clean_title = title.strip()
        clean_artist = LyricsSync._clean_artist_name(artist)

        # Quitar sufijos de plataforma al final ('| YouTube Music', '- YouTube', etc.)
        clean_title = re.sub(r"(?i)\s*[\|\-–—]\s*youtube(?:\s+music)?\s*$", "", clean_title)

        # Si el artista viene vacío o es genérico, intentar separar 'Artista - Canción'
        m_sep = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", clean_title)
        if not clean_artist or clean_artist.lower() in _GENERIC_ARTISTS:
            if clean_artist.lower() in _GENERIC_ARTISTS:
                clean_artist = ""
            if m_sep:
                clean_artist = LyricsSync._clean_artist_name(m_sep.group(1))
                clean_title = m_sep.group(2).strip()
        elif m_sep:
            # Si el título repite el nombre del artista (ej. canal 'DaftPunkVEVO' y título 'Daft Punk - Instant Crush')
            left_norm = re.sub(r"\s+", "", LyricsSync._normalize_text(m_sep.group(1)))
            art_norm = re.sub(r"\s+", "", LyricsSync._normalize_text(clean_artist))
            if left_norm and art_norm and (left_norm == art_norm or left_norm in art_norm or art_norm in left_norm):
                clean_title = m_sep.group(2).strip()

        # Quitar sufijos de video/audio/letra de YouTube entre paréntesis o corchetes
        clean_title = re.sub(
            r"(?i)\s*[\(\[]\s*(?:official|video|music\s+video|audio|lyric\s+video|lyrics?|letra|letras|"
            r"visualizer|remaster(?:ed)?|hd|4k|explicit|clean|en\s+vivo|live\b|"
            r"feat\.?|ft\.?|with\s+|con\s+|\d{4}\s+remaster(?:ed)?).*?[\)\]]",
            "",
            clean_title,
        )
        clean_title = re.sub(r"(?i)\s*\|\s*(?:video|audio|letra|lyrics?).*$", "", clean_title)
        clean_title = re.sub(r"(?i)\s+(?:feat\.?|ft\.?)\s+[^(\[]+$", "", clean_title)
        return clean_title.strip(), clean_artist.strip()

    @staticmethod
    def _normalize_text(text: str) -> str:
        """Normaliza texto para comparación: sin acentos, minúsculas, sin puntuación."""
        nfkd = unicodedata.normalize("NFKD", text)
        ascii_text = "".join(c for c in nfkd if not unicodedata.combining(c))
        lowered = ascii_text.lower().replace("&", " and ")
        cleaned = re.sub(r"[^a-z0-9\s]", " ", lowered)
        return re.sub(r"\s+", " ", cleaned).strip()

    @staticmethod
    def _primary_artist(artist: str) -> str:
        """Extrae el artista principal cuando hay colaboraciones separadas por coma, & o feat."""
        parts = re.split(r"(?i)\s*(?:,|&|\bfeat\.?\b|\bft\.?\b|\bx\b)\s*", artist, maxsplit=1)
        return parts[0].strip() if parts else artist.strip()

    @staticmethod
    def _text_similarity(a: str, b: str) -> float:
        """Calcula similitud [0.0, 1.0] entre dos textos ya normalizados."""
        if not a or not b:
            return 0.0
        if a == b:
            return 1.0
        return difflib.SequenceMatcher(None, a, b).ratio()

    @classmethod
    def _score_candidate(
        cls,
        item: Dict[str, Any],
        target_title: str,
        target_artist: str,
        duration_s: Optional[float] = None,
    ) -> float:
        """Evalúa qué tan confiable es un candidato de LRCLIB; retorna -1.0 si se descarta."""
        if not item.get("syncedLyrics") or item.get("instrumental"):
            return -1.0

        cand_title_raw = str(item.get("trackName") or item.get("name") or "")
        cand_artist_raw = str(item.get("artistName") or "")

        norm_target_title = cls._normalize_text(target_title)
        norm_cand_title = cls._normalize_text(cand_title_raw)
        if not norm_target_title or not norm_cand_title:
            return -1.0

        title_sim = cls._text_similarity(norm_target_title, norm_cand_title)
        if title_sim < 0.60:
            return -1.0

        norm_target_artist = cls._normalize_text(target_artist)
        norm_cand_artist = cls._normalize_text(cand_artist_raw)

        artist_sim = 0.0
        if norm_target_artist:
            if not norm_cand_artist:
                return -1.0
            full_artist_sim = cls._text_similarity(norm_target_artist, norm_cand_artist)
            prim_target = cls._normalize_text(cls._primary_artist(target_artist))
            prim_cand = cls._normalize_text(cls._primary_artist(cand_artist_raw))
            prim_artist_sim = cls._text_similarity(prim_target, prim_cand)
            artist_sim = max(full_artist_sim, prim_artist_sim)
            if artist_sim < 0.45:
                return -1.0

        duration_bonus = 0.0
        cand_dur = item.get("duration")
        if duration_s is not None and duration_s > 0 and cand_dur:
            try:
                diff = abs(float(cand_dur) - duration_s)
            except (TypeError, ValueError):
                diff = None
            if diff is not None:
                if diff > 20.0:
                    if not (title_sim >= 0.90 and artist_sim >= 0.85):
                        return -1.0
                    duration_bonus = -0.25
                elif diff <= 3.0:
                    duration_bonus = 0.25
                elif diff <= 8.0:
                    duration_bonus = 0.10
                elif diff > 12.0:
                    duration_bonus = -0.20

        tag_penalty = 0.0
        for tag in _UNWANTED_VERSION_TAGS:
            pattern = rf"\b{re.escape(tag)}\b"
            if re.search(pattern, norm_cand_title) and not re.search(pattern, norm_target_title):
                tag_penalty = -0.35
                break

        if norm_target_artist:
            score = (0.60 * title_sim) + (0.40 * artist_sim) + duration_bonus + tag_penalty
            min_threshold = 0.65
        else:
            score = title_sim + duration_bonus + tag_penalty
            min_threshold = 0.70 if duration_bonus > 0 else 0.78

        return score if score >= min_threshold else -1.0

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

    def _search_lrclib_url(
        self,
        url: str,
        headers: Dict[str, str],
        title: str,
        artist: str,
        duration_s: Optional[float],
    ) -> Optional[List[LyricsInterval]]:
        """Consulta un endpoint de búsqueda de LRCLIB y elige el mejor candidato validado."""
        for attempt in range(self.max_retries + 1):
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=self.request_timeout) as resp:
                    results = json.loads(resp.read().decode())
                    if not isinstance(results, list):
                        return None
                    best_score = -1.0
                    best_synced: Optional[str] = None
                    for item in results:
                        if not isinstance(item, dict):
                            continue
                        score = self._score_candidate(item, title, artist, duration_s)
                        if score > best_score:
                            best_score = score
                            best_synced = item.get("syncedLyrics")
                    if best_synced:
                        return self.parse_lrc(best_synced)
                    return None
            except Exception:
                if attempt < self.max_retries and self.retry_delay_s > 0:
                    time.sleep(self.retry_delay_s)
        return None

    def _fetch_from_lrclib(
        self,
        artist: str,
        title: str,
        duration_s: Optional[float] = None,
    ) -> Optional[List[LyricsInterval]]:
        """Petición a LRCLIB: get exacto (si hay artista) y fallback a search validado."""
        headers = {"User-Agent": "SkullRobot/1.0 (Linux; Animatronics)"}

        # 1. Búsqueda exacta (solo si tenemos artista): primero con duración, luego sin ella
        if artist.strip():
            get_variants = []
            if duration_s is not None and duration_s > 0:
                get_variants.append({"artist_name": artist, "track_name": title, "duration": str(int(round(duration_s)))})
            get_variants.append({"artist_name": artist, "track_name": title})

            for params in get_variants:
                url = f"https://lrclib.net/api/get?{urllib.parse.urlencode(params)}"
                req = urllib.request.Request(url, headers=headers)
                try:
                    with urllib.request.urlopen(req, timeout=self.request_timeout) as resp:
                        data = json.loads(resp.read().decode())
                        if isinstance(data, dict) and self._score_candidate(data, title, artist, duration_s) >= 0.0:
                            return self.parse_lrc(data["syncedLyrics"])
                except Exception:
                    pass

            # 2a. Búsqueda estructurada (track_name + artist_name)
            url_struct = f"https://lrclib.net/api/search?{urllib.parse.urlencode({'track_name': title, 'artist_name': artist})}"
            res = self._search_lrclib_url(url_struct, headers, title, artist, duration_s)
            if res is not None:
                return res

        # 2b. Búsqueda difusa libre con reintentos ante timeouts o fallos transitorios
        q = f"{artist} {title}".strip()
        url_search = f"https://lrclib.net/api/search?{urllib.parse.urlencode({'q': q})}"
        return self._search_lrclib_url(url_search, headers, title, artist, duration_s)

    async def _query_playerctl(self) -> str:
        """Obtiene metadata MPRIS de todos los reproductores activos."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "playerctl", "-a", "metadata", "--format", _MPRIS_FORMAT,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )
            out, _ = await proc.communicate()
            return out.decode().strip()
        except Exception:
            return ""

    @classmethod
    def _select_best_player(cls, raw_output: str) -> Optional[Tuple[str, str, str, str, str, str]]:
        """Elige el mejor reproductor o fusiona plasma-browser-integration + navegador."""
        entries: List[Tuple[str, str, str, str, str, str]] = []
        for line in raw_output.splitlines():
            if not line.strip():
                continue
            parts = line.split(_MPRIS_DELIM)
            if len(parts) < 5:
                continue
            raw_len = parts[5] if len(parts) >= 6 else ""
            entries.append((parts[0], parts[1], parts[2], parts[3], parts[4], raw_len))

        if not entries:
            return None

        playing = [e for e in entries if e[1].strip() == "Playing"]
        pool = playing if playing else entries

        browser_names = ("brave", "chromium", "chrome", "firefox")
        natives = [
            e for e in pool
            if e[0].lower() != "plasma-browser-integration"
            and not any(b in e[0].lower() for b in browser_names)
        ]
        if natives:
            return natives[0]

        plasmas = [e for e in pool if e[0].lower() == "plasma-browser-integration"]
        browsers = [e for e in pool if any(b in e[0].lower() for b in browser_names)]

        if plasmas and browsers:
            p = plasmas[0]
            b = browsers[0]
            p_title, _ = cls.clean_metadata(p[3], p[2])
            b_title, _ = cls.clean_metadata(b[3], b[2])
            np = cls._normalize_text(p_title)
            nb = cls._normalize_text(b_title)
            same_track = bool(np and nb and (np == nb or np in nb or nb in np))
            if same_track:
                # Artista y título de plasma-browser-integration; posición y duración del navegador
                best_artist = p[2] if p[2].strip() else b[2]
                best_title = p[3] if p[3].strip() else b[3]
                best_pos = b[4] if b[4].strip() else p[4]
                best_len = b[5] if b[5].strip() else p[5]
                return (b[0], b[1], best_artist, best_title, best_pos, best_len)

        if plasmas:
            return plasmas[0]
        if browsers:
            return browsers[0]
        return pool[0]

    async def poll(self) -> LyricsState:
        """Consulta el estado actual de MPRIS y devuelve el veredicto vocal."""
        raw_meta = await self._query_playerctl()
        if not raw_meta:
            return LyricsState()

        selected = self._select_best_player(raw_meta)
        if not selected:
            return LyricsState()

        player_name, status, raw_artist, raw_title, raw_pos, raw_len = selected

        # Convertir posición y duración en microsegundos a segundos
        pos_valid = False
        pos_s = 0.0
        if raw_pos.strip():
            try:
                pos_s = float(raw_pos) / 1_000_000.0
                pos_valid = True
            except ValueError:
                pos_s = 0.0

        duration_s: Optional[float] = None
        if raw_len.strip():
            try:
                parsed_len = float(raw_len) / 1_000_000.0
                if parsed_len > 0:
                    duration_s = parsed_len
            except ValueError:
                duration_s = None

        title, artist = self.clean_metadata(raw_title, raw_artist)
        if not title:
            return LyricsState(player_active=True, player_name=player_name, position_s=pos_s)

        track_key = f"{artist.lower()}::{title.lower()}"

        # 2. Si cambió de canción, gestionar la búsqueda en RAM
        if track_key != self._last_track_key:
            self._last_track_key = track_key

        if track_key not in self._cache and self._fetching_key != track_key:
            if self._fetch_task is not None and not self._fetch_task.done():
                self._fetch_task.cancel()
            self._fetching_key = track_key
            loop = asyncio.get_running_loop()

            async def _do_fetch(k: str, a: str, t: str, dur: Optional[float]):
                try:
                    res = await loop.run_in_executor(None, self._fetch_from_lrclib, a, t, dur)
                    self._cache[k] = res
                except asyncio.CancelledError:
                    pass
                finally:
                    if self._fetching_key == k:
                        self._fetching_key = None

            self._fetch_task = asyncio.create_task(_do_fetch(track_key, artist, title, duration_s))

        intervals = self._cache.get(track_key)
        if not intervals or not pos_valid:
            # Sin letra, lista vacía o sin posición válida -> fallback a DSP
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
