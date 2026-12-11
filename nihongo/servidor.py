"""Servidor local del reproductor."""
import csv
import io
import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from collections import Counter
from functools import lru_cache
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import subtitulos, video
from .config import CONFIG, DATA, DICT_DB, SUBS_ES, video_files
from .diccionario import lookup
from .exportar import NIVELES, build
from .kana import romaji

VOCAB = DATA / "vocabulario.json"
STATIC = Path(__file__).parent / "static"
_lock = threading.Lock()

app = FastAPI(title="Anime Nihongo", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def no_cache(request: Request, call_next):
    r = await call_next(request)
    if not request.url.path.startswith("/video/"):
        r.headers["Cache-Control"] = "no-store"
    return r


def _check(ep: int):
    if ep not in video_files():
        raise HTTPException(404, "No existe ese capítulo")


@lru_cache(maxsize=6)
def _episode_cached(ep, ja_key, es_key):
    return subtitulos.episode(ep)


def _episode(ep: int) -> dict:
    stat = lambda p: (str(p), p.stat().st_mtime) if p and p.exists() else None
    data = _episode_cached(ep, stat(subtitulos.japanese_files().get(ep)), stat(SUBS_ES / f"{ep:03d}.ass"))
    return {**data, "offset": subtitulos.offsets().get(str(ep), 0.0)}


@app.get("/api/episodes")
def episodes():
    ja = subtitulos.japanese_files()
    return {"episodes": [{"ep": n, "ja": n in ja} for n in video_files()],
            "subsDir": str(subtitulos.SUBS_JA), "dict": DICT_DB.exists()}


@app.get("/api/episode/{ep}")
def get_episode(ep: int):
    _check(ep)
    try:
        video.extract_spanish(ep)
    except Exception:
        pass  # sin español se puede ver igual
    return _episode(ep)


@app.post("/api/episode/{ep}/prepare")
def prepare(ep: int, retry: bool = False):
    _check(ep)
    return video.prepare(ep, retry)


@app.get("/video/{ep}")
def get_video(ep: int):
    path = video.cached_video(ep)
    if not path.exists():
        raise HTTPException(404)
    try:
        os.utime(path)  # cuenta como usado recientemente
    except OSError:
        pass
    return FileResponse(path, media_type="video/mp4")


class Offset(BaseModel):
    offset: float


@app.post("/api/episode/{ep}/offset")
def set_offset(ep: int, body: Offset):
    _check(ep)
    with _lock:
        subtitulos.save_offset(ep, max(-300.0, min(300.0, body.offset)))
    return {"ok": True}


@app.get("/api/lookup")
def get_lookup(lemma: str, norm: str = "", reading: str = "", surface: str = "", pos: str = ""):
    return lookup(lemma, norm, reading, surface=surface, pos=pos)


# ---------- vocabulario ----------

class Word(BaseModel):
    lemma: str
    reading: str = ""
    meaning: str = ""
    sentence: str = ""
    es: str = ""
    ep: int = 0
    status: str = "learning"  # learning | known


def _vocab() -> dict:
    return json.loads(VOCAB.read_text(encoding="utf-8")) if VOCAB.exists() else {}


def _save_vocab(v: dict):
    tmp = VOCAB.with_suffix(".tmp")
    tmp.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(VOCAB)


@app.get("/api/vocab")
def get_vocab():
    return _vocab()


@app.post("/api/vocab")
def add_vocab(w: Word):
    with _lock:
        v = _vocab()
        v[w.lemma] = {**w.model_dump(), "added": v.get(w.lemma, {}).get("added", time.time())}
        _save_vocab(v)
    return {"ok": True}


@app.delete("/api/vocab")
def del_vocab(lemma: str):
    with _lock:
        v = _vocab()
        v.pop(lemma, None)
        _save_vocab(v)
    return {"ok": True}


@app.get("/api/vocab.txt")
def vocab_anki():
    buf = io.StringIO()
    buf.write("#separator:tab\n#html:false\n#columns:Palabra\tLectura\tSignificado\tFrase\tTraducción\n")
    out = csv.writer(buf, delimiter="\t", lineterminator="\n")
    for w in _vocab().values():
        if w["status"] == "learning":
            out.writerow([w["lemma"], w["reading"], w["meaning"], w["sentence"], w["es"]])
    return Response(buf.getvalue().encode(), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="vocabulario_anki.txt"'})


_COMMON = set("する なる ある いる 居る 有る 言う 成る 為る ない 無い いい 良い よい こと 事 もの 物 の ん よう そう こう どう ここ それ これ あれ そこ".split())


@app.get("/api/episode/{ep}/warmup")
def warmup(ep: int):
    """Palabras más repetidas del capítulo que aún no te sabes."""
    _check(ep)
    vocab, count, sample = _vocab(), Counter(), {}
    for c in _episode(ep)["cues"]:
        for line in c["lines"]:
            for w in line["words"]:
                known = vocab.get(w["l"], {}).get("status") == "known"
                if w["t"] in ("noun", "verb", "adj", "adv") and w["l"] not in _COMMON and not known and len(w["k"]) > 1:
                    count[w["l"]] += 1
                    sample.setdefault(w["l"], (w, line["text"], c["es"]))
    out = []
    for lemma, n in count.most_common(60):
        w, sentence, es = sample[lemma]
        hits = lookup(lemma, w["n"], w["k"], 1, w["s"], w["pos"])
        if hits:
            out.append({"lemma": lemma, "count": n, "sentence": sentence, "es": es, "romaji": romaji(hits[0]["kana"]), **hits[0]})
        if len(out) == 15:
            break
    return out


@app.get("/api/episode/{ep}/export/{nivel}")
def export(ep: int, nivel: str, espanol: bool = False):
    _check(ep)
    if nivel not in NIVELES:
        raise HTTPException(404)
    text = build(ep, nivel, espanol).to_string("ass")
    return Response(text.encode("utf-8-sig"), media_type="text/x-ssa",
                    headers={"Content-Disposition": f'attachment; filename="Bleach_{ep:02d}_{nivel}.ass"'})


app.mount("/", StaticFiles(directory=STATIC, html=True))


def open_browser(url: str) -> None:
    """Abre Chrome o Edge en ventana propia: Opera no decodifica H.264 de 10 bits."""
    for exe in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
        for base in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
            path = Path(os.environ.get(base, "")) / exe
            if path.is_absolute() and path.exists():
                subprocess.Popen([str(path), f"--app={url}", "--start-maximized"])
                return
    webbrowser.open(url)


def _who_is_on(url: str) -> str:
    """«nadie», «nosotros» u «otro» programa en ese puerto."""
    try:
        with urllib.request.urlopen(url + "/api/episodes", timeout=2) as r:
            return "nosotros" if "subsDir" in json.load(r) else "otro"
    except urllib.error.HTTPError:
        return "otro"
    except urllib.error.URLError:
        return "nadie"
    except Exception:
        return "otro"


def main():
    port = int(os.environ.get("NIHONGO_PORT") or CONFIG["port"])
    url = f"http://127.0.0.1:{port}"
    browser = not os.environ.get("NIHONGO_NO_BROWSER")
    who = _who_is_on(url)
    if who == "otro":
        raise SystemExit(f"Otro programa usa el puerto {port}. Cambia 'port' en config.json.")
    if who == "nosotros":
        print("Ya estaba en marcha.")
        if browser:
            open_browser(url)
        return
    if browser:
        threading.Timer(1.5, open_browser, [url]).start()
    print(f"Anime Nihongo en {url}  (cierra esta ventana para salir)")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
