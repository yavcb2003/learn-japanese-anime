"""Crea data/diccionario.sqlite a partir de los zips de JMdict (spa y eng).

Uso: python -I scripts/crear_diccionario.py jmdict-spa.zip jmdict-eng.zip
Descarga: https://github.com/scriptin/jmdict-simplified/releases
"""
import json
import sqlite3
import sys
import zipfile
from pathlib import Path


def words(path):
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.endswith(".json"))
        return json.loads(z.read(name))["words"]


def glosses(w, n=4):
    out = []
    for s in w["sense"]:
        g = "; ".join(x["text"] for x in s["gloss"][:4])
        if g and g not in out:
            out.append(g)
    return out[:n]


spa, eng = sys.argv[1:3]
db = Path(__file__).resolve().parent.parent / "data" / "diccionario.sqlite"
db.parent.mkdir(exist_ok=True)
db.unlink(missing_ok=True)
spanish = {w["id"]: glosses(w) for w in words(spa)}
con = sqlite3.connect(db)
con.executescript("""
CREATE TABLE entry(id TEXT PRIMARY KEY, kanji TEXT, kana TEXT, spa TEXT, eng TEXT, common INT);
CREATE TABLE form(form TEXT, id TEXT, kana INT, uk INT);
""")
for w in words(eng):
    common = any(x["common"] for x in w["kanji"] + w["kana"])
    uk = any("uk" in s["misc"] for s in w["sense"][:1]) or not w["kanji"]
    con.execute("INSERT INTO entry VALUES(?,?,?,?,?,?)", (
        w["id"], w["kanji"][0]["text"] if w["kanji"] else "", w["kana"][0]["text"] if w["kana"] else "",
        json.dumps(spanish.get(w["id"], []), ensure_ascii=False), json.dumps(glosses(w), ensure_ascii=False), common))
    con.executemany("INSERT INTO form VALUES(?,?,0,?)", [(x["text"], w["id"], uk) for x in w["kanji"]])
    con.executemany("INSERT INTO form VALUES(?,?,1,?)", [(x["text"], w["id"], uk) for x in w["kana"]])
con.execute("CREATE INDEX form_i ON form(form)")
con.commit()
print(con.execute("SELECT count(*), sum(spa<>'[]') FROM entry").fetchone())
