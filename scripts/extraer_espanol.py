"""Extrae los subtítulos españoles de todos los capítulos."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nihongo.config import video_files
from nihongo.video import extract_spanish

for ep in video_files():
    try:
        extract_spanish(ep)
        print(ep, "ok", flush=True)
    except Exception as e:
        print(ep, "ERROR", e, flush=True)
