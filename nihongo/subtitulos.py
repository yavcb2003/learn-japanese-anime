"""Importa, limpia y sincroniza los subtítulos."""
import json
import re
import unicodedata
from pathlib import Path

import numpy as np
import pysubs2

from .config import DATA, SUBS_ES, SUBS_JA, episode_from_subtitle_name
from .japones import analyze, has_japanese, mark_inline, plain

OFFSETS = DATA / "desfases.json"
_HALF = re.compile(r"[｡-ﾟ０-９Ａ-Ｚａ-ｚ]+")
_SPEAKER = re.compile(r"^\s*[(（]([^()（）]{1,20})[)）]\s*")


# ---------- lectura ----------

def japanese_files() -> dict[int, Path]:
    out = {}
    for p in sorted(SUBS_JA.rglob("*")):
        if p.suffix.lower() in (".srt", ".ass", ".ssa", ".vtt"):
            ep = episode_from_subtitle_name(p.name)
            if ep is not None:
                out.setdefault(ep, p)
    return out


def _load(path: Path) -> pysubs2.SSAFile:
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = raw.decode("utf-16")
    else:
        for enc in ("utf-8-sig", "cp932", "euc_jp"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            text = raw.decode("utf-8", "replace")
    return pysubs2.SSAFile.from_string(text)


def clean_japanese(text: str) -> list[dict]:
    """Devuelve [{who, text}] sin etiquetas, efectos de sonido ni furigana entre paréntesis."""
    text = re.sub(r"\{[^}]*\}|<[^>]+>", "", text).replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    text = text.replace(chr(13), "")
    text = _HALF.sub(lambda m: unicodedata.normalize("NFKC", m[0]), text)
    text = re.sub(r"[​-‏‪-‮⁦-⁩﻿]", "", text)
    text = re.sub(r"[➡→⇒➨]", "", text)
    text = re.sub(r"[《》〈〉≪≫＜＞]", "", text)
    text = mark_inline(text)
    out: list[dict] = []
    for line in text.split("\n"):
        line = line.strip(" 　\t")
        who, new = "", not out
        if m := _SPEAKER.match(line):
            who, line, new = plain(m[1]), line[m.end():], True
        elif re.match(r"^[-－‐–—]\s*\S", line):
            line, new = re.sub(r"^[-－‐–—]\s*", "", line), True
        line = re.sub(r"[(（\[［][^()（）\[\]［］]*[)）\]］]", "", line).strip(" 　")
        if new:
            out.append({"who": who, "text": line})
        elif line:
            out[-1]["text"] = (out[-1]["text"] + "　" + line).strip("　")
    return [o for o in out if has_japanese(plain(o["text"]))]


def load_japanese(path: Path) -> list[dict]:
    cues: list[dict] = []
    for ev in sorted(_load(path), key=lambda e: (e.start, e.end)):
        if ev.is_comment or ev.end <= ev.start:
            continue
        lines = clean_japanese(ev.text)
        if not lines:
            continue
        last = cues[-1] if cues else None
        if last and abs(last["start"] - ev.start / 1000) < 0.05 and abs(last["end"] - ev.end / 1000) < 0.05:
            if lines != last["lines"]:
                last["lines"] += lines
        else:
            cues.append({"start": ev.start / 1000, "end": ev.end / 1000, "lines": lines})
    return cues


def load_spanish(ep: int) -> list[dict]:
    path = SUBS_ES / f"{ep:03d}.ass"
    if not path.exists():
        return []
    out = []
    for ev in sorted(_load(path), key=lambda e: e.start):
        tags = "".join(re.findall(r"\{[^}]*\}", ev.text))
        if ev.is_comment or ev.style == "OS" or ("\\b1" in tags and "\\i1" in tags):
            continue  # créditos y karaoke en rōmaji
        text = re.sub(r"\s+", " ", re.sub(r"\\[Nnh]", " ", re.sub(r"\{[^}]*\}", "", ev.text))).strip()
        if text:
            out.append({"start": ev.start / 1000, "end": ev.end / 1000, "text": text, "talk": "\\pos" not in tags})
    return out


# ---------- sincronización ----------
# Se compara cuándo habla la gente según el español (ya cuadrado con el vídeo) y según el japonés.

STEP = 0.05


def _mask(cues, n):
    a = np.zeros(n)
    for c in cues:
        a[max(0, int(c["start"] / STEP)):max(0, int(c["end"] / STEP))] = 1
    return a


def _best_shift(ja, es, center=0.0, window=90.0):
    """(desfase, parecido 0-1) que mejor encaja las dos listas."""
    n = int((max(c["end"] for c in ja + es) + 1) / STEP)
    size = 1 << (2 * n).bit_length()
    a, b = _mask(ja, n), _mask(es, n)
    a, b = a - a.mean(), b - b.mean()
    corr = np.fft.irfft(np.fft.rfft(b, size) * np.conj(np.fft.rfft(a, size)), size)
    shifts = np.arange(int((center - window) / STEP), int((center + window) / STEP) + 1)
    vals = corr[shifts % size]
    i = int(np.argmax(vals))
    return float(shifts[i] * STEP), float(vals[i] / ((np.linalg.norm(a) * np.linalg.norm(b)) or 1))


def _score_at(ja, es, shift):
    n = int((max(c["end"] for c in ja + es) + 1 + abs(shift)) / STEP)
    moved = [{"start": c["start"] + shift, "end": c["end"] + shift} for c in ja]
    lo, hi = moved[0]["start"] - 3, moved[-1]["end"] + 3
    i, j = max(0, int(lo / STEP)), int(hi / STEP)
    a, b = _mask(moved, n)[i:j], _mask(es, n)[i:j]
    a, b = a - a.mean(), b - b.mean()
    return float((a * b).sum() / ((np.linalg.norm(a) * np.linalg.norm(b)) or 1))


def synchronize(ja: list[dict], es: list[dict]) -> dict:
    """Ajusta los tiempos de `ja` (modifica la lista) y devuelve un resumen."""
    talk = [c for c in es if c["talk"]]
    if len(ja) < 10 or len(talk) < 10:
        return {"ok": False, "shift": 0.0, "score": 0.0}
    shift, score = _best_shift(ja, talk)
    if score < 0.28:  # no se parecen: mejor no tocar nada
        return {"ok": False, "shift": 0.0, "score": round(score, 2)}
    # Por tramos, por si hay cortes (opening, pausas publicitarias) de distinta duración.
    sections, cur = [], [ja[0]]
    for prev, c in zip(ja, ja[1:]):
        if c["start"] - prev["end"] > 15:
            sections.append(cur)
            cur = []
        cur.append(c)
    sections.append(cur)
    shifts = []
    for sec in sections:
        best = shift
        if len(sec) >= 12 and len(sections) > 1:
            base = _score_at(sec, talk, shift)
            cands = np.arange(shift - 20, shift + 20.01, 0.1)
            vals = [_score_at(sec, talk, s) for s in cands]
            i = int(np.argmax(vals))
            if vals[i] > base + 0.15 and vals[i] > 0.45:
                best = float(cands[i])
        shifts.append(best)
        for c in sec:
            c["start"] = round(max(0, c["start"] + best), 3)
            c["end"] = round(max(0, c["end"] + best), 3)
    ja.sort(key=lambda c: c["start"])
    return {"ok": True, "shift": round(shift, 2), "score": round(score, 2), "varied": max(shifts) - min(shifts) > 0.3}


# ---------- capítulo completo ----------

def offsets() -> dict:
    return json.loads(OFFSETS.read_text()) if OFFSETS.exists() else {}


def save_offset(ep: int, value: float) -> None:
    OFFSETS.write_text(json.dumps({**offsets(), str(ep): round(value, 2)}))


def _spanish_for(cue, es):
    hits = []
    for e in es:
        ov = min(cue["end"], e["end"]) - max(cue["start"], e["start"])
        if ov > 0.4 * min(e["end"] - e["start"], cue["end"] - cue["start"]):
            hits.append(e["text"])
    return " ".join(dict.fromkeys(hits))


def episode(ep: int) -> dict:
    es = load_spanish(ep)
    path = japanese_files().get(ep)
    result = {"ep": ep, "file": path.name if path else None, "offset": offsets().get(str(ep), 0.0),
              "sync": None, "cues": [], "es": es}
    if not path:
        return result
    cues = load_japanese(path)
    result["sync"] = synchronize(cues, es)
    for c in cues:
        c["es"] = _spanish_for(c, es)
        for line in c["lines"]:
            line["words"] = analyze(line["text"])
            line["text"] = plain(line["text"])
    result["cues"] = cues
    return result
