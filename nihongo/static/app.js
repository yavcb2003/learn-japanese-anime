"use strict";
const $ = id => document.getElementById(id);
const video = $("video"), stage = $("stage"), jaBox = $("ja"), esBox = $("es");

/** Crea un elemento. Todo el texto entra como texto, nunca como HTML. */
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k in el) el[k] = v;
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat(3).filter(k => k !== null && k !== undefined && k !== ""));
  return el;
}
async function api(path, method = "GET", body) {
  const r = await fetch("/api/" + path, {
    method, ...(body && { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } }),
  }).catch(() => { throw new Error("El programa está cerrado. Abre Iniciar.cmd y vuelve a probar."); });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "Error " + r.status);
  return r.json();
}
let toastTimer;
function toast(text) {
  $("toast").textContent = text;
  $("toast").classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $("toast").classList.remove("show"), 1600);
}

// ---------- ajustes ----------
const LEVELS = [
  ["romaji", "Rōmaji"], ["ambos", "Rōmaji + hiragana"], ["hiragana", "Hiragana"],
  ["kana", "Hiragana + katakana"], ["furigana", "Completo + furigana"], ["completo", "Completo"],
];
const S = Object.assign({
  level: "ambos", es: "pause", autopause: false, color: true, delay: 0, kataHelp: true, scale: 1, rate: 1, volume: 1, ep: 1, pos: {},
}, JSON.parse(localStorage.getItem("nihongo") || "{}"));
const save = () => localStorage.setItem("nihongo", JSON.stringify(S));

// ---------- estado ----------
let data = null, cueIdx = -1, shown = null, vocab = {}, loadId = 0, stopAt = null, helpTimer, seeking = false;
const off = () => data?.offset || 0;
const cueStart = c => c.start + off(), cueEnd = c => c.end + off();

// ---------- dibujar una frase ----------
const hira = s => s.replace(/[ァ-ヶ]/g, c => String.fromCharCode(c.charCodeAt(0) - 0x60));
const ruby = (base, top) => top ? h("ruby", {}, base, h("rt", {}, top)) : base;

function kataRuby(text) { // katakana con su hiragana encima
  return text.split(/([ァ-ヺ][ァ-ヺー・]*)/).filter(Boolean).map(p => ruby(p, /[ァ-ヺ]/.test(p) ? hira(p) : ""));
}
function wordNodes(w, level) {
  const punct = w.t === "punct";
  switch (level) {
    case "romaji": return [w.r];
    case "ambos": return punct ? [w.s] : w.m.map(([k, r]) => ruby(hira(k), r !== k ? r : ""));
    case "hiragana": return [hira(w.k)];
    case "kana": return S.kataHelp && !punct ? kataRuby(w.k) : [w.k];
    case "furigana": return w.f.flatMap(([t, r]) => r ? [ruby(t, r)] : S.kataHelp && !punct ? kataRuby(t) : [t]);
    default: return [w.s];
  }
}
function drawCue(c) {
  clearTimeout(helpTimer);
  jaBox.className = S.level === "romaji" ? "romaji" : "";
  jaBox.classList.toggle("color", S.color);
  if (!c) { jaBox.replaceChildren(); return; }
  const spaced = !["furigana", "completo"].includes(S.level);
  jaBox.replaceChildren(...c.lines.map(line => h("div", {},
    line.who ? h("span", { class: "who" }, line.who) : null,
    line.words.map((w, i) => {
      const next = line.words[i + 1], open = /[「『（]$/.test(w.s);
      const gap = spaced && next && !open && (next.t !== "punct" || /^[「『（]/.test(next.s));
      const cls = `w ${w.t}${gap ? " gap" : ""}${vocab[w.l]?.status === "learning" ? " saved" : ""}`;
      if (w.t === "punct") return h("span", { class: cls }, wordNodes(w, S.level));
      return h("span", { class: cls, onclick: e => openCard(w, line, c, e.currentTarget) }, wordNodes(w, S.level));
    }))));
  if (S.delay > 0 && !video.paused) { // modo reto: primero intenta leerlo tú
    jaBox.classList.add("wait");
    helpTimer = setTimeout(() => jaBox.classList.remove("wait"), S.delay * 1000);
  }
}
function drawEs() {
  const t = video.currentTime;
  let text = "";
  if (S.es === "always" || (S.es === "pause" && video.paused)) {
    text = shown ? shown.es : (data?.es || []).filter(e => e.start <= t && t < e.end).map(e => e.text).join(" ");
  }
  if (esBox.textContent !== text) esBox.textContent = text;
}

// ---------- bucle principal ----------
function findCue(t) { // última frase ya empezada
  const cs = data.cues;
  let lo = 0, hi = cs.length;
  while (lo < hi) { const m = (lo + hi) >> 1; cueStart(cs[m]) <= t ? lo = m + 1 : hi = m; }
  return lo - 1;
}
function tick() {
  requestAnimationFrame(tick);
  if (!data) return;
  const t = video.currentTime;
  if (stopAt !== null && t >= stopAt - 0.05 && !video.paused && !video.seeking) {
    stopAt = null;
    video.pause();
    return;
  }
  cueIdx = findCue(t);
  let c = data.cues[cueIdx] || null;
  if (c && t >= cueEnd(c)) c = null;
  // En pausa la última frase se queda en pantalla para poder estudiarla.
  if (video.paused && shown && c !== shown && Math.abs(t - cueEnd(shown)) < 0.4) c = shown;
  if (c !== shown) {
    shown = c;
    drawCue(c);
    if (c && S.autopause && !video.paused) stopAt = cueEnd(c);
  }
  drawEs();
  if (!seeking) $("seek").value = video.duration ? t / video.duration * 1000 : 0;
  $("time").textContent = `${fmt(t)} / ${fmt(video.duration)}`;
}
const fmt = s => isFinite(s) ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "0:00";

// ---------- controles ----------
function goCue(i) {
  const c = data?.cues[i];
  if (!c) return;
  closeCard();
  shown = null;
  stopAt = S.autopause ? cueEnd(c) : null;
  video.currentTime = Math.max(0, cueStart(c) + 0.01);
  video.play();
}
const hasCues = () => !!data?.cues.length;
const current = () => shown ? data.cues.indexOf(shown) : cueIdx;
function prevCue() { hasCues() ? goCue(Math.max(0, current() - 1)) : video.currentTime -= 5; }
function nextCue() { hasCues() ? goCue(current() + 1) : video.currentTime += 5; }
function repeatCue() { hasCues() ? goCue(Math.max(0, current())) : video.currentTime -= 5; }
function togglePlay() {
  if (!data) return;
  if (!video.paused) { video.pause(); return; }
  const c = data.cues[findCue(video.currentTime)];
  // Si seguimos tras una pausa automática, no hay que volver a parar en la misma frase.
  stopAt = S.autopause && c && video.currentTime < cueEnd(c) - 0.15 ? cueEnd(c) : null;
  closeCard();
  $("panel").hidden = true;
  video.play();
}
function setLevel(level) { S.level = level; save(); drawLevels(); drawCue(shown); }
function setRate(r) {
  S.rate = video.playbackRate = Math.min(1.5, Math.max(0.5, Math.round(r * 100) / 100));
  $("speed").textContent = S.rate + "×";
  save();
}
function setAuto(v) {
  S.autopause = v;
  if (!v) stopAt = null;
  $("autopause").classList.toggle("on", v);
  save();
  toast(v ? "Pausa al final de cada frase" : "Reproducción continua");
}
function cycleEs() {
  const o = ["hide", "pause", "always"];
  S.es = o[(o.indexOf(S.es) + 1) % 3];
  save();
  toast({ hide: "Español: oculto", pause: "Español: solo en pausa", always: "Español: siempre" }[S.es]);
}
let offTimer;
function nudge(d) {
  if (!hasCues()) return;
  data.offset = Math.round((off() + d) * 10) / 10;
  toast(`Ajuste de subtítulos: ${data.offset > 0 ? "+" : ""}${data.offset.toFixed(1)} s`);
  const { ep, offset } = data;
  clearTimeout(offTimer);
  offTimer = setTimeout(() => api(`episode/${ep}/offset`, "POST", { offset }).catch(e => toast(e.message)), 400);
}
function fullscreen() { document.fullscreenElement ? document.exitFullscreen() : stage.requestFullscreen(); }
function drawLevels() {
  $("levels").replaceChildren(...LEVELS.map(([id, name], i) =>
    h("button", { class: S.level === id ? "on" : "", onclick: () => setLevel(id) }, h("kbd", {}, String(i + 1)), name)));
}
$("seek").oninput = e => {
  seeking = true; stopAt = null;
  if (video.duration) video.currentTime = e.target.value / 1000 * video.duration;
};
$("seek").onchange = e => { seeking = false; e.target.blur(); };
$("play").onclick = togglePlay;
$("prev").onclick = prevCue;
$("next").onclick = nextCue;
$("repeat").onclick = repeatCue;
$("full").onclick = fullscreen;
$("autopause").onclick = () => setAuto(!S.autopause);
$("speed").onclick = () => setRate({ 1: 0.85, 0.85: 0.7, 0.7: 0.5 }[S.rate] || 1);
$("volume").oninput = e => { S.volume = video.volume = +e.target.value; save(); };
video.onclick = togglePlay;
video.onplay = () => $("play").textContent = "⏸";
video.onpause = () => {
  $("play").textContent = "▶";
  stage.classList.remove("idle");
  clearTimeout(helpTimer);
  jaBox.classList.remove("wait");
  remember();
};
function remember() { if (data && video.currentTime > 1) { S.pos[data.ep] = video.currentTime; save(); } }
setInterval(() => { if (!video.paused) remember(); }, 5000);

document.addEventListener("keydown", e => {
  if (e.ctrlKey || e.altKey || e.metaKey || e.target.tagName === "SELECT") return;
  const k = e.key.length === 1 ? e.key.toLowerCase() : e.key;
  if (e.target.type === "range" && k.startsWith("Arrow") && !["seek", "volume"].includes(e.target.id)) return;
  const act = {
    " ": togglePlay, ArrowLeft: prevCue, ArrowRight: nextCue, ArrowDown: repeatCue, r: repeatCue,
    p: () => setAuto(!S.autopause), e: cycleEs, f: fullscreen,
    "-": () => setRate(S.rate - 0.1), "+": () => setRate(S.rate + 0.1), ",": () => nudge(-0.1), ".": () => nudge(0.1),
    Escape: () => { closeCard(); $("panel").hidden = true; },
  }[k];
  if (act) { e.preventDefault(); act(); }
  else if (/^[1-6]$/.test(k)) { setLevel(LEVELS[k - 1][0]); toast(LEVELS[k - 1][1]); }
});
let idleTimer;
stage.addEventListener("mousemove", () => {
  stage.classList.remove("idle");
  clearTimeout(idleTimer);
  idleTimer = setTimeout(() => { if (!video.paused) stage.classList.add("idle"); }, 2500);
});

// ---------- ficha de palabra ----------
let cardId = 0;
function closeCard() {
  cardId++;
  $("card").hidden = true;
  document.querySelectorAll(".sel").forEach(e => e.classList.remove("sel"));
}
async function openCard(w, line, cue, el) {
  video.pause();
  closeCard();
  const id = cardId, meaning = h("div", {}, "Buscando…"), actions = h("div", { class: "actions" });
  el.classList.add("sel");
  $("card").replaceChildren(...[
    h("button", { class: "x ghost", onclick: closeCard, "aria-label": "Cerrar" }, "✕"),
    h("div", { class: "big", lang: "ja" }, w.f.map(([t, r]) => ruby(t, r))),
    h("div", {}, h("span", { class: "rom" }, w.r), w.k !== w.s ? ` · ${w.k}` : "", h("span", { class: "tag" }, ` · ${w.pos}`)),
    w.g ? h("div", { class: "note" }, w.g) : null,
    w.p?.length ? h("div", { class: "note" }, h("div", { class: "tag" }, "Cómo se forma"), h("b", { lang: "ja" }, w.l),
      w.p.map(p => h("div", {}, "+ ", h("b", { lang: "ja" }, p.s), p.g ? ` — ${p.g}` : ""))) : null,
    meaning, actions].filter(Boolean));
  $("card").hidden = false;
  if (["part", "aux"].includes(w.t) && w.g) { meaning.remove(); return; }
  let hits;
  try { hits = await api("lookup?" + new URLSearchParams({ lemma: w.l, norm: w.n, reading: w.k, surface: w.s, pos: w.pos })); }
  catch (e) { meaning.textContent = e.message; return; }
  if (id !== cardId) return;
  if (!hits.length) {
    meaning.textContent = w.t === "name" ? "Nombre propio." : "No está en el diccionario.";
    return;
  }
  meaning.replaceChildren(...hits.slice(0, 2).map(x => h("div", {},
    h("b", { lang: "ja" }, x.kanji || x.kana), x.kanji ? ` (${x.kana})` : "",
    x.src ? h("span", { class: "tag" }, ` · ${x.src}`) : x.lang === "en" ? h("span", { class: "tag" }, " · en inglés") : "",
    h("ol", {}, x.senses.map(s => h("li", {}, s))))));
  const x = hits[0], saved = vocab[w.l]?.status === "learning";
  const word = {
    lemma: w.l, reading: x.kana, meaning: x.senses.slice(0, 2).join(" / "),
    sentence: line.text, es: cue.es || "", ep: data.ep, status: "learning",
  };
  actions.append(
    h("button", { class: saved ? "" : "on", onclick: () => { saved ? dropWord(w.l) : keepWord(word); closeCard(); } },
      saved ? "Quitar de mis palabras" : "Guardar palabra"),
    h("button", { onclick: repeatCue }, "Oír la frase"));
}
async function keepWord(w) {
  try {
    await api("vocab", "POST", w);
    vocab[w.lemma] = w;
    toast(w.status === "known" ? "Marcada como sabida" : `Guardada: ${w.lemma}`);
    drawCue(shown);
  } catch (e) { toast(e.message); }
}
async function dropWord(lemma) {
  try {
    await api("vocab?" + new URLSearchParams({ lemma }), "DELETE");
    delete vocab[lemma];
    toast("Quitada");
    drawCue(shown);
  } catch (e) { toast(e.message); }
}

// ---------- paneles ----------
function panel(title, intro, ...kids) {
  video.pause();
  closeCard();
  $("panel").replaceChildren(
    h("button", { class: "x ghost", onclick: () => $("panel").hidden = true, "aria-label": "Cerrar" }, "✕"),
    h("h2", {}, title), h("p", {}, intro), ...kids.flat(2).filter(Boolean));
  $("panel").scrollTop = 0;
  $("panel").hidden = false;
}
const download = (href, text) => h("a", { href, download: "" }, h("button", { tabIndex: -1 }, text));

$("openWarm").onclick = async () => {
  if (!hasCues()) return toast("Este capítulo aún no tiene subtítulos japoneses");
  try {
    const ep = data.ep, list = await api(`episode/${ep}/warmup`);
    panel("Calentamiento", "Las palabras que más vas a oír en este capítulo. Intenta recordarlas antes de mirar.", list.map(w => {
      const word = status => ({
        lemma: w.lemma, reading: w.kana, meaning: w.senses.slice(0, 2).join(" / "), sentence: w.sentence, es: w.es, ep, status,
      });
      const reveal = h("button", {
        onclick: () => reveal.replaceWith(h("div", {}, h("div", { class: "rom" }, w.romaji), w.senses.slice(0, 3).join(" / "),
          w.lang === "en" ? h("span", { class: "tag" }, " (en inglés)") : "")),
      }, "¿Qué significa?");
      const row = h("div", { class: "item" },
        h("div", {}, h("b", { lang: "ja" }, w.lemma), w.kana !== w.lemma ? ` ${w.kana}` : "", h("span", { class: "tag" }, ` ×${w.count}`)),
        reveal,
        h("div", { class: "actions" },
          h("button", { class: "ghost", onclick: () => { keepWord(word("learning")); row.remove(); } }, "Guardar"),
          h("button", { class: "ghost", onclick: () => { keepWord(word("known")); row.remove(); } }, "Ya me la sé")));
      return row;
    }));
  } catch (e) { toast(e.message); }
};
$("openVocab").onclick = () => {
  const list = Object.values(vocab).filter(w => w.status === "learning").reverse();
  panel("Mis palabras", list.length ? `${list.length} guardadas.` : "Pulsa cualquier palabra de los subtítulos para guardarla aquí.",
    list.length ? h("div", { class: "actions" }, download("/api/vocab.txt", "Exportar a Anki")) : null,
    list.map(w => {
      const row = h("div", { class: "item" },
        h("div", {}, h("b", { lang: "ja" }, w.lemma), w.reading !== w.lemma ? ` ${w.reading}` : ""), h("div", {}, w.meaning),
        h("div", { class: "sent", lang: "ja" }, w.sentence), h("div", { class: "sent" }, w.es),
        h("button", { class: "ghost", onclick: () => { dropWord(w.lemma); row.remove(); } }, "Quitar"));
      return row;
    }));
};
$("openSettings").onclick = () => {
  const redraw = () => { save(); drawCue(shown); };
  const opt = (name, hint, ctl) => h("label", { class: "opt" }, h("span", {}, name, hint ? h("small", {}, hint) : null), ctl);
  const check = (key, name, hint) => opt(name, hint,
    h("input", { type: "checkbox", checked: S[key], onchange: e => { S[key] = e.target.checked; redraw(); } }));
  const choose = (key, items, num) => h("select", { onchange: e => { S[key] = num ? +e.target.value : e.target.value; redraw(); } },
    items.map(([v, t]) => h("option", { value: v, selected: S[key] === v }, t)));
  const size = h("input", { type: "range", min: 0.7, max: 1.6, step: 0.1, oninput: e => { S.scale = +e.target.value; applyScale(); save(); } });
  size.value = S.scale;
  const sync = data?.sync;
  const keys = [["Espacio", "Reproducir o pausar"], ["← →", "Frase anterior o siguiente"], ["R o ↓", "Repetir la frase"],
    ["1 – 6", "Nivel de lectura"], ["E", "Español: oculto, en pausa o siempre"], ["P", "Pausa por frase"], ["- +", "Velocidad"],
    [", .", "Adelantar o retrasar los subtítulos"], ["F", "Pantalla completa"]];
  panel("Ajustes", "Se guardan solos.",
    opt("Traducción al español", "Intenta entenderlo antes de mirar", choose("es", [["hide", "Oculta"], ["pause", "Solo en pausa"], ["always", "Siempre"]])),
    opt("Modo reto", "La ayuda de encima tarda en salir, para que leas tú primero",
      choose("delay", [[0, "Sin espera"], [1, "1 segundo"], [2, "2 segundos"], [3, "3 segundos"], [99, "Solo en pausa"]], true)),
    check("kataHelp", "Hiragana sobre el katakana", "En los niveles 4 y 5"),
    check("color", "Colores gramaticales", ""),
    h("div", { class: "legend" }, [["part", "partícula"], ["verb", "verbo"], ["adj", "adjetivo"], ["adv", "adverbio"], ["name", "nombre propio"]]
      .map(([c, t]) => h("span", { style: `color:var(--${c})` }, t))),
    opt("Tamaño de los subtítulos", "", size),
    h("h3", {}, "Sincronización"),
    h("p", {}, !data?.file ? "Sin subtítulos japoneses."
      : sync?.ok ? `Ajustada sola (${sync.shift > 0 ? "+" : ""}${sync.shift} s). Si notas desfase, usa las teclas , y .`
        : "No he podido ajustarla sola. Corrígela con las teclas , y ."),
    data?.file ? [h("h3", {}, "Llevar a VLC"), h("p", {}, "Descarga este capítulo como subtítulo normal."),
      h("div", { class: "actions" }, [["romaji", "Rōmaji"], ["ambos", "Rōmaji + hiragana"], ["hiragana", "Hiragana"],
        ["kana", "Hiragana + katakana"], ["completo", "Completo"]].map(([id, t]) => download(`/api/episode/${data.ep}/export/${id}`, t)))] : null,
    h("h3", {}, "Teclado"), h("dl", {}, keys.flatMap(([k, t]) => [h("dt", {}, k), h("dd", {}, t)])));
};
const applyScale = () => document.documentElement.style.setProperty("--scale", S.scale);

// ---------- cargar capítulo ----------
function message(...nodes) { $("message").replaceChildren(...nodes); $("message").hidden = !nodes.length; }
function begin(d, id) {
  data = d;
  video.src = "/video/" + d.ep;
  video.volume = S.volume;
  video.onloadedmetadata = () => {
    setRate(S.rate);
    const pos = S.pos[d.ep] || 0;
    if (pos > 5 && pos < video.duration - 20) video.currentTime = pos;
  };
  video.onerror = () => {
    if (id === loadId && video.error) message(h("h2", {}, "Este navegador no puede con el vídeo"),
      h("p", {}, "Los capítulos son H.264 de 10 bits y Opera o Firefox no siempre lo admiten. Abre el programa con Iniciar.cmd, que usa Chrome o Edge."),
      h("p", {}, video.error.message));
  };
  message();
  if (d.sync && !d.sync.ok) toast("Revisa la sincronización con las teclas , y .");
}
async function load(ep, withoutJapanese = false) {
  const id = ++loadId;
  remember();
  video.onerror = null;
  video.pause();
  video.removeAttribute("src");
  video.load();
  data = null; shown = null; stopAt = null;
  drawCue(null); esBox.textContent = ""; closeCard(); $("panel").hidden = true;
  S.ep = ep;
  save();
  const bar = h("progress", { max: 1 }), info = h("p", {}, "La primera vez puede tardar medio minuto.");
  message(h("h2", {}, `Preparando el capítulo ${ep}`), bar, info);
  try {
    const d = await api(`episode/${ep}`);
    if (id !== loadId) return;
    if (!d.cues.length && !withoutJapanese) {
      const { subsDir } = await api("episodes");
      if (id !== loadId) return;
      return message(
        h("h2", {}, d.file ? "Ese archivo no contiene texto japonés" : `Faltan los subtítulos japoneses del capítulo ${ep}`),
        h("p", {}, d.file || "Copia el archivo .srt o .ass, sin cambiarle el nombre, en esta carpeta:"),
        h("p", {}, h("code", {}, subsDir)),
        h("div", { class: "actions" },
          h("button", { class: "on", onclick: () => { listEpisodes(); load(ep); } }, "Ya está, volver a mirar"),
          h("button", { onclick: () => load(ep, true) }, "Ver sin japonés")));
    }
    for (;;) {
      const job = await api(`episode/${ep}/prepare`, "POST");
      if (id !== loadId) return;
      if (job.state === "error") throw new Error(job.error);
      if (job.state === "ready") break;
      if (job.progress) bar.value = job.progress;
      await new Promise(r => setTimeout(r, 400));
    }
    begin(d, id);
  } catch (e) {
    if (id === loadId) message(h("h2", {}, "Algo ha fallado"), h("p", {}, e.message),
      h("button", { onclick: async () => { await api(`episode/${ep}/prepare?retry=true`, "POST").catch(() => {}); load(ep); } }, "Reintentar"));
  }
}
async function listEpisodes() {
  const { episodes } = await api("episodes");
  $("episode").replaceChildren(...episodes.map(e =>
    h("option", { value: e.ep, selected: e.ep === S.ep }, `${e.ep}${e.ja ? "" : " · sin japonés"}`)));
  return episodes;
}
$("episode").onchange = e => { e.target.blur(); load(+e.target.value); };
window.addEventListener("beforeunload", remember);

(async () => {
  applyScale();
  drawLevels();
  $("volume").value = S.volume;
  $("speed").textContent = S.rate + "×";
  $("autopause").classList.toggle("on", S.autopause);
  requestAnimationFrame(tick);
  try {
    vocab = await api("vocab");
    const eps = await listEpisodes();
    if (!eps.length) return message(h("h2", {}, "No encuentro los vídeos"),
      h("p", {}, "Revisa «video_dir» en config.json y que el disco esté conectado."));
    load(eps.some(e => e.ep === S.ep) ? S.ep : eps[0].ep);
  } catch (e) { message(h("h2", {}, "No puedo hablar con el programa"), h("p", {}, e.message)); }
})();
