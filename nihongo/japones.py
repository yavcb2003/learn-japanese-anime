"""Convierte una frase japonesa en palabras con todas sus lecturas."""
import json
import re
from functools import lru_cache
from pathlib import Path

from sudachipy import Dictionary, SplitMode

from .gramatica import AUXILIARES, COPULAS, PARTICULAS, POS_ES
from .kana import JAPANESE, KANJI, furigana, morae, to_hira

READINGS: dict[str, str] = json.loads((Path(__file__).parent / "lecturas.json").read_text(encoding="utf-8"))
_forced = sorted((w for w in READINGS if len(w) > 1), key=len, reverse=True)
_FORCED_RE = re.compile("|".join(map(re.escape, _forced)))

# «朽木(くちき)» se guarda como  朽木くちき  mientras se limpia la línea.
_A, _B, _C = "", "", ""
_MARK = re.compile(f"{_A}(.+?){_B}(.+?){_C}")
_INLINE = re.compile(r"([一-鿿㐀-䶿々〆]+)[(（]([ぁ-ゖァ-ヺー・]+)[)）]")

_te_aux = {"いる", "居る", "しまう", "仕舞う", "おく", "置く", "みる", "見る", "くる", "来る", "いく", "行く", "くれる", "呉れる",
           "もらう", "貰う", "やる", "遣る", "あげる", "上げる", "ある", "有る", "くださる", "下さる", "ほしい", "欲しい", "いただく"}
_attach_particles = {"て", "で", "ば", "ちゃ", "じゃ", "たり", "だり", "ながら"}
_SPECIAL = {"こんにちは", "こんばんは"}
_PUNCT = dict(zip("。、！？「」『』（）・〜～…　", ".,!?“”“”()·~~… "))
_TAILS = set("ぁぃぅぇぉっゃゅょァィゥェォッャュョー")
_FORMS = {"意志推量形": "Propuesta o intención: «vamos a…», «voy a…».", "命令形": "Imperativo: es una orden."}
_NANI_BEFORE = {"を", "が", "も", "は", "か", "より", "し", "する", "さ", "やっ"}


@lru_cache(maxsize=1)
def _tokenizer():
    return Dictionary().tokenizer()


def _tokens(text):
    return list(_tokenizer().tokenize(text, SplitMode.C))


def _split_inline(m: re.Match) -> str:
    """Decide cuántos kanji de los que preceden al paréntesis lleva la lectura."""
    run, reading = m[1], m[2]
    toks = _tokens(run)
    if len(toks) > 1:
        suffixes = ["".join(t.surface() for t in toks[i:]) for i in range(len(toks))]
        reads = [to_hira("".join(t.reading_form() for t in toks[i:])) for i in range(len(toks))]
        hit = [s for s, r in zip(suffixes, reads) if r == to_hira(reading)]
        fits = [s for s in suffixes if len(s) <= len(reading)]
        base = (hit or fits or suffixes)[0]
    else:
        base = run
    return f"{run[:len(run) - len(base)]}{_A}{base}{_B}{reading}{_C}"


def mark_inline(text: str) -> str:
    return _INLINE.sub(_split_inline, text)


def plain(text: str) -> str:
    return _MARK.sub(r"\1", text)


def _spans(text: str):
    """Texto sin marcas y sus lecturas conocidas: (texto, [(inicio, fin, lectura)])."""
    out, spans, pos = "", [], 0
    for m in _MARK.finditer(text):
        out += text[pos:m.start()]
        spans.append((len(out), len(out) + len(m[1]), m[2]))
        out += m[1]
        pos = m.end()
    out += text[pos:]
    for m in _FORCED_RE.finditer(out):
        if all(m.end() <= x or m.start() >= y for x, y, _ in spans):
            spans.append((m.start(), m.end(), READINGS[m[0]]))
    return out, sorted(spans)


def _fit(toks, span):
    """Cómo encaja una lectura con las palabras detectadas: lista de palabras, (palabra, trozo) o None."""
    x, y, _ = span
    inside = [t for t in toks if t.begin() < y and t.end() > x]
    if inside and inside[0].begin() == x and inside[-1].end() == y:
        return inside
    if len(inside) == 1:  # kanji con su terminación: 憑(つ)い
        pos = inside[0].begin()
        for i, (chunk, r) in enumerate(furigana(inside[0].surface(), to_hira(inside[0].reading_form()))):
            if r and (pos, pos + len(chunk)) == (x, y):
                return inside[0], i
            pos += len(chunk)
    return None


def _token(t, reading=None) -> dict:
    s, pos, lemma = t.surface(), t.part_of_speech(), t.dictionary_form()
    if lemma == "だ" and pos[4] == "助動詞-タ":  # 死んだ: es el pasado た, no la cópula
        lemma = "た"
    r = reading or READINGS.get(s) or (to_hira(t.reading_form()) or s if KANJI.search(s) else s)
    return {"s": s, "r": r, "pos": pos, "lemma": lemma, "norm": t.normalized_form()}


def _compound(text: str, reading: str) -> dict:
    """Palabra con lectura conocida que el analizador no reconoce como una sola."""
    toks = _tokens(text)
    if len(toks) == 1:
        return _token(toks[0], reading)
    return {"s": text, "r": reading, "pos": ("名詞", "固有名詞", "*", "*", "*", "*"), "lemma": text, "norm": text}


def _read(text: str, spans) -> list[dict]:
    toks = _tokens(text)
    for x, y, r in spans:  # si una lectura parte una palabra por la mitad, se corta la frase ahí
        if _fit(toks, (x, y, r)) is None and (x, y) != (0, len(text)):
            before = [sp for sp in spans if sp[1] <= x]
            after = [(p - y, q - y, z) for p, q, z in spans if p >= y]
            return _read(text[:x], before) + [_compound(text[x:y], r)] + _read(text[y:], after)
    fixed, skip = {}, set()
    for x, y, r in spans:
        fit = _fit(toks, (x, y, r))
        if isinstance(fit, list):
            fixed[fit[0].begin()] = _token(fit[0], r) if len(fit) == 1 else _compound(text[x:y], r)
            skip |= {t.begin() for t in fit[1:]}
        elif fit:
            t, i = fit
            base = fixed.get(t.begin(), {}).get("r") or to_hira(t.reading_form())
            chunks = furigana(t.surface(), base)
            chunks[i][1] = r
            fixed[t.begin()] = _token(t, "".join(z or c for c, z in chunks))
    out = []
    for t in toks:
        if not t.surface().strip():
            out.append(None)  # espacio: corta la palabra
        elif t.begin() not in skip:
            out.append(fixed.get(t.begin()) or _token(t))
    return out


def _raw(text: str) -> list[dict]:
    out = _read(*_spans(text))
    for tok, nxt in zip(out, out[1:] + [None]):
        if tok and tok["s"] == "何":  # なに delante de を/が/も…; なん delante de だ/で/の…
            end = nxt is None or nxt["pos"][0] == "補助記号"
            tok["r"] = "なに" if end or nxt["s"] in _NANI_BEFORE or nxt["pos"][0] == "動詞" else "なん"
    return out


def _joins(group: list[dict], tok: dict) -> bool:
    """¿Este trozo forma parte de la palabra anterior? (食べ+て+い+た → una palabra)"""
    head, prev, p0, p1 = group[0]["pos"][0], group[-1], tok["pos"][0], tok["pos"][1]
    if tok["s"] in _TAILS:  # alargamientos sueltos: ぜぇ, このっ
        return prev["pos"][0] != "補助記号" or JAPANESE.search(prev["s"]) is not None
    if prev["pos"][0] == "接頭辞" and p0 not in ("補助記号", "助詞"):
        return True
    if p0 == "接尾辞":
        return prev["pos"][0] not in ("補助記号", "助詞")
    inflected = head in ("動詞", "形容詞", "助動詞") or any(t["pos"][0] == "動詞" for t in group)
    if not inflected:
        return False
    if p0 == "助動詞":
        # «行くだろう», «高いです»: la cópula va aparte; su conjugación, no.
        if tok["lemma"] in ("だ", "です", "らしい", "みたい"):
            return prev["lemma"] in ("だ", "です")
        return True
    if p0 == "助詞":
        return head != "助動詞" and p1 == "接続助詞" and tok["s"] in _attach_particles
    if p0 in ("動詞", "形容詞"):
        after_te = prev["s"] in ("て", "で") and prev["pos"][1] == "接続助詞"
        if after_te and (tok["lemma"] in _te_aux or tok["norm"] in _te_aux):
            return True
        return (tok["lemma"] in ("ない", "無い") or tok["norm"] in ("ない", "無い")) and prev["s"].endswith(("く", "じゃ"))
    return False


def _kind(tok) -> str:
    p0, p1 = tok["pos"][0], tok["pos"][1]
    if p0 in ("補助記号", "記号", "空白") and not JAPANESE.search(tok["s"]):
        return "punct"
    if p1 == "固有名詞":
        return "name"
    return {"名詞": "noun", "代名詞": "noun", "動詞": "verb", "助動詞": "aux", "助詞": "part",
            "形容詞": "adj", "形状詞": "adj", "連体詞": "adj", "副詞": "adv"}.get(p0, "other")


def _word(group: list[dict]) -> dict:
    head = next((t for t in group if t["pos"][0] not in ("接頭辞",)), group[0])
    surface = "".join(t["s"] for t in group)
    kana = "".join(t["r"] for t in group)
    kind = _kind(head)
    is_particle = kind == "part"
    mor = morae(kana, is_particle)
    if kana in _SPECIAL:
        mor = [[k, ("wa" if i == len(mor) - 1 else r)] for i, (k, r) in enumerate(mor)]
    segs = [seg for t in group for seg in furigana(t["s"], t["r"])]
    w = {"s": surface, "f": segs, "k": kana, "m": mor, "r": "".join(r for _, r in mor),
         "t": kind, "l": head["lemma"], "n": head["norm"]}
    w["pos"] = POS_ES.get(head["pos"][0], "")
    if kind == "punct":
        w["r"] = "".join(_PUNCT.get(c, c) for c in surface)
    if kind == "name":
        w["pos"] = "nombre propio"
    if is_particle and head["lemma"] in PARTICULAS:
        w["g"] = PARTICULAS[head["lemma"]]
    if kind == "aux":
        w["g"] = COPULAS.get(surface) or AUXILIARES.get(head["lemma"], "")
    if kind in ("verb", "adj") and len(group[-1]["pos"]) > 5 and "g" not in w:
        for form, note in _FORMS.items():
            if group[-1]["pos"][5].startswith(form):
                w["g"] = note
    if len(group) > 1 and kind in ("verb", "adj", "aux"):
        i = group.index(head)
        w["p"] = [{"s": t["s"], "l": t["lemma"],
                   "g": AUXILIARES.get(t["lemma"]) or AUXILIARES.get(t["norm"], "")} for t in group[i + 1:]]
    return w


@lru_cache(maxsize=20000)
def _analyze(text: str) -> tuple:
    groups: list[list[dict]] = []
    start_new = True
    for tok in _raw(text):
        if tok is None:
            start_new = True
            continue
        if not start_new and _joins(groups[-1], tok):
            groups[-1].append(tok)
        else:
            groups.append([tok])
        start_new = False
    return tuple(_word(g) for g in groups)


def analyze(text: str) -> list[dict]:
    """Palabras de la frase (admite las marcas de mark_inline)."""
    return list(_analyze(text))


def has_japanese(text: str) -> bool:
    return bool(JAPANESE.search(text))
