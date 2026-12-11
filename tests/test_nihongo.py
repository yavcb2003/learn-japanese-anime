"""uv run python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nihongo.config import episode_from_subtitle_name as ep
from nihongo.diccionario import lookup
from nihongo.japones import analyze
from nihongo.kana import furigana, romaji
from nihongo.subtitulos import clean_japanese, synchronize


def col(text, key):
    return " ".join(w[key] for w in analyze(text))


class Kana(unittest.TestCase):
    def test_romaji(self):
        for kana, rom in {"がっこう": "gakkou", "きょう": "kyou", "ラーメン": "rāmen", "こんや": "kon'ya", "マッチ": "matchi",
                          "パーティー": "pātī", "あっ": "a", "しゅんぽ": "shunpo", "つづく": "tsuzuku"}.items():
            self.assertEqual(romaji(kana), rom)

    def test_furigana(self):
        self.assertEqual(furigana("食べる", "たべる"), [["食", "た"], ["べる", ""]])
        self.assertEqual(furigana("ルキア", "ルキア"), [["ルキア", ""]])


class Frases(unittest.TestCase):
    def test_particulas(self):
        self.assertEqual(col("俺は学校へ行く", "r"), "ore wa gakkou e iku")

    def test_conjugacion_unida(self):
        self.assertEqual(col("ラーメンを食べていた", "s"), "ラーメン を 食べていた")

    def test_pasado_sonoro(self):
        self.assertEqual(col("ここで死んだ", "r"), "koko de shinda")
        self.assertEqual(col("本だ", "r"), "hon da")

    def test_alargamientos(self):
        self.assertEqual(col("してやるぜぇ", "r"), "shiteyaru zee")

    def test_nani(self):
        self.assertEqual(col("何をしてる", "k"), "なに を してる")

    def test_bleach(self):
        self.assertEqual(col("虚が出た", "k"), "ホロウ が でた")
        self.assertEqual(col("空虚だ", "k"), "くうきょ だ")


class Significados(unittest.TestCase):
    def first(self, text):
        (line,) = clean_japanese(text)
        w = analyze(line["text"])[0]
        hits = lookup(w["l"], w["n"], w["k"], 1, w["s"], w["pos"])
        return w, hits[0]

    def test_furigana_no_rompe_el_verbo(self):
        w, _ = self.first("憑(つ)いていた")
        self.assertEqual((w["s"], w["r"], w["l"]), ("憑いていた", "tsuiteita", "憑く"))

    def test_terminos_de_bleach(self):
        w, hit = self.first("破道の四 白雷(びゃくらい)！")
        self.assertEqual((w["s"], hit["src"]), ("破道", "Bleach"))

    def test_gritos(self):
        self.assertIn("Gemido", self.first("ううっ！")[1]["senses"][0])

    def test_coto(self):
        self.assertIn("cosa", self.first("ことだ")[1]["senses"][0])


class Limpieza(unittest.TestCase):
    def test_hablante_y_furigana(self):
        (line,) = clean_japanese("（朽木(くちき)ルキア）死神(しにがみ)だ")
        self.assertEqual(line["who"], "朽木ルキア")
        self.assertEqual(col(line["text"], "k"), "しにがみ だ")

    def test_efectos(self):
        self.assertEqual(clean_japanese("（悲鳴）"), [])
        self.assertEqual(clean_japanese("♪～"), [])

    def test_dos_personas(self):
        self.assertEqual([x["text"] for x in clean_japanese("－本当に？\n－うん")], ["本当に？", "うん"])


class Archivos(unittest.TestCase):
    def test_numero(self):
        for name, n in {"BLEACH.S01E001.死神になっちゃった日.WEBRip.Netflix.ja[cc].srt": 1, "BLEACH.S02E041.x.WEBRip.Netflix.ja[cc].srt": 41,
                        "Bleach S02E03.srt": 23, "Bleach - E012 - [TV].srt": 12, "[Grupo] Bleach - 07 [1080p][ABCD1234].ass": 7,
                        "Bleach 015.srt": 15}.items():
            self.assertEqual(ep(name), n, name)


class Sincronia(unittest.TestCase):
    def cues(self, shift=0, seed=7):
        import random
        rnd, t, out = random.Random(seed), 20.0, []
        for _ in range(150):
            t += rnd.uniform(0.3, 6)
            d = rnd.uniform(0.6, 4)
            out.append({"start": t + shift, "end": t + d + shift, "talk": True})
            t += d
        return out

    def test_corrige(self):
        es, ja = self.cues(), self.cues(-8)
        self.assertTrue(synchronize(ja, es)["ok"])
        self.assertAlmostEqual(ja[50]["start"], es[50]["start"], delta=0.15)

    def test_otro_capitulo_no_se_toca(self):
        es, ja = self.cues(), self.cues(seed=99)
        first = ja[0]["start"]
        self.assertFalse(synchronize(ja, es)["ok"])
        self.assertEqual(ja[0]["start"], first)


if __name__ == "__main__":
    unittest.main()
