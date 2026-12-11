"""Rutas y ajustes del proyecto."""
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_CONFIG_FILE = ROOT / "config.json"
if not _CONFIG_FILE.exists():
    _CONFIG_FILE = ROOT / "config.example.json"
CONFIG = json.loads(_CONFIG_FILE.read_text(encoding="utf-8"))

VIDEO_DIR = Path(CONFIG["video_dir"])
SUBS_JA = Path(os.environ.get("NIHONGO_SUBS") or ROOT / "subtitulos_ja")
DATA = ROOT / "data"
SUBS_ES = DATA / "es"
VIDEO_CACHE = DATA / "video"
DICT_DB = DATA / "diccionario.sqlite"
EXPORTS = ROOT / "exportados"

for _d in (SUBS_JA, SUBS_ES, VIDEO_CACHE):
    _d.mkdir(parents=True, exist_ok=True)

# Capítulos por temporada (numeración de Netflix/TVDB), para archivos tipo S02E03.
SEASON_LENGTHS = [20, 21, 22, 28, 18, 22, 20, 16, 22, 16, 7, 17, 36, 51, 26, 24]


def video_files() -> dict[int, Path]:
    out = {}
    for p in sorted(VIDEO_DIR.glob("*.mkv")):
        if m := re.search(r"cap[ií]tulo\s*(\d+)", p.name, re.I):
            out[int(m[1])] = p
    return out


def episode_from_subtitle_name(name: str) -> int | None:
    """Deduce el número (absoluto) de capítulo del nombre de un subtítulo."""
    if m := re.search(r"S(\d{1,2})[ ._-]?E(\d{1,3})", name, re.I):
        season, ep = int(m[1]), m[2]
        # E021 (tres cifras) ya es absoluto; E21 con S02 puede ser relativo.
        if len(ep) == 3 or season <= 1:
            return int(ep)
        previous = sum(SEASON_LENGTHS[: season - 1])
        return int(ep) if int(ep) > previous else previous + int(ep)
    clean = re.sub(r"\[[0-9A-Fa-f]{8}\]|\d{3,4}x\d{3,4}|\d{3,4}p|[xh]\.?26[45]|\d+bit", " ", name)
    if m := re.search(r"(?:cap[ií]tulo|episode|ep|e|第|#)\s*\.?(\d{1,3})(?!\d)", clean, re.I):
        return int(m[1])
    if m := re.search(r"(?<!\d)(\d{1,3})(?!\d)", clean):
        return int(m[1])
    return None
