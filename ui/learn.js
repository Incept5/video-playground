// The animated guide of the video playground: 9 chapters, each a short script of captions and moves on a stage of
// 960 x 520 that looks like the playground. No build step, no library. ?ch=N opens chapter N, ?speed=4 is for tests.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const h = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;
    else if (k === "html") e.innerHTML = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat(Infinity)) if (k != null && k !== false) e.append(k.nodeType ? k : String(k));
  return e;
};
const TC = t => `var(--t-${t}, #888)`;
const CAT = { core: "TEXT", media: "VIDEO", voice: "AUDIO", academy: "WORKSPACE" };

const stage = $("#stage"), frame = $("#frame"), cap = $("#caption");
const W = 960, H = 520;
const qs = new URLSearchParams(location.search);
const P = { ch: 0, playing: true, speed: Number(qs.get("speed")) || Number(localStorage.getItem("learnSpeed")) || 1, token: 0, vt: 0, skipping: false, total: 0, measured: "", seen: new Set(JSON.parse(localStorage.getItem("learnChapters") || "[]")) };

function fit() {
  const k = Math.min(frame.clientWidth / W, frame.clientHeight / H);
  stage.style.transform = `scale(${k})`;
  stage.style.left = (frame.clientWidth - W * k) / 2 + "px"; stage.style.top = (frame.clientHeight - H * k) / 2 + "px";
}
new ResizeObserver(fit).observe(frame);

// ------------------------------------------------------------------ time

// 1 clock for a chapter: P.vt, in milliseconds at normal speed. It moves with the real time × the speed, and not
// when the guide is paused. wait(ms) waits until the clock reaches a time; each move of the animation uses it. To
// jump in a chapter (the slider), the chapter starts again and the clock jumps from wait to wait, with nothing shown
// and no sound, up to the chosen time; then it plays from there. The same jump to the end measures the chapter.
class Cancel extends Error {}
const Q = [];   // the waits: {t, res, rej}
function wait(ms) { return new Promise((res, rej) => Q.push({ t: P.vt + Math.max(0, ms), res, rej })); }
function cancelAll() { for (const e of Q.splice(0)) e.rej(new Cancel()); }
const nextTask = (() => { const ch = new MessageChannel(), fns = []; ch.port1.onmessage = () => fns.shift()?.(); return () => new Promise(r => { fns.push(r); ch.port2.postMessage(0); }); })();
function release() {
  Q.sort((a, b) => a.t - b.t);
  while (Q.length && Q[0].t <= P.vt) Q.shift().res();
}
async function jump(to) {   // run the chapter with no time up to the time `to` (Infinity: to its end)
  const my = P.token; P.skipping = true; stage.classList.add("skipping");
  try {
    for (;;) {
      await nextTask(); await nextTask();   // let each move that a wait started go to its next wait
      if (my !== P.token) return;
      Q.sort((a, b) => a.t - b.t);
      if (!Q.length) break;
      if (Q[0].t > to) { P.vt = to; break; }
      P.vt = Math.max(P.vt, Q[0].t); Q.shift().res();
    }
  } finally { if (my === P.token) { P.skipping = false; requestAnimationFrame(() => requestAnimationFrame(() => stage.classList.remove("skipping"))); } }
}
let lastTick = performance.now();
setInterval(() => {
  const now = performance.now(), dt = Math.min(250, now - lastTick); lastTick = now;
  if (!P.skipping && P.playing) { P.vt += dt * P.speed; release(); }
  syncAudio(); showTime();
}, 30);
const readMs = text => 1400 + text.split(/\s+/).length * 330;

// The voice: 1 clip for each caption, made by `python3 -m playground narrate` with the voice of the academy pipeline.
// The key of a clip is FNV-1a over the code points of the caption; playground/narrate.py computes the same key.
const VO = { clips: {}, on: localStorage.getItem("learnVoice") !== "off", audio: new Audio() };
VO.audio.preservesPitch = true;
function clipKey(text) { let h = 0x811c9dc5; for (const ch of text) h = Math.imul(h ^ ch.codePointAt(0), 0x01000193) >>> 0; return h.toString(16).padStart(8, "0"); }
// A cue starts a move when the voice says a word: [word, function]. The time of each word comes from Whisper
// (words in index.json). With no voice, or a word that Whisper wrote differently, the time is the place of the word
// in the caption. The cues of 1 caption are in the order of the words.
const US_UK = { gray: "grey", color: "colour", colors: "colours" };
const norm = w => { w = w.toLowerCase().replace(/[^a-z0-9]/g, ""); return US_UK[w] || w; };
function cueList(text, cues, clip, seconds) {
  const ws = (clip?.words || []).map(([w, t]) => [norm(w), t]), toks = text.split(/\s+/).map(norm);
  let i = 0, j0 = 0;
  return cues.map(([word, fn]) => {
    const target = norm(word); let t = null;
    for (let j = i; j < ws.length; j++) if (ws[j][0] === target) { t = ws[j][1]; i = j + 1; break; }
    if (t == null) { let k = toks.indexOf(target, j0); if (k < 0) k = j0; j0 = k + 1; t = k / Math.max(1, toks.length) * seconds; }
    return { t, fn, done: false };
  });
}
function fire(q) {
  if (q.done) return; q.done = true;
  try { const r = q.fn(); if (r && r.catch) r.catch(e => { if (!(e instanceof Cancel)) console.error(e); }); } catch (e) { console.error(e); }
}
function schedule(list) { for (const q of list) wait(q.t * 1000).then(() => fire(q), () => {}); }
// The audio follows the clock: it plays the clip of VO.cur from (clock − start of the clip), and is put right if it
// is more than 0.3 seconds away from the clock.
function syncAudio() {
  const a = VO.audio, c = VO.cur;
  if (!c || P.skipping || !P.playing || !VO.on) { if (!a.paused) a.pause(); return; }
  const want = (P.vt - c.start) / 1000;
  if (want < 0 || want >= c.seconds) { if (!a.paused) a.pause(); return; }
  if (!a.src.endsWith("/narration/" + c.file)) { a.src = "/narration/" + c.file; a.currentTime = want; }
  a.playbackRate = Math.min(4, P.speed);
  if (a.paused) { a.currentTime = want; a.play().catch(() => {}); }
  else if (Math.abs(a.currentTime - want) > 0.3) a.currentTime = want;
}
async function voice(text, cues = []) {   // the clip of a caption, on the clock; false if it has no clip
  const c = VO.clips[clipKey(text)]; if (!c) return false;   // "Voice: off" only mutes: the timing stays the same
  const list = cueList(text, cues, c, c.seconds);
  VO.cur = { file: c.file, seconds: c.seconds, start: P.vt };
  schedule(list);
  try { await wait(c.seconds * 1000); } finally { VO.cur = null; }
  list.forEach(fire);
  return true;
}
async function silent(text, cues) {   // no voice: the cues over the time to read the caption
  const ms = readMs(text), list = cueList(text, cues, null, (ms - 1200) / 1000);
  schedule(list); await wait(ms); list.forEach(fire);
}
// say(text), say(text, extra ms), say(text, cues), say(text, cues, extra ms)
async function say(text, a, b) {
  const cues = Array.isArray(a) ? a : [], extra = typeof a === "number" ? a : (b || 0);
  cap.textContent = text;
  if (await voice(text, cues)) return wait(450 + extra);
  await silent(text, cues); return wait(extra);
}
const both = (...ps) => Promise.all(ps);
const lerp = (a, b, t) => a + (b - a) * t;

// ------------------------------------------------------------------ the parts of the stage

let N = {}, svg, cursor;
const ns = "http://www.w3.org/2000/svg";
function clear() {
  stage.textContent = ""; N = {};
  svg = document.createElementNS(ns, "svg"); svg.classList.add("wires"); stage.append(svg);
  cursor = h("div", { id: "cursor", style: "opacity:0", html: '<svg width="22" height="22" viewBox="0 0 22 22"><path d="M3 2 L3 18 L7.5 13.8 L10.5 20 L13.2 18.8 L10.3 12.6 L16.5 12.6 Z" fill="#fff" stroke="#111" stroke-width="1.4" stroke-linejoin="round"/></svg>' });
  stage.append(cursor);
}

// A node that looks like a node of the playground. o: {x, y, title, cat, ins: [[name, type, optional]], outs: [[name, type]], sum: [text], id, slim}
function node(key, o) {
  const el = h("div", { class: `node cat-${o.cat || "core"} ${o.slim ? "slim" : ""} ${o.show ? "" : "hide"}`, style: `left:${o.x}px;top:${o.y}px` },
    h("header", {}, h("span", { class: "dot" }), h("span", { class: "title" }, o.title), h("span", { class: "nid" }, o.id || "")),
    (o.ins?.length || o.outs?.length) ? h("div", { class: "ports" },
      h("div", { class: "ins" }, (o.ins || []).map(([n, t, opt]) => h("div", { class: `port in ${opt ? "optional" : ""}`, "data-port": n, "data-type": t, style: `--pc:${TC(t)}` }, h("i"), h("span", {}, n)))),
      h("div", { class: "outs" }, (o.outs || []).map(([n, t]) => h("div", { class: "port out", "data-port": n, "data-type": t, style: `--pc:${TC(t)}` }, h("span", {}, n), h("i"))))) : null,
    o.sum ? h("div", { class: "summary" }, o.sum.map(s => h("div", {}, s))) : null,
    h("div", { class: "bar indeterminate" }, h("span")));
  stage.insertBefore(el, cursor); N[key] = el; return el;
}
const show = (...keys) => keys.forEach(k => N[k].classList.remove("hide"));
const hide = (...keys) => keys.forEach(k => N[k].classList.add("hide"));
async function showEach(keys, ms = 450) { for (const k of keys) { show(k); await wait(ms); } }
function status(key, st) { const el = N[key]; el.className = el.className.replace(/\bst-\w+/g, "").trim(); if (st) el.classList.add("st-" + st); }
function setSum(key, lines) { N[key].querySelector(".summary").replaceChildren(...lines.map(s => h("div", {}, s))); }

// The place of an element in the coordinates of the stage, measured on the screen: right also for a node that is
// drawn larger (transform: scale).
function box(el) {
  const s = stage.getBoundingClientRect(), r = el.getBoundingClientRect(), k = s.width / W;
  return { x: (r.left - s.left) / k, y: (r.top - s.top) / k, w: r.width / k, h: r.height / k };
}
function pos(el) { const b = box(el); return [b.x + b.w / 2, b.y + b.h / 2]; }
function flash(el, pad = 4, ms = 1600) { const r = ring(el, pad); wait(ms).then(() => fadeOut(r), () => {}); return r; }
const row = (key, side, name) => N[key].querySelector(`.port.${side}[data-port="${name}"]`);
const port = (key, side, name) => N[key].querySelector(`.port.${side}[data-port="${name}"] i`);
const curve = (a, b) => { const dx = Math.max(40, Math.abs(b[0] - a[0]) / 2); return `M${a[0]},${a[1]} C${a[0] + dx},${a[1]} ${b[0] - dx},${b[1]} ${b[0]},${b[1]}`; };

const W_ = {};
const wrapCurve = (a, b) => {   // from the end of 1 row back to the start of the next row
  const m = (a[1] + b[1]) / 2;
  return `M${a[0]},${a[1]} C${a[0] + 30},${a[1]} ${a[0] + 30},${m} ${a[0]},${m} L${b[0]},${m} C${b[0] - 30},${m} ${b[0] - 30},${b[1]} ${b[0]},${b[1]}`;
};
function wire(id, [a, ap], [b, bp], instant) {
  const pa = port(a, "out", ap), pb = port(b, "in", bp), A = pos(pa), B = pos(pb);
  const p = document.createElementNS(ns, "path"); p.setAttribute("d", B[0] < A[0] - 100 ? wrapCurve(A, B) : curve(A, B)); p.setAttribute("stroke", TC(pa.parentNode.dataset.type));
  svg.append(p); W_[id] = p; pa.parentNode.classList.add("linked"); pb.parentNode.classList.add("linked");
  if (!instant) {
    const len = p.getTotalLength(); p.style.strokeDasharray = len; p.style.strokeDashoffset = len;
    p.getBoundingClientRect(); p.classList.add("draw"); p.style.strokeDashoffset = 0;
  }
  return wait(instant ? 0 : 700);
}
async function wires(list, instant) { for (const [id, a, b] of list) await wire(id, a, b, instant); }

function pill(x, y, text, cls = "") { const el = h("div", { class: `pill ${cls}`, style: `left:${x}px;top:${y}px;opacity:0` }, text); stage.insertBefore(el, cursor); requestAnimationFrame(() => el.style.opacity = 1); return el; }
function pillAt(key, text, cls, dy = -26) { const b = box(N[key]); return pill(b.x, b.y + dy, text, cls); }
function ring(el, pad = 4) { const b = box(el); const r = h("div", { class: "ring-el", style: `left:${b.x - pad}px;top:${b.y - pad}px;width:${b.w + 2 * pad}px;height:${b.h + 2 * pad}px` }); stage.insertBefore(r, cursor); return r; }
function fadeOut(...els) { for (const e of els.flat()) if (e) { e.style.opacity = 0; setTimeout(() => e.remove(), 500); } }
function bubble(key, content, dy = 8) {
  const b = box(N[key]); const el = h("div", { class: "bubble", style: `left:${b.x}px;top:${b.y + b.h + dy}px;opacity:0` }, content);
  stage.insertBefore(el, cursor); requestAnimationFrame(() => el.style.opacity = 1); return el;
}
// A folder: the back with its tab, and a lighter front flap. It holds a copy of the academy repository.
const FOLDER = `<svg class="ico" viewBox="0 0 40 32" aria-hidden="true">
  <path d="M3 4.5A2.5 2.5 0 0 1 5.5 2h9.2a2.5 2.5 0 0 1 1.9.9L19 5.8h15.5A2.5 2.5 0 0 1 37 8.3V27.5a2.5 2.5 0 0 1-2.5 2.5h-29A2.5 2.5 0 0 1 3 27.5z" fill="var(--t-WORKSPACE)"/>
  <path d="M3 11.5A2.5 2.5 0 0 1 5.5 9h29A2.5 2.5 0 0 1 37 11.5v16a2.5 2.5 0 0 1-2.5 2.5h-29A2.5 2.5 0 0 1 3 27.5z" fill="var(--t-WORKSPACE)"/>
  <path d="M3 11.5A2.5 2.5 0 0 1 5.5 9h29A2.5 2.5 0 0 1 37 11.5v16a2.5 2.5 0 0 1-2.5 2.5h-29A2.5 2.5 0 0 1 3 27.5z" fill="#fff" opacity=".22"/>
  <path d="M5.5 9.6h29" stroke="#fff" stroke-opacity=".45" stroke-width="1"/>
</svg>`;
function wave(n = 18) { return h("div", { class: "wave" }, h("span", { class: "play" }), Array.from({ length: n }, (_, i) => h("i", { style: `height:${4 + Math.round(16 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * .6)))}px` }))); }
function el(html, style, cls = "panel") { const e = h("div", { class: cls, style: style + ";opacity:0", html }); stage.insertBefore(e, cursor); requestAnimationFrame(() => e.style.opacity = 1); return e; }

async function cur(x, y, ms = 700) { cursor.style.opacity = 1; cursor.style.transitionDuration = `${ms / P.speed / 1000}s`; cursor.style.left = x + "px"; cursor.style.top = y + "px"; await wait(ms + 80); }
async function curTo(target, dx = 0, dy = 0) { const [x, y] = pos(target); await cur(x + dx, y + dy); }
async function click() { const r = h("div", { class: "ripple", style: `left:${cursor.offsetLeft + 3}px;top:${cursor.offsetTop + 3}px` }); stage.insertBefore(r, cursor); setTimeout(() => r.remove(), 600); await wait(250); }
async function clickOn(target) { await curTo(target, -3, -3); await click(); }

// Drag a link from an output to an input, with a dashed line that follows the cursor. ok: the link is made.
async function drag(id, [a, ap], [b, bp], ok = true) {
  const pa = port(a, "out", ap), pb = port(b, "in", bp), A = pos(pa), B = pos(pb), t = pa.parentNode.dataset.type;
  await cur(A[0] - 3, A[1] - 3);
  const tmp = document.createElementNS(ns, "path"); tmp.setAttribute("stroke", TC(t)); tmp.setAttribute("stroke-dasharray", "6 4"); svg.append(tmp);
  cursor.style.transitionDuration = "0s";
  for (let i = 1; i <= 22; i++) {
    const k = i / 22, e = k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2, C = [lerp(A[0], B[0], e), lerp(A[1], B[1], e)];
    tmp.setAttribute("d", curve(A, C)); cursor.style.left = C[0] - 3 + "px"; cursor.style.top = C[1] - 3 + "px"; await wait(38);
  }
  if (ok) { tmp.remove(); await wire(id, [a, ap], [b, bp], true); return null; }
  tmp.classList.add("bad"); tmp.removeAttribute("stroke-dasharray");
  const r = ring(pb.parentNode, 3); r.style.borderColor = "var(--danger)";
  return [tmp, r];
}

function topbar(...btns) {
  const b = h("div", { class: "mbar" }, h("strong", {}, "Video playground"), h("span", { class: "fake" }, "Graph: hello-voices ▾"),
    h("span", { class: "fake primary", "data-b": "run" }, "Run"), h("span", { style: "flex:1" }),
    btns.map(x => h("span", { class: "fake", "data-b": x.toLowerCase() }, x)));
  stage.insertBefore(b, cursor); return b;
}
const tb = name => stage.querySelector(`.mbar [data-b="${name}"]`);

// ------------------------------------------------------------------ the graphs that the chapters use

function helloVoices(showAll = true) {
  const sp = (k, x, y, id, label) => node(k, { x, y, id, title: "Speak", cat: "voice", ins: [["text", "TEXT"], ["ref_audio", "AUDIO", 1], ["ref_text", "TEXT", 1]], outs: [["audio", "AUDIO"], ["seconds", "NUMBER"]], sum: ["model: " + label], show: showAll });
  node("text", { x: 20, y: 205, id: "n1", title: "Text", cat: "core", outs: [["text", "TEXT"]], sum: ["text: Attention lets each token…"], show: showAll });
  sp("spA", 250, 70, "n2", "macOS Daniel"); sp("spB", 250, 320, "n4", "Qwen3-TTS 1.7B");
  for (const [k, y, id] of [["trA", 85, "n5"], ["trB", 335, "n7"]]) node(k, { x: 500, y, id, title: "Transcribe", cat: "voice", ins: [["audio", "FILE"]], outs: [["text", "TEXT"], ["info", "JSON"]], sum: ["model: Whisper turbo"], show: showAll });
  for (const [k, y, id] of [["weA", 85, "n6"], ["weB", 335, "n8"]]) node(k, { x: 750, y, id, title: "Word error", cat: "voice", ins: [["script", "TEXT"], ["heard", "TEXT"]], outs: [["info", "JSON"], ["wer", "NUMBER"]], show: showAll });
}
const HV_LINKS = [["1", ["text", "text"], ["spA", "text"]], ["2", ["text", "text"], ["spB", "text"]], ["3", ["spA", "audio"], ["trA", "audio"]], ["4", ["spB", "audio"], ["trB", "audio"]],
  ["5", ["trA", "text"], ["weA", "heard"]], ["6", ["trB", "text"], ["weB", "heard"]], ["7", ["text", "text"], ["weA", "script"]], ["8", ["text", "text"], ["weB", "script"]]];

async function runNodes(order, ms = 700, cached = new Set()) {   // order: a list of steps; each step is a list of nodes that run together
  for (const stepKeys of order) {
    const run = stepKeys.filter(k => !cached.has(k));
    stepKeys.filter(k => cached.has(k)).forEach(k => status(k, "cached"));
    run.forEach(k => status(k, "running"));
    if (run.length) await wait(ms);
    run.forEach(k => status(k, "ok"));
    await wait(150);
  }
}

// ------------------------------------------------------------------ the chapters

const CH = [
  { title: "The idea", run: async () => {
    const steps = [["brief", "Topic brief"], ["write", "Write"], ["voice", "Voice"], ["timing", "Timing"], ["render", "Render"]];
    steps.forEach(([k, t], i) => node(k, { x: 15 + i * 190, y: 200, title: t, cat: "academy", slim: true, ins: i ? [["workspace", "WORKSPACE"]] : [], outs: [["workspace", "WORKSPACE"], ...(k === "render" ? [["video", "VIDEO"]] : [])] }));
    await both(say("An explainer video is made in steps. Each step is 1 program that does 1 job."), showEach(steps.map(s => s[0]), 500));
    const tags = [pillAt("write", "a writer model: Claude", "soft", -34), pillAt("voice", "a voice model: Qwen3-TTS", "soft", 110), pillAt("render", "a renderer: skia + ffmpeg", "soft", -34)];
    await say("A writer model writes the script. A voice model speaks it. A renderer draws the pictures and makes the video.");
    fadeOut(tags);
    await both(say("In the playground, each step is a box on a canvas. A box is a node."), (async () => { for (const k of ["brief", "write", "voice", "timing", "render"]) { const r = ring(N[k]); await wait(380); fadeOut(r); } })());
    await both(say("A line from 1 node to the next is a link. A link takes the result of 1 step to the next step."),
      wires([["a", ["brief", "workspace"], ["write", "workspace"]], ["b", ["write", "workspace"], ["voice", "workspace"]], ["c", ["voice", "workspace"], ["timing", "workspace"]], ["d", ["timing", "workspace"], ["render", "workspace"]]]));
    const g = pill(330, 110, "a set of nodes and links = a graph, kept in graphs/<name>.json", "");
    await say("Nodes and links together make a graph. You keep a graph as 1 file.");
    fadeOut(g);
    node("voice2", { x: 395, y: 360, title: "Voice", cat: "academy", slim: true, ins: [["workspace", "WORKSPACE"]], outs: [["workspace", "WORKSPACE"]], sum: ["model: Drama 3"] });
    show("voice2"); await wait(300); await wire("e", ["write", "workspace"], ["voice2", "workspace"]);
    const q = pill(600, 395, "which voice makes the better video?", "warn");
    await say("The playground is for tests. Change 1 step, run the graph again, and compare the 2 results.", 600);
    fadeOut(q);
  } },

  { title: "A node", run: async () => {
    node("sp", { x: 300, y: 150, id: "n4", title: "Speak", cat: "voice", ins: [["text", "TEXT"], ["ref_audio", "AUDIO", 1], ["ref_text", "TEXT", 1]], outs: [["audio", "AUDIO"], ["seconds", "NUMBER"]], sum: ["model: Qwen3-TTS 1.7B"] });
    N.sp.style.transform = "scale(1.35)"; N.sp.style.transformOrigin = "0 0";
    const big = N.sp;
    await say("This is 1 node: Speak. It turns a text into a voice.",
      [["this", () => show("sp")], ["text", () => flash(row("sp", "in", "text"), 3)], ["voice", () => flash(row("sp", "out", "audio"), 3)]]);
    let r, p, o;
    await say("The dots on the left are the inputs. The node gets its data there, from the nodes before it.",
      [["dots", () => { r = ring(big.querySelector(".ins"), 8); }], ["inputs", () => { p = pill(40, 200, "inputs: what the node needs", "soft"); }]]);
    await say("An input with a grey name is optional. The node works without it.",
      [["grey", () => { fadeOut(r); r = [ring(row("sp", "in", "ref_audio"), 3), ring(row("sp", "in", "ref_text"), 3)]; o = pill(40, 240, "grey name = optional", "soft"); }]]);
    fadeOut(r, p, o);
    await say("The dots on the right are the outputs. The node gives its results there, to the nodes after it.",
      [["dots", () => { r = ring(big.querySelector(".outs"), 8); }], ["outputs", () => { p = pill(610, 190, "outputs: what the node gives", "soft"); }]]);
    fadeOut(r, p);
    const lg = el("", "left:610px;top:250px;width:300px", "legend-box");
    const add = (t, d) => { const e = h("div", { style: "opacity:0;transition:opacity .35s" }, h("i", { class: "tdot", style: `--pc:${TC(t)}` }), d); lg.append(e); requestAnimationFrame(() => e.style.opacity = 1); };
    await say("The colour of a dot is the type of the data. Green is audio, grey is text, red is video. Only the same colours link.",
      [["green", () => { add("AUDIO", "audio: a sound file"); flash(row("sp", "out", "audio"), 3); }],
       ["grey", () => { add("TEXT", "text: words"); flash(row("sp", "in", "text"), 3); }],
       ["red", () => add("VIDEO", "video: an mp4")],
       ["only", () => { add("IMAGE", "image: a picture"); add("NUMBER", "number: a length, a score"); add("JSON", "json: a report"); add("WORKSPACE", "workspace: a copy of the academy"); }]], 800);
    fadeOut(lg);
    await say("Under the dots are the settings, for example the model. Click a node to see all of its settings.",
      [["settings", () => { r = ring(big.querySelector(".summary"), 6); }]]);
    fadeOut(r);
    const sl = el("", "left:610px;top:250px;width:310px", "legend-box");
    const tag = (k, d) => { const e = h("div", { style: "opacity:0;transition:opacity .35s" }, h("span", { class: `stage st-${k}` }, k), d); sl.append(e); requestAnimationFrame(() => e.style.opacity = 1); };
    await say("Each node also has a tag. The tag says where the node goes in a pipeline: start, step, check or result.",
      [["start", () => tag("start", "gives the first data, needs no input")], ["step", () => tag("step", "changes the data, gives it on")],
       ["check", () => tag("check", "gives a score or a report")], ["result", () => tag("result", "a video or a picture to look at")]], 600);
    fadeOut(sl);
    const dl = el("", "left:40px;top:330px;width:240px", "legend-box");
    const st = (c, d, s) => { status("sp", s); const e = h("div", { style: "opacity:0;transition:opacity .35s" }, h("i", { class: "tdot", style: `--pc:${c}` }), d); dl.append(e); requestAnimationFrame(() => e.style.opacity = 1); };
    await say("The dot in the title is the status of the node: grey before a run, blue when it runs, green when it is done, purple from the cache, and red when it failed.",
      [["dot", () => { r = ring(big.querySelector(".dot"), 6); }], ["grey", () => st("var(--line)", "not run", "")], ["blue", () => st("var(--run)", "running", "running")],
       ["green", () => st("var(--ok)", "done", "ok")], ["purple", () => st("var(--cached)", "from the cache", "cached")], ["red", () => st("var(--danger)", "failed", "failed")]], 600);
    fadeOut(r, dl); status("sp", "");
  } },

  { title: "Links and types", run: async () => {
    node("text", { x: 20, y: 215, id: "n1", title: "Text", cat: "core", outs: [["text", "TEXT"]], sum: ["text: Attention lets…"], show: 1 });
    node("sp", { x: 260, y: 90, id: "n2", title: "Speak", cat: "voice", ins: [["text", "TEXT"], ["ref_audio", "AUDIO", 1], ["ref_text", "TEXT", 1]], outs: [["audio", "AUDIO"], ["seconds", "NUMBER"]], sum: ["model: macOS Daniel"], show: 1 });
    node("tr", { x: 510, y: 105, id: "n3", title: "Transcribe", cat: "voice", ins: [["audio", "FILE"]], outs: [["text", "TEXT"], ["info", "JSON"]], sum: ["model: Whisper turbo"], show: 1 });
    node("we", { x: 750, y: 300, id: "n4", title: "Word error", cat: "voice", ins: [["script", "TEXT"], ["heard", "TEXT"]], outs: [["info", "JSON"], ["wer", "NUMBER"]], show: 1 });
    await say("To link 2 nodes, drag from an output to an input.");
    await both(say("Text gives text. Speak needs text. The colours are the same, so the link is made."), drag("a", ["text", "text"], ["sp", "text"]));
    await both(say("Speak gives audio. Transcribe needs a file, and an audio is a file. The link is made."), drag("b", ["sp", "audio"], ["tr", "audio"]));
    const bad = await drag("x", ["sp", "audio"], ["we", "script"], false);
    const why = pill(610, 260, "audio does not fit text: no link", "bad");
    await say("Speak gives audio, but the script of Word error is text. The types do not agree, so the playground makes no link.", 400);
    fadeOut(bad, why);
    await both(say("Word error needs 2 texts: the script, and the words that Whisper heard."),
      (async () => { await drag("c", ["text", "text"], ["we", "script"]); await drag("d", ["tr", "text"], ["we", "heard"]); })());
    const p1 = pill(70, 175, "1 output → many inputs", "soft");
    await say("1 output can feed many inputs. 1 input takes only 1 link.");
    fadeOut(p1);
    await clickOn(port("sp", "out", "audio"));
    const sg = el(`<h4>Speak · audio <span class="muted" style="font-weight:normal">output, audio</span></h4>
      <div class="muted" style="margin-bottom:6px">the voice take (WAV), to listen to</div>
      <div class="lab">Nodes that take this</div>
      <table><tr><td>Mux</td><td><span class="stage st-result">result</span></td><td class="muted">→ audio</td></tr>
      <tr><td>Accent</td><td><span class="stage st-check">check</span></td><td class="muted">→ audio</td></tr>
      <tr><td>Loudness</td><td><span class="stage st-check">check</span></td><td class="muted">→ audio</td></tr>
      <tr><td>Transcribe</td><td></td><td class="muted">→ audio</td></tr>
      <tr><td>Tempo</td><td></td><td class="muted">→ audio</td></tr></table>`, "left:470px;top:250px;width:270px");
    await say("Not sure what comes next? Click a dot. The playground lists each node that fits it, with the results and checks first.", 500);
    await say("Click a node in the list. It goes on the canvas with its link made. A click on an input lists the nodes that can feed it.");
    fadeOut(sg);
    await say("To remove a link, click it and press Delete, or drag it off its input.");
  } },

  { title: "A run", run: async () => {
    topbar("Runs", "Models", "Learn"); helloVoices(true); await wires(HV_LINKS, true);
    await say("This is the graph hello-voices. 1 line is spoken by 2 voices, and each take is checked.");
    await both(say("Press Run."), clickOn(tb("run")));
    await both(say("The engine runs the nodes in the order of the links. A node starts when the nodes that feed it are done."),
      runNodes([["text"], ["spA", "spB"], ["trA", "trB"], ["weA", "weB"]], 1000));
    const bs = [bubble("spA", wave()), bubble("spB", wave()), bubble("trA", "heard: “Attention lets each token look at…”"), bubble("trB", "heard: “Attention lets each token look at…”"),
      bubble("weA", h("b", {}, "word error 0.0")), bubble("weB", h("b", {}, "word error 0.0"))];
    await say("Each node now has a result: the audio, the words that Whisper heard, and the word error.");
    await say("A word error of 0 means that Whisper heard each word of the script. 0.1 means that 1 word in 10 was wrong.");
    fadeOut(bs);
    await clickOn(N.spB.querySelector("header"));
    N.spB.classList.add("selected");
    const insp = el(`<h4>Speak <span class="stage st-step">step</span></h4><div class="muted">voice.Speak · n4</div>
      <div class="lab">Result of the run</div><div class="fld" style="display:flex;align-items:center"></div>
      <div class="lab">Log</div><div class="fld" style="font:11px ui-monospace,Menlo,monospace;height:60px;overflow:hidden">loading Qwen3-TTS 1.7B…<br>copying the voice of drama3-voice1.wav<br>3.6 s of audio</div>`,
      "left:690px;top:240px;width:250px");
    insp.querySelector(".fld").append(wave(24));
    await say("Click a node to see its result in the inspector. Play the audio, look at the video, read the log.", 400);
    fadeOut(insp); N.spB.classList.remove("selected");
    const rl = el(`<h4>Runs</h4><table><tr><th>run</th><th>status</th><th>time</th></tr><tr><td>20261207-101530</td><td><span class="badge ok">ok</span></td><td>11.2 s</td></tr></table>`, "left:300px;top:400px;width:360px");
    await both(say("Each run is kept: the graph as it was, and the result and the log of each node. Press Runs to see them."), clickOn(tb("runs")));
    fadeOut(rl);
  } },

  { title: "The cache", run: async () => {
    topbar("Runs", "Models", "Learn"); helloVoices(true); await wires(HV_LINKS, true);
    ["text", "spA", "spB", "trA", "trB", "weA", "weB"].forEach(k => status(k, "ok"));
    const keys = { text: "7f3a", spA: "c21e", spB: "9b04", trA: "51dd", trB: "e8a2", weA: "0c6f", weB: "a719" };
    let kp = Object.entries(keys).map(([k, v]) => pillAt(k, "key " + v, "soft"));
    await say("Each node has a key. The key is a hash of the code of the node, its settings, and the keys of the nodes before it.", 600);
    await say("A hash is a short code that changes when its input changes. The same input always gives the same code.");
    await clickOn(N.spB.querySelector(".summary"));
    const insp = el(`<div class="lab">model</div><div class="fld sel">Qwen3-TTS 0.6B</div>`, "left:250px;top:440px;width:200px");
    setSum("spB", ["model: Qwen3-TTS 0.6B"]); N.spB.classList.add("ring");
    fadeOut(kp.splice(2, 1), kp.splice(3, 1), kp.splice(4, 1));
    await wait(300);
    kp.push(pillAt("spB", "key 3d90 (new)", "warn"), pillAt("trB", "key 71b5 (new)", "warn"), pillAt("weB", "key f442 (new)", "warn"));
    await say("Now change 1 setting: the model of the second Speak. Its key changes, and so do the keys of the nodes after it.", 500);
    fadeOut(insp); N.spB.classList.remove("ring");
    ["text", "spA", "spB", "trA", "trB", "weA", "weB"].forEach(k => status(k, ""));
    await both(say("Press Run again."), clickOn(tb("run")));
    const cached = new Set(["text", "spA", "trA", "weA"]);
    await both(say("A node with the same key as before does not run. Its result comes from the cache, in 0 seconds. Purple means from the cache."),
      runNodes([["text"], ["spA", "spB"], ["trA", "trB"], ["weA", "weB"]], 1300, cached));
    fadeOut(kp);
    const c = pill(20, 470, "4 nodes from the cache · 3 nodes ran", "cached");
    await say("Only the changed node and the nodes after it ran. So a test of the pauses does not wait 13 minutes for a new voice.");
    fadeOut(c);
    const f = pill(240, 270, "Run again, no cache → a new take", "soft");
    await say("A voice model gives a different take each time. To get a new take with the same settings, use Run again, no cache.");
    fadeOut(f);
  } },

  { title: "The models", run: async () => {
    topbar("Runs", "Models", "Learn");
    await both(say("Each model that a node can use is on 1 list. Press Models to see the list."), clickOn(tb("models")));
    const m = el(`<h4>Models</h4><table>
      <tr><td class="grp" colspan="4">Writers: write the script, or answer a question</td></tr>
      <tr><td>Claude Fable 5.2</td><td>claude-cli</td><td>on</td><td><span class="fake">Test</span></td></tr>
      <tr><td>Claude Haiku 5.5</td><td>claude-cli</td><td>on</td><td><span class="fake">Test</span></td></tr>
      <tr><td class="grp" colspan="4">Voices: speak a text</td></tr>
      <tr><td>Qwen3-TTS 1.7B, copies the academy voice</td><td>mlx-audio</td><td>on</td><td><span class="fake">Test</span></td></tr>
      <tr data-r="daniel"><td>macOS Daniel</td><td>macos-say</td><td>on</td><td><span class="fake" data-t="1">Test</span></td></tr>
      <tr data-r="kokoro"><td>Kokoro 82M</td><td>mlx-audio</td><td data-s="1">on</td><td><span class="fake">Test</span></td></tr>
      <tr><td class="grp" colspan="4">Transcribers: write down the words that they hear</td></tr>
      <tr><td>Whisper large-v3-turbo</td><td>mlx-whisper</td><td>on</td><td><span class="fake">Test</span></td></tr>
      <tr><td class="grp" colspan="4">Accent: British or not</td></tr>
      <tr><td>English accents</td><td>hf-audio-classifier</td><td>on</td><td><span class="fake">Test</span></td></tr></table>
      <div style="margin-top:8px"><span class="fake">Add a model</span></div>`, "left:140px;top:52px;width:680px");
    await say("The models are in groups by their job: writer, voice, transcriber, and the accent check.");
    const k = m.querySelector('[data-r="kokoro"]'); await clickOn(k.querySelector('[data-s]'));
    k.classList.add("off"); k.querySelector("[data-s]").textContent = "off";
    await say("Turn a model off, and no node shows it. Kokoro is off: it needs a Python package that is not installed.");
    await clickOn(m.querySelector('[data-t]'));
    const res = h("div", { style: "display:flex;gap:8px;align-items:center" }, wave(12), h("b", {}, "word error 0"));
    m.querySelector('[data-r="daniel"] td:nth-child(3)').replaceChildren(res);
    await say("Press Test to try a model. It does 1 small job, and you hear or read the result next to it.", 400);
    await say("An adapter is the code that calls 1 family of models, for example mlx-audio or claude-cli. The adapter is in the second column.");
    fadeOut(m); await wait(400);
    node("sp", { x: 80, y: 170, id: "n4", title: "Speak", cat: "voice", ins: [["text", "TEXT"], ["ref_audio", "AUDIO", 1], ["ref_text", "TEXT", 1]], outs: [["audio", "AUDIO"], ["seconds", "NUMBER"]], sum: ["model: Qwen3-TTS 1.7B"], show: 1 });
    N.sp.classList.add("selected");
    const insp = el(`<h4>Speak</h4><div class="lab">model</div><div class="fld sel" data-m>Qwen3-TTS 1.7B, copies the academy voice</div><div data-o></div>
      <div data-f><div class="lab">use_clip_words</div><div class="fld">off</div><div class="lab">lang_code</div><div class="fld">en</div></div>`, "left:470px;top:70px;width:360px");
    await say("In a node, the model is a list. The list shows only the models for the job of that node: here, the voices.");
    await clickOn(insp.querySelector("[data-m]"));
    insp.querySelector("[data-o]").innerHTML = `<div class="opts"><div>Qwen3-TTS 1.7B, copies the academy voice</div><div>Qwen3-TTS 0.6B</div><div>Fish Audio Drama 3, copies a clip</div><div class="hl">macOS Daniel</div></div>`;
    await wait(1400);
    insp.querySelector("[data-o]").textContent = ""; insp.querySelector("[data-m]").textContent = "macOS Daniel"; setSum("sp", ["model: macOS Daniel"]);
    insp.querySelector("[data-f]").innerHTML = `<div class="lab">voice</div><div class="fld">Daniel</div><div class="lab">rate</div><div class="fld">175</div>`;
    await say("The settings change with the model. Qwen3-TTS can copy a voice clip. macOS Daniel has a rate instead.", 400);
    await say("To add a model, press Models, then Add a model. Save it in models.json for the team, or in models.local.json for you only.");
    fadeOut(insp);
  } },

  { title: "Compare", run: async () => {
    topbar("Runs", "Models", "Learn"); helloVoices(true); await wires(HV_LINKS, true);
    hide("spA", "trA", "weA"); for (const id of ["1", "3", "5", "7"]) W_[id].style.opacity = 0;
    N.spB.classList.add("selected");
    const insp = el(`<h4>Speak</h4><div class="lab">model <span class="fake" data-sw style="font-size:11px;padding:0 6px">sweep</span></div><div class="fld" data-v>Qwen3-TTS 1.7B</div>`, "left:470px;top:440px;width:300px");
    await say("To compare 2 choices, use a sweep. Press sweep beside a setting, and give 2 values or more.");
    await clickOn(insp.querySelector("[data-sw]"));
    const v = insp.querySelector("[data-v]"); v.style.borderColor = "var(--warn)"; v.textContent = "qwen3-tts-1.7b, macos-daniel";
    setSum("spB", ["sweep: model"]);
    await say("Run then makes 1 run for each value: here, 1 run with Qwen3-TTS and 1 run with macOS Daniel.");
    await clickOn(tb("run")); fadeOut(insp);
    await runNodes([["text"], ["spB"], ["trB"], ["weB"]], 500);
    const rl = el(`<h4>Runs</h4><table><tr><th></th><th>run</th><th>values</th><th>status</th></tr>
      <tr><td data-c>☐</td><td>…-102201</td><td>n4.model = qwen3-tts-1.7b</td><td><span class="badge ok">ok</span></td></tr>
      <tr><td data-c>☐</td><td>…-102214</td><td>n4.model = macos-daniel</td><td><span class="badge ok">ok</span></td></tr></table>
      <div style="margin-top:8px"><span class="fake" data-cmp>Compare the 2 selected runs</span></div>`, "left:120px;top:300px;width:520px");
    for (const c of rl.querySelectorAll("[data-c]")) { await clickOn(c); c.textContent = "☑"; }
    await both(say("Open Runs, select the 2 runs, and press Compare."), clickOn(rl.querySelector("[data-cmp]")));
    fadeOut(rl); await wait(300);
    const cm = el(`<h4>Compare</h4><div class="muted">Only the nodes with a different result</div>
      <div class="lab">Speak · n4</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><div><div class="muted">model: qwen3-tts-1.7b</div><div data-w1></div><div>3.6 s</div></div><div><div class="muted">model: macos-daniel</div><div data-w2></div><div>5.1 s</div></div></div>
      <div class="lab">Word error · n8</div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px"><b>0.0</b><b>0.0</b></div>`, "left:140px;top:60px;width:680px");
    cm.querySelector("[data-w1]").append(wave(26)); cm.querySelector("[data-w2]").append(wave(26));
    await say("The compare view shows each node with a different result: the 2 settings, and the 2 results side by side. Listen to both.", 600);
    await say("Both takes have a word error of 0. So the choice is about how each voice sounds, and you hear that here.");
    fadeOut(cm);
    const d = pill(300, 250, "Duplicate (⌘D): a copy with the same inputs, a second branch", "soft");
    await say("A second way: press Duplicate on a node. The copy keeps the same inputs, so 1 run makes both results.");
    fadeOut(d);
  } },

  { title: "The academy pipeline", run: async () => {
    const repo = el("", "left:14px;top:40px", "folder"); repo.innerHTML = `${FOLDER}<b>i5-ai-academy</b><span class="muted">your working copy</span>`;
    const row1 = [["ws", "Workspace", 0], ["brief", "Topic brief", 1], ["write", "Write", 1], ["check", "Check", 1]], row2 = [["voice", "Voice", 1], ["timing", "Timing", 1], ["render", "Render", 1], ["qa", "QA", 1]];
    row1.forEach(([k, t, i], j) => node(k, { x: 150 + j * 200, y: 60, title: t, cat: "academy", slim: true, ins: i ? [["workspace", "WORKSPACE"]] : [], outs: [["workspace", "WORKSPACE"]] }));
    row2.forEach(([k, t], j) => node(k, { x: 150 + j * 200, y: 280, title: t, cat: "academy", slim: true, ins: [["workspace", "WORKSPACE"]], outs: [["workspace", "WORKSPACE"], ...(k === "render" ? [["video", "VIDEO"]] : [])] }));
    await both(say("The academy nodes run the real video kit of the academy repository, 1 node for each step."), showEach([...row1, ...row2].map(r => r[0]), 250));
    await wires([["a", ["ws", "workspace"], ["brief", "workspace"]], ["b", ["brief", "workspace"], ["write", "workspace"]], ["c", ["write", "workspace"], ["check", "workspace"]],
      ["d", ["check", "workspace"], ["voice", "workspace"]], ["e", ["voice", "workspace"], ["timing", "workspace"]], ["f", ["timing", "workspace"], ["render", "workspace"]], ["g", ["render", "workspace"], ["qa", "workspace"]]], true);
    const fl = el("", "left:30px;top:60px", "folder small"); fl.innerHTML = `${FOLDER}`;
    await wait(200); fl.style.left = "170px"; fl.style.top = "130px";
    const ok = pill(10, 140, "never changes ✓", "ok");
    await say("Workspace makes a copy of the repository, for 1 video. The playground works in the copy, so your working copy never changes.", 400);
    await both(say("Each step makes its own copy of the workspace that it gets. So 2 branches of 1 graph never write over each other."),
      (async () => { for (const k of ["brief", "write", "check", "voice", "timing", "render", "qa"]) { status(k, "running"); const b = box(N[k]); const f = el(`${FOLDER}`, `left:${b.x + 8}px;top:${b.y + b.h + 8}px`, "folder small"); await wait(500); status(k, "ok"); } })());
    const costs = [pillAt("write", "costs money · up to 50 min", "bad", 108), pillAt("voice", "about 13 min", "warn", 108), pillAt("render", "about 10 min", "warn", 136)];
    await say("Some steps are slow, or cost money. Write costs money and can take 50 minutes. Voice takes about 13 minutes. Render takes about 10.", 600);
    fadeOut(costs);
    stage.querySelectorAll(".folder.small").forEach(f => f !== fl && f.remove());
    ["brief", "write", "check", "voice", "timing", "render", "qa"].forEach(k => status(k, ""));
    const tm = pillAt("timing", "tail: 2.4 → 1.2", "warn", 70);
    await say("Here the cache helps most. Change the pauses in Timing, and press Run.");
    await runNodes([["ws"], ["brief"], ["write"], ["check"], ["voice"], ["timing"], ["render"], ["qa"]], 700, new Set(["ws", "brief", "write", "check", "voice"]));
    fadeOut(tm);
    await say("Brief, Write, Check and Voice come from the cache. Only Timing, Render and QA run. You wait minutes, not an hour, and pay nothing.", 400);
    const back = pill(330, 470, "a result to keep goes back to the academy by hand", "soft");
    await say("The playground never writes into the academy. A result that you want to keep goes back by hand.");
    fadeOut(back);
  } },

  { title: "Your first 10 minutes", run: async () => {
    const c = el(`<h2 style="margin:0 0 6px">Your first 10 minutes</h2>
      <ol>
        <li><b>Open hello-voices and press Run.</b> It takes about 10 seconds. Each node turns green.</li>
        <li><b>Click the second Speak node.</b> Play its audio in the inspector on the right.</li>
        <li><b>Change its model</b> to Qwen3-TTS 0.6B, and press Run. The first branch is purple: it comes from the cache.</li>
        <li><b>Press Runs</b>, select the 2 runs, and press Compare. Listen to the 2 voices.</li>
        <li><b>Click the output dot "audio"</b> of a Speak node. Pick Loudness from the list, and run it.</li>
        <li><b>Press Models</b>, and press Test beside macOS Daniel.</li>
        <li><b>Open academy-pace.</b> Change <i>tail</i> in Timing, and click Preview, then "Run to here". It takes about 5 seconds.</li>
      </ol>
      <p class="muted">Ask before you run Write or Revise (they cost money), or a full Voice or Render (more than 5 minutes).</p>
      <p><a class="btn fake primary" style="text-decoration:none" href="/?graph=hello-voices&tour=1">Open hello-voices, with a tour of the page</a>
      &nbsp; <a class="btn fake" style="text-decoration:none;color:inherit" href="/?graph=hello-voices">Open hello-voices</a></p>`, "", "checklist");
    c.style.pointerEvents = "auto";
    stage.setAttribute("aria-hidden", "false");
    await say("That is the whole playground. Try these 7 steps now, in the playground.", 4000);
  } },
];

// ------------------------------------------------------------------ the controls

function renderNav() {
  const nav = $("#chapters"); nav.textContent = "";
  CH.forEach((c, i) => nav.append(h("button", { class: `${i === P.ch ? "on" : ""} ${P.seen.has(i) ? "seen" : ""}`, "aria-current": i === P.ch ? "step" : null, onclick: () => go(i) },
    h("span", { class: "num" }, P.seen.has(i) ? "✓" : i + 1), h("span", {}, c.title))));
  $("#where").textContent = `Chapter ${P.ch + 1} of ${CH.length}`;
  $("#prev").disabled = P.ch === 0; $("#next").disabled = P.ch === CH.length - 1;
}

async function chapterBody(i) {
  const t = h("div", { class: "title-card" }, h("div", { class: "n" }, `Chapter ${i + 1}`), h("h2", {}, CH[i].title));
  stage.append(t); cap.textContent = "";
  await both(wait(1300), voice(`Chapter ${i + 1}. ${CH[i].title}.`)); t.style.opacity = 0; await wait(450); t.remove();
  await CH[i].run();
}
function restart() { P.token++; cancelAll(); VO.cur = null; VO.audio.pause(); clear(); P.vt = 0; }

async function measure(i) {   // the length of a chapter: run it with no time, out of view
  const key = `${i}:${Object.keys(VO.clips).length}`;
  if (P.measured === key) return;
  restart(); stage.style.visibility = "hidden";
  const body = chapterBody(i).catch(() => {});
  await jump(Infinity); await body;
  P.total = P.vt; P.measured = key; stage.style.visibility = "";
}

async function go(i, from = 0) {
  P.ch = Math.max(0, Math.min(CH.length - 1, i));
  if (!from && !P.playing) setPlaying(true);   // a chapter starts to play; the slider keeps a pause
  renderNav(); history.replaceState(null, "", `?ch=${P.ch + 1}${qs.get("speed") ? "&speed=" + qs.get("speed") : ""}`);
  await measure(P.ch);
  restart(); const my = P.token; stage.setAttribute("aria-hidden", "true");
  const body = chapterBody(P.ch);
  if (from > 0) jump(from);
  try {
    await body;
    P.seen.add(P.ch); localStorage.setItem("learnChapters", JSON.stringify([...P.seen])); renderNav();
    if (P.ch < CH.length - 1) {
      cap.textContent = `Next: ${CH[P.ch + 1].title}`; await wait(1800);
      if (my === P.token) go(P.ch + 1);
    }
  } catch (e) { if (!(e instanceof Cancel)) { console.error(e); cap.textContent = "The animation stopped with an error: " + e.message; } }
}

// the slider: the place in the chapter
const seek = $("#seek"), fmt = ms => { const s = Math.max(0, Math.round(ms / 1000)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
let dragging = false;
function showTime() {
  if (!P.total) return;
  seek.max = Math.round(P.total);
  if (!dragging && !P.skipping) seek.value = Math.min(P.vt, P.total);
  $("#time").textContent = `${fmt(dragging ? Number(seek.value) : Math.min(P.vt, P.total))} / ${fmt(P.total)}`;
  seek.style.setProperty("--fill", `${(Number(seek.value) / P.total) * 100}%`);
}
seek.addEventListener("input", () => { dragging = true; showTime(); });
seek.addEventListener("change", () => { dragging = false; go(P.ch, Number(seek.value)); });

function setVoice(v) { VO.on = v; localStorage.setItem("learnVoice", v ? "on" : "off"); $("#voice").textContent = v ? "Voice: on" : "Voice: off"; $("#voice").setAttribute("aria-pressed", String(v)); if (!v) VO.audio.pause(); }
$("#voice").onclick = () => setVoice(!VO.on);
function setPlaying(v) { P.playing = v; $("#play").textContent = v ? "Pause" : "Play"; frame.style.opacity = v ? 1 : .85; }
$("#play").onclick = () => setPlaying(!P.playing);
$("#prev").onclick = () => go(P.ch - 1);
function setSpeed(v) { P.speed = v; if (!qs.get("speed")) localStorage.setItem("learnSpeed", String(v)); VO.audio.playbackRate = Math.min(4, v); }
$("#next").onclick = () => go(P.ch + 1);
$("#again").onclick = () => go(P.ch);
$("#speed").value = String(P.speed); if ($("#speed").value !== String(P.speed)) $("#speed").append(h("option", { value: P.speed, selected: true }, P.speed + "×"));
$("#speed").onchange = e => setSpeed(Number(e.target.value));
window.addEventListener("keydown", e => {
  if (/INPUT|SELECT|TEXTAREA/.test(document.activeElement?.tagName)) return;
  if (e.key === " ") { e.preventDefault(); setPlaying(!P.playing); }
  if (e.key === "ArrowRight") go(P.ch + 1);
  if (e.key === "ArrowLeft") go(P.ch - 1);
  if (e.key === "r") go(P.ch);
  if (e.key === "v") setVoice(!VO.on);
});

// A browser plays sound only after a click on the page: with a voice, the guide starts with a button.
(async () => {
  fit(); setVoice(VO.on);
  try { VO.clips = (await (await fetch("/narration/index.json")).json()).clips || {}; } catch { VO.clips = {}; }
  const first = (Number(qs.get("ch")) || 1) - 1, n = Object.keys(VO.clips).length;
  $("#voice").hidden = !n;
  if (!n || qs.get("speed")) return go(first);
  P.ch = first; renderNav(); clear();
  const startWith = v => { setVoice(v); go(first); };
  stage.append(h("div", { class: "title-card" },
    h("div", { class: "n" }, "How the video playground works"), h("h2", {}, "9 chapters · about 7 minutes"),
    h("p", { class: "muted", style: "margin:0 0 10px" }, "Narrated by the voice of the academy pipeline: Qwen3-TTS 1.7B."),
    h("div", { style: "display:flex;gap:10px" },
      h("button", { class: "primary big", onclick: () => startWith(true) }, "▶ Start, with the voice"),
      h("button", { class: "big", onclick: () => startWith(false) }, "Start, with no sound"))));
  stage.setAttribute("aria-hidden", "false"); cap.textContent = "Press Start. The space bar pauses, the arrow keys change the chapter, V turns the voice on or off.";
  stage.querySelector("button.primary").focus();
})();
