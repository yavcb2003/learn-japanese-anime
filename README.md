# Anime Nihongo

Reproductor local para aprender japonés viendo anime.

Abres un capítulo y la página lo reproduce con los subtítulos japoneses y los españoles a la vez. Los japoneses se pueden ver en rōmaji, en kana o completos con furigana, y al pulsar una palabra sale su traducción en el diccionario.

## Requisitos

- Windows, con [uv](https://docs.astral.sh/uv/) instalado (instala Python y las dependencias solo).
- [ffmpeg](https://ffmpeg.org/) en el PATH (`winget install Gyan.FFmpeg`).
- Tus propios capítulos en `.mkv` (el nombre debe incluir `capítulo <número>`) con la pista de subtítulos en español.
- Los subtítulos japoneses en `.srt` o `.ass`. **No van incluidos en el repositorio.**

## Empezar

1. Copia `config.example.json` a `config.json` y pon en `video_dir` la carpeta de tus vídeos.
2. Copia los subtítulos japoneses a `subtitulos_ja/`, con el número de capítulo en el nombre (para Bleach: <https://jimaku.cc/entry/540>).
3. (Opcional) Crea el diccionario: descarga `jmdict-spa` y `jmdict-eng` de [jmdict-simplified](https://github.com/scriptin/jmdict-simplified/releases) y ejecuta `python -I scripts/crear_diccionario.py jmdict-spa.zip jmdict-eng.zip`.
4. Doble clic en `Iniciar.cmd`. Se abre el navegador en `http://127.0.0.1:8777`.

## Niveles (teclas 1 a 6)

| | Nivel | 虚が出た！ |
|---|---|---|
| 1 | Rōmaji | horou ga deta! |
| 2 | Rōmaji + hiragana | ほろう が でた！ con el rōmaji encima de cada sílaba |
| 3 | Hiragana | ほろう が でた！ |
| 4 | Hiragana + katakana | ホロウ が でた！ |
| 5 | Completo + furigana | 虚が出た！ con la lectura encima |
| 6 | Completo | 虚が出た！ |

El resto de teclas está en **Ajustes**.

## Otras cosas

- Subtítulos para VLC de todos los capítulos, en `exportados/`: `uv run python -m nihongo.exportar`
- Corregir cómo se lee un nombre: `nihongo/lecturas.json`
- Carpeta de los vídeos: `config.json`
- El programa guarda en `data/video/` una copia de los 3 últimos capítulos vistos (unos 2 GB cada uno). Los originales no se tocan.
- Tests: `uv run python -m unittest discover tests`

Diccionario: [JMdict](https://www.edrdg.org/jmdict/j_jmdict.html) (EDRDG, CC BY-SA), vía [jmdict-simplified](https://github.com/scriptin/jmdict-simplified).
Se regenera con `python -I scripts/crear_diccionario.py jmdict-spa.zip jmdict-eng.zip`.

## Licencia

El código está bajo licencia [MIT](LICENSE). El diccionario generado (JMdict) mantiene su licencia CC BY-SA. Los vídeos y subtítulos no forman parte del proyecto y son de sus autores.
