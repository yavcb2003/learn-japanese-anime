"""Genera subtítulos .ass por niveles, para VLC u otro reproductor.

Uso: python -m nihongo.exportar [--nivel ambos] [--capitulos 1 2 3] [--espanol]
"""
import argparse

import pysubs2

from .config import EXPORTS, video_files
from .kana import to_hira
from .subtitulos import episode, japanese_files

NIVELES = ("romaji", "ambos", "hiragana", "kana", "completo")


def _join(words, key):
    out = ""
    for w in words:
        piece = key(w)
        out += piece if w["t"] == "punct" or not out or out.endswith(("「", "『", "“")) else " " + piece
    return out


def render(line: dict, nivel: str) -> list[str]:
    ws = line["words"]
    rom = lambda: _join(ws, lambda w: w["r"])
    hira = lambda: _join(ws, lambda w: to_hira(w["k"]))
    return {"romaji": lambda: [rom()], "ambos": lambda: [rom(), hira()], "hiragana": lambda: [hira()],
            "kana": lambda: [_join(ws, lambda w: w["k"])], "completo": lambda: [line["text"]]}[nivel]()


def build(ep: int, nivel: str, espanol: bool = False) -> pysubs2.SSAFile:
    data = episode(ep)
    subs = pysubs2.SSAFile()
    subs.info.update(PlayResX="1920", PlayResY="1080")
    subs.styles["Default"] = pysubs2.SSAStyle(fontname="Yu Gothic UI", fontsize=68, bold=True, outline=4, shadow=0,
                                              marginv=50, alignment=pysubs2.Alignment.BOTTOM_CENTER)
    esc = lambda s: s.replace("{", "(").replace("}", ")")
    for c in data["cues"]:
        rows = []
        for line in c["lines"]:
            r = [esc(x) for x in render(line, nivel)]
            if nivel == "ambos":
                r[0] = r"{\fs46\c&H8CD7FF&}" + r[0] + r"{\r}"
            rows += r
        if espanol and c["es"]:
            rows.append(r"{\fs40\b0\c&HCCCCCC&}" + esc(c["es"]) + r"{\r}")
        o = data["offset"]
        subs.append(pysubs2.SSAEvent(start=int(max(0, c["start"] + o) * 1000), end=int(max(0, c["end"] + o) * 1000),
                                     text=r"\N".join(rows)))
    return subs


def main():
    p = argparse.ArgumentParser(description="Exporta subtítulos por niveles")
    p.add_argument("--nivel", choices=(*NIVELES, "todos"), default="todos")
    p.add_argument("--capitulos", type=int, nargs="*")
    p.add_argument("--espanol", action="store_true", help="añade la traducción debajo")
    a = p.parse_args()
    EXPORTS.mkdir(exist_ok=True)
    videos, ja = video_files(), japanese_files()
    for ep in a.capitulos or sorted(videos):
        if ep not in ja or ep not in videos:
            print(f"Capítulo {ep}: sin subtítulos japoneses, lo salto")
            continue
        for nivel in NIVELES if a.nivel == "todos" else (a.nivel,):
            out = EXPORTS / f"{videos[ep].stem}.{nivel}.ass"
            out.write_text(build(ep, nivel, a.espanol).to_string("ass"), encoding="utf-8-sig")
        print(f"Capítulo {ep}: ok")


if __name__ == "__main__":
    main()
