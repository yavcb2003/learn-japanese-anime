"""Significados: primero el glosario propio (glosario.json); si no, JMdict (español, o inglés si no hay)."""
import json
import re
import sqlite3
from pathlib import Path

from .config import DICT_DB
from .kana import KANJI, to_hira

_G = json.loads((Path(__file__).parent / "glosario.json").read_text(encoding="utf-8"))
BLEACH, COMMON, EXCLAMATIONS = _G["bleach"], _G["comunes"], _G["exclamaciones"]


def _jmdict(lemma: str, norm: str, reading: str, limit: int) -> list[dict]:
    if not DICT_DB.exists():
        return []
    con = sqlite3.connect(f"file:{DICT_DB.as_posix()}?mode=ro", uri=True)
    try:
        # Entradas que también se escriben como la forma normalizada (こと → 事): son la palabra correcta.
        same_norm = {r[0] for r in con.execute("SELECT id FROM form WHERE form=?", (norm,))} if KANJI.search(norm) else set()
        for form in dict.fromkeys(f for f in (lemma, norm, to_hira(lemma), to_hira(norm)) if f):
            rows = con.execute(
                "SELECT e.id,e.kanji,e.kana,e.spa,e.eng,e.common,max(f.uk) FROM form f JOIN entry e ON e.id=f.id "
                "WHERE f.form=? GROUP BY e.id", (form,)).fetchall()
            if not rows:
                continue
            is_kana = not KANJI.search(form)
            stem = to_hira(reading)[:1]

            def rank(r):
                return (bool(stem) and to_hira(r[2])[:1] != stem,
                        bool(same_norm) and r[0] not in same_norm,
                        is_kana and not same_norm and not r[6],
                        not r[5], r[3] == "[]", len(r[2]))

            out = []
            for r in sorted(rows, key=rank)[:limit]:
                spa, eng = json.loads(r[3]), json.loads(r[4])
                out.append({"kanji": r[1], "kana": r[2], "senses": spa or eng, "lang": "es" if spa else "en"})
            return out
        return []
    finally:
        con.close()


def squeeze(s: str) -> str:
    """Reduce un grito a lo esencial: ああーっ → あ, ハハハッ → は, ぐあっ → ぐあ."""
    s = re.sub(r"[っー〜～ぁぃぅぇぉ]", "", to_hira(s))
    s = re.sub(r"(.)\1+", r"\1", s)
    return re.sub(r"^(..)\1+.?$", r"\1", s)


def lookup(lemma: str, norm: str = "", reading: str = "", limit: int = 3, surface: str = "", pos: str = "") -> list[dict]:
    """`reading` es la lectura (kana) de la palabra tal como sale en la frase; `pos`, su tipo («verbo»…)."""
    surface = surface or lemma

    def own(senses, src=""):
        return {"kanji": lemma if KANJI.search(lemma) else "", "kana": reading or lemma, "senses": senses, "lang": "es", "src": src}

    if re.fullmatch(r"[0-9０-９]+", lemma):
        return [own(["Número."])]
    for key in (surface, lemma):
        if key in BLEACH:
            return [own([BLEACH[key]], "Bleach")]

    kana_only = not KANJI.search(surface)
    if kana_only and pos != "partícula" and (pos == "interjección" or surface.endswith(("っ", "ッ"))):
        if lemma in COMMON:
            return [own(COMMON[lemma])]
        base = squeeze(surface)
        if base in EXCLAMATIONS:
            return [own([EXCLAMATIONS[base]])]

    hits = _jmdict(lemma, norm, reading, limit)
    if lemma in COMMON:
        # Se aprovecha la forma de diccionario de JMdict, pero con el significado revisado.
        base = {k: hits[0][k] for k in ("kanji", "kana")} if hits and pos != "nombre" else {}
        if base and to_hira(lemma) not in (to_hira(base["kana"]), base["kanji"]):
            base = {"kanji": "", "kana": lemma} if kana_only else {}
        return [{**own(COMMON[lemma]), **base}]
    if not hits and pos == "interjección":
        return [own(["Exclamación, risa o sonido."])]
    return hits
