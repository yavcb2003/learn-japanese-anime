"""Todo lo que pasa por ffmpeg: extraer el español y preparar el vídeo para el navegador."""
import json
import subprocess
import threading
from pathlib import Path

from .config import CONFIG, SUBS_ES, VIDEO_CACHE, video_files

_lock = threading.Lock()
_jobs: dict[int, dict] = {}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _streams(path: Path) -> list[dict]:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)],
        capture_output=True, check=True, creationflags=NO_WINDOW,
    )
    return json.loads(r.stdout)["streams"]


def _lang(s):
    return s.get("tags", {}).get("language", "")


def extract_spanish(ep: int) -> Path:
    """Extrae la pista «Completo» en español (una sola vez)."""
    out = SUBS_ES / f"{ep:03d}.ass"
    if out.exists():
        return out
    src = video_files()[ep]
    subs = [s for s in _streams(src) if s["codec_type"] == "subtitle" and _lang(s) == "spa"]
    if not subs:
        raise RuntimeError("El vídeo no lleva subtítulos en español")
    full = [s for s in subs if "complet" in s.get("tags", {}).get("title", "").lower()]
    index = (full or subs)[-1]["index"]
    tmp = out.with_suffix(".tmp.ass")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-map", f"0:{index}", str(tmp)],
        check=True, capture_output=True, creationflags=NO_WINDOW,
    )
    tmp.replace(out)
    return out


def cached_video(ep: int) -> Path:
    return VIDEO_CACHE / f"{ep:03d}.mp4"


def _prune(keep: int) -> None:
    """Borra de la caché (nunca los originales) los vídeos preparados más antiguos."""
    files = sorted(VIDEO_CACHE.glob("[0-9][0-9][0-9].mp4"), key=lambda p: p.stat().st_mtime)
    limit = max(1, int(CONFIG.get("max_cached_videos", 3)))
    for p in files[: max(0, len(files) - limit)]:
        if p != cached_video(keep):
            try:
                p.unlink()
            except PermissionError:
                pass  # en uso en otra pestaña


def _remux(ep: int, job: dict) -> None:
    out, tmp = cached_video(ep), cached_video(ep).with_suffix(".tmp.mp4")
    try:
        src = video_files()[ep]
        streams = _streams(src)
        video = next(s for s in streams if s["codec_type"] == "video" and s["codec_name"] != "mjpeg")
        audio = next(s for s in streams if s["codec_type"] == "audio" and _lang(s) == "jpn")
        # Solo se cambia el contenedor: ni el vídeo ni el audio FLAC pierden calidad.
        acodec = ["-c:a", "copy"] if audio["codec_name"] in ("flac", "aac", "opus") else ["-c:a", "aac", "-b:a", "192k"]
        cmd = ["ffmpeg", "-v", "error", "-y", "-progress", "pipe:1", "-i", str(src),
               "-map", f"0:{video['index']}", "-map", f"0:{audio['index']}",
               "-c:v", "copy", *acodec, "-sn", "-dn", "-strict", "-2", "-movflags", "+faststart", str(tmp)]
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=NO_WINDOW)
        total, log = src.stat().st_size, []
        for line in p.stdout:
            if line.startswith("total_size="):
                try:
                    job["progress"] = min(0.99, int(line.split("=")[1]) / total)
                except ValueError:
                    pass
            elif "=" not in line:
                log.append(line.strip())
        if p.wait():
            raise RuntimeError(" ".join(log[-3:]) or "ffmpeg ha fallado")
        tmp.replace(out)
        _prune(ep)
        job.update(state="ready", progress=1)
    except Exception as e:  # se muestra en la interfaz
        tmp.unlink(missing_ok=True)
        job.update(state="error", error=str(e) or type(e).__name__)


def prepare(ep: int, retry: bool = False) -> dict:
    """Lanza (o consulta) la preparación del vídeo para el navegador."""
    with _lock:
        job = _jobs.get(ep)
        if job and (job["state"] == "working" or job["state"] == "error" and not retry):
            return dict(job)
        if cached_video(ep).exists():
            return {"state": "ready", "progress": 1}
        job = _jobs[ep] = {"state": "working", "progress": 0}
        threading.Thread(target=_remux, args=(ep, job), daemon=True).start()
        return dict(job)
