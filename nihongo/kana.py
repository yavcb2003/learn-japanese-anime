"""Kana y rōmaji (Hepburn)."""
import re

KATA = re.compile(r"[ァ-ヺー]")
KANJI = re.compile(r"[一-鿿㐀-䶿々〆ヶ]")
JAPANESE = re.compile(r"[ぁ-ゖァ-ヺー一-鿿㐀-䶿々〆]")


def to_hira(s: str) -> str:
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


_ROWS = {
    "": "あいうえお", "k": "かきくけこ", "g": "がぎぐげご", "s": "さしすせそ", "z": "ざじずぜぞ",
    "t": "たちつてと", "d": "だぢづでど", "n": "なにぬねの", "h": "はひふへほ", "b": "ばびぶべぼ",
    "p": "ぱぴぷぺぽ", "m": "まみむめも", "r": "らりるれろ",
}
TABLE = {k: c + v for c, row in _ROWS.items() for k, v in zip(row, "aiueo")}
TABLE |= {
    "し": "shi", "ち": "chi", "つ": "tsu", "ふ": "fu", "じ": "ji", "ぢ": "ji", "づ": "zu", "や": "ya", "ゆ": "yu", "よ": "yo",
    "わ": "wa", "ゐ": "i", "ゑ": "e", "を": "o", "ん": "n", "ゔ": "vu",
    "ぁ": "a", "ぃ": "i", "ぅ": "u", "ぇ": "e", "ぉ": "o", "ゃ": "ya", "ゅ": "yu", "ょ": "yo", "ゎ": "wa", "ゕ": "ka", "ゖ": "ke",
}
for _k, _r in {"き": "ky", "ぎ": "gy", "し": "sh", "じ": "j", "ち": "ch", "ぢ": "j", "に": "ny", "ひ": "hy", "び": "by",
               "ぴ": "py", "み": "my", "り": "ry"}.items():
    for _y, _v in zip("ゃゅょ", "auo"):
        TABLE[_k + _y] = _r + _v
TABLE |= {  # combinaciones para palabras extranjeras
    "しぇ": "she", "じぇ": "je", "ちぇ": "che", "てぃ": "ti", "でぃ": "di", "とぅ": "tu", "どぅ": "du", "てゅ": "tyu", "でゅ": "dyu",
    "ふぁ": "fa", "ふぃ": "fi", "ふぇ": "fe", "ふぉ": "fo", "うぃ": "wi", "うぇ": "we", "うぉ": "wo", "いぇ": "ye",
    "ゔぁ": "va", "ゔぃ": "vi", "ゔぇ": "ve", "ゔぉ": "vo", "つぁ": "tsa", "つぇ": "tse", "つぉ": "tso", "くぁ": "kwa", "くぉ": "kwo",
}
_LONG = str.maketrans("aiueo", "āīūēō")
_SMALL = "ぁぃぅぇぉゃゅょゎ"


def morae(kana: str, particle: bool = False) -> list[list[str]]:
    """Divide en sílabas [kana, rōmaji]. Las partículas は/へ se leen wa/e."""
    if particle and kana in ("は", "へ"):
        return [[kana, "wa" if kana == "は" else "e"]]
    hira, out, i, pending = to_hira(kana), [], 0, ""
    while i < len(hira):
        c = hira[i]
        if c == "っ":
            pending += kana[i]
            i += 1
            continue
        if c == "ー" and out and not pending and out[-1][1][-1:] in tuple("aiueo"):
            out[-1][0] += kana[i]
            out[-1][1] = out[-1][1][:-1] + out[-1][1][-1].translate(_LONG)
            i += 1
            continue
        n = 2 if hira[i:i + 2] in TABLE and len(hira[i:i + 2]) == 2 else 1
        rom = TABLE.get(hira[i:i + n], "" if c == "ー" else {"・": "-", "〜": "~", "～": "~"}.get(c, hira[i:i + n]))
        if pending:
            if rom[:1].isalpha() and rom[0].isascii() and rom[0] not in "aiueo":
                rom = ("t" if rom.startswith("ch") else rom[0]) * len(pending) + rom
            else:  # っ sin consonante detrás: corte seco
                out.append([pending, ""])
                pending = ""
        if out and out[-1][0] in ("ん", "ン") and rom[:1] in tuple("aiueoy"):
            out[-1][1] = "n'"
        out.append([pending + kana[i:i + n], rom])
        pending = ""
        i += n
    if pending:
        out.append([pending, ""])
    return out


def romaji(kana: str, particle: bool = False) -> str:
    return "".join(r for _, r in morae(kana, particle))


def furigana(surface: str, reading: str) -> list[list[str]]:
    """Alinea la lectura solo sobre los kanji: 食べる/たべる → [[食,た],[べる,""]]."""
    if not KANJI.search(surface):
        return [[surface, ""]]
    runs = re.findall(r"[一-鿿㐀-䶿々〆ヶ0-9０-９]+|[^一-鿿㐀-䶿々〆ヶ0-9０-９]+", surface)
    pattern = "".join("(.+?)" if KANJI.search(r) or r[0].isdigit() else f"({re.escape(to_hira(r))})" for r in runs)
    m = re.fullmatch(pattern, to_hira(reading))
    if not m:
        return [[surface, reading]]
    out, pos = [], 0
    for run, g in zip(runs, m.groups()):
        kana = reading[pos:pos + len(g)]
        out.append([run, kana if KANJI.search(run) or run[0].isdigit() else ""])
        pos += len(g)
    return out
