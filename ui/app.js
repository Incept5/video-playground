// The UI of the video playground: a node editor, an inspector, the runs and the compare view. No build step.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const h = (tag, attrs = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const k of kids.flat(Infinity)) if (k != null && k !== false) e.append(k.nodeType ? k : String(k));
  return e;
};

async function api(path, opts = {}) {
  const r = await fetch(path, { method: opts.method || (opts.body ? "POST" : "GET"),
    headers: { "Content-Type": "application/json", "X-Playground": "1" }, body: opts.body ? JSON.stringify(opts.body) : undefined });
  const j = (r.headers.get("content-type") || "").includes("json") ? await r.json() : await r.text();
  if (!r.ok) { const e = new Error((j && j.error) || r.statusText); e.data = j; throw e; }
  return j;
}

const MEDIA = new Set(["FILE", "AUDIO", "VIDEO", "IMAGE"]);
const compatible = (a, b) => a === b || a === "ANY" || b === "ANY" || (MEDIA.has(a) && MEDIA.has(b));
const typeColor = t => `var(--t-${t}, #888)`;

// What the colours and the words of the UI mean. The page, the hover cards and the guide use these texts.
const TYPE_INFO = {
  TEXT: "words: a line of narration, a prompt, a report", NUMBER: "a number: a length in seconds, a score",
  JSON: "a set of named values: a report, the result of checks", FILE: "a file of any kind",
  AUDIO: "a sound file (WAV)", VIDEO: "a video file (mp4)", IMAGE: "a picture (PNG)",
  WORKSPACE: "a copy of the academy repository, for 1 video", ANY: "any type",
};
const CAT_INFO = {   // the colour of a pack is the colour of the type that it uses most
  core: ["TEXT", "text, notes, a question to a writer, any command"],
  media: ["VIDEO", "files: load, look at, cut, change the sound"],
  voice: ["AUDIO", "speak a text, hear it back, check the words and the accent"],
  academy: ["WORKSPACE", "the steps of the video kit of the academy"],
};
const catColor = c => typeColor((CAT_INFO[c] || ["ANY"])[0]);
const STAGE_INFO = {
  start: ["start", "gives the first data. It needs no input"],
  step: ["step", "changes the data and gives it to the next node"],
  check: ["check", "gives a score or a report: is the result good?"],
  result: ["result", "gives a video or a picture to look at: an end of the pipeline"],
};
const typeDot = t => h("i", { class: "tdot", style: `--pc:${typeColor(t)}`, title: `${t}: ${TYPE_INFO[t] || ""}` });
const stageTag = st => STAGE_INFO[st] ? h("span", { class: `stage st-${st}`, title: `${STAGE_INFO[st][0]}: ${STAGE_INFO[st][1]}` }, STAGE_INFO[st][0]) : null;

const S = {
  specs: {}, errors: [], graph: null, sel: null, selLink: null, view: { x: 60, y: 40, k: 1 },
  run: null, dirty: false, runs: [], picked: new Set(), logTimer: null,
};

// ------------------------------------------------------------------ the graph

function emptyGraph(name = "untitled") { return { name, nodes: [], links: [], sweep: {} }; }
function nodeById(id) { return S.graph.nodes.find(n => n.id === id); }
function spec(n) { return S.specs[n.type]; }
function newId() { let i = 1; const ids = new Set(S.graph.nodes.map(n => n.id)); while (ids.has("n" + i)) i++; return "n" + i; }
function markDirty() { S.dirty = true; updateTitle(); }
function updateTitle() { document.title = `${S.dirty ? "• " : ""}${S.graph.name} · Video playground`; $("#btn-save").textContent = S.dirty ? "Save •" : "Save"; }

function addNode(type, x, y) {
  const sp = S.specs[type]; if (!sp) return;
  const params = {}; for (const p of sp.params) params[p.name] = p.default;
  const n = { id: newId(), type, params, pos: [Math.round(x), Math.round(y)] };
  S.graph.nodes.push(n); S.sel = n.id; S.selLink = null; markDirty(); render(); return n;
}

function removeNode(id) {
  S.graph.nodes = S.graph.nodes.filter(n => n.id !== id);
  S.graph.links = S.graph.links.filter(l => l.from[0] !== id && l.to[0] !== id);
  for (const k of Object.keys(S.graph.sweep || {})) if (k.startsWith(id + ".")) delete S.graph.sweep[k];
  if (S.sel === id) S.sel = null; markDirty(); render();
}

function duplicateNode(id) {
  const n = nodeById(id); if (!n) return;
  const c = JSON.parse(JSON.stringify(n)); c.id = newId(); c.pos = [n.pos[0] + 40, n.pos[1] + 160];
  S.graph.nodes.push(c);
  // the copy gets the same inputs, so that it is a second branch from the same place: an A/B test in 1 run
  for (const l of S.graph.links.filter(l => l.to[0] === id)) S.graph.links.push({ from: [...l.from], to: [c.id, l.to[1]] });
  S.sel = c.id; markDirty(); render();
}

function connect(from, to) {
  const a = nodeById(from[0]), b = nodeById(to[0]); if (!a || !b || a === b) return;
  const ot = spec(a).outputs.find(o => o.name === from[1]).type, it = spec(b).inputs.find(i => i.name === to[1]).type;
  if (!compatible(ot, it)) return toast(`${ot} cannot feed ${it}`);
  S.graph.links = S.graph.links.filter(l => !(l.to[0] === to[0] && l.to[1] === to[1]));
  S.graph.links.push({ from, to }); markDirty(); render();
}

// ------------------------------------------------------------------ the canvas

const canvas = $("#canvas"), world = $("#world"), wires = $("#wires"), nodesEl = $("#nodes");
function applyView() { world.style.transform = `translate(${S.view.x}px,${S.view.y}px) scale(${S.view.k})`; canvas.style.backgroundPosition = `${S.view.x}px ${S.view.y}px`; canvas.style.backgroundSize = `${22 * S.view.k}px ${22 * S.view.k}px`; }
function fitView() {
  if (!S.graph.nodes.length) { S.view = { x: 60, y: 40, k: 1 }; applyView(); return; }
  const els = [...nodesEl.querySelectorAll(".node")];
  const xs = S.graph.nodes.map(n => n.pos[0]), ys = S.graph.nodes.map(n => n.pos[1]);
  const x2 = Math.max(...S.graph.nodes.map((n, i) => n.pos[0] + (els[i]?.offsetWidth || 220)));
  const y2 = Math.max(...S.graph.nodes.map((n, i) => n.pos[1] + (els[i]?.offsetHeight || 120)));
  const r = canvas.getBoundingClientRect(), pad = 40, x1 = Math.min(...xs), y1 = Math.min(...ys);
  const k = Math.min(1, Math.max(0.3, Math.min((r.width - 2 * pad) / (x2 - x1), (r.height - 2 * pad) / (y2 - y1))));
  S.view = { k, x: pad - x1 * k + Math.max(0, (r.width - 2 * pad - (x2 - x1) * k) / 2), y: pad - y1 * k };
  applyView(); renderWires();
}
function toWorld(cx, cy) { const r = canvas.getBoundingClientRect(); return [(cx - r.left - S.view.x) / S.view.k, (cy - r.top - S.view.y) / S.view.k]; }

function nodeStatus(id) { return S.run && S.run.nodes[id] ? S.run.nodes[id] : null; }

function render() { renderNodes(); renderWires(); renderInspector(); updateTitle(); }

function renderNodes() {
  nodesEl.textContent = "";
  const linkedIn = new Set(S.graph.links.map(l => l.to.join("."))), linkedOut = new Set(S.graph.links.map(l => l.from.join(".")));
  for (const n of S.graph.nodes) {
    const sp = spec(n), st = nodeStatus(n.id);
    if (!sp) {
      nodesEl.append(h("div", { class: "node st-failed", "data-id": n.id, style: `left:${n.pos[0]}px;top:${n.pos[1]}px` },
        h("header", {}, h("span", { class: "dot" }), h("span", { class: "title" }, n.type), h("span", { class: "nid" }, n.id)),
        h("div", { class: "summary" }, "No such node type. Did a pack fail to load?")));
      continue;
    }
    if (n.type === "core.Note") {
      nodesEl.append(h("div", { class: `node note ${S.sel === n.id ? "selected" : ""}`, "data-id": n.id, style: `left:${n.pos[0]}px;top:${n.pos[1]}px` },
        h("header", {}, h("span", { class: "title" }, "Note"), h("span", { class: "nid" }, n.id)), h("div", { class: "note-text" }, n.params?.text || "")));
      continue;
    }
    const mp = sp.params.find(p => p.kind === "model");
    const feats = mp ? new Set(mp.choices.find(c => c.value === (n.params?.[mp.name] || mp.default))?.features || []) : null;
    const summary = sp.params.filter(p => n.params?.[p.name] !== undefined && n.params[p.name] !== "" && !p.multiline && (!p.needs || (feats && feats.has(p.needs))))
      .slice(0, 3).map(p => h("div", {}, `${p.name}: ${p.kind === "model" ? (p.choices.find(c => c.value === n.params[p.name])?.label || n.params[p.name]) : fmtVal(n.params[p.name])}`));
    const sweepKeys = Object.keys(S.graph.sweep || {}).filter(k => k.startsWith(n.id + "."));
    if (sweepKeys.length) summary.unshift(h("div", { style: "color:var(--warn)" }, `sweep: ${sweepKeys.map(k => k.split(".")[1]).join(", ")}`));
    const missing = sp.inputs.filter(i => !i.optional && !linkedIn.has(n.id + "." + i.name));
    if (missing.length) summary.unshift(h("div", { class: "needs" }, `needs a link: ${missing.map(i => i.name).join(", ")}`));
    const el = h("div", { class: `node cat-${sp.category} ${S.sel === n.id ? "selected" : ""} ${st ? "st-" + st.status : ""} ${missing.length ? "needs-link" : ""}`,
        "data-id": n.id, style: `left:${n.pos[0]}px;top:${n.pos[1]}px`, title: st && st.error ? st.error.slice(0, 400) : "" },
      h("header", {}, h("span", { class: "dot" }), h("span", { class: "title" }, sp.title), h("span", { class: "nid" }, n.id)),
      (sp.inputs.length || sp.outputs.length) ? h("div", { class: "ports" },
        h("div", { class: "ins" }, sp.inputs.map(i => h("div", { class: `port in ${linkedIn.has(n.id + "." + i.name) ? "linked" : (i.optional ? "" : "missing")} ${i.optional ? "optional" : ""}`,
          "data-port": i.name, "data-type": i.type, style: `--pc:${typeColor(i.type)}`, title: `${i.name}: ${i.type}${i.optional ? " (optional)" : ""}${i.doc ? "\n" + i.doc : ""}\nClick: the nodes that can give it. Drag: a link.` },
          h("i"), h("span", {}, i.name)))),
        h("div", { class: "outs" }, sp.outputs.map(o => h("div", { class: `port out ${linkedOut.has(n.id + "." + o.name) ? "linked" : ""}`,
          "data-port": o.name, "data-type": o.type, style: `--pc:${typeColor(o.type)}`, title: `${o.name}: ${o.type}${o.doc ? "\n" + o.doc : ""}\nClick: the nodes that can take it. Drag: a link.` },
          h("span", {}, o.name), h("i"))))) : null,
      summary.length ? h("div", { class: "summary" }, summary) : null,
      h("div", { class: `bar ${st && st.progress == null ? "indeterminate" : ""}` }, h("span", { style: st && st.progress != null ? `width:${Math.round(st.progress * 100)}%` : "" })));
    nodesEl.append(el);
  }
  renderProblems();
}

function portPos(nid, side, name) {
  const el = nodesEl.querySelector(`.node[data-id="${CSS.escape(nid)}"] .port.${side}[data-port="${CSS.escape(name)}"] i`);
  if (!el) return null;
  const r = el.getBoundingClientRect();
  return toWorld(r.left + r.width / 2, r.top + r.height / 2);
}

function curve(a, b) { const dx = Math.max(40, Math.abs(b[0] - a[0]) / 2); return `M${a[0]},${a[1]} C${a[0] + dx},${a[1]} ${b[0] - dx},${b[1]} ${b[0]},${b[1]}`; }

function renderWires(temp) {
  wires.textContent = "";
  const ns = "http://www.w3.org/2000/svg";
  S.graph.links.forEach((l, i) => {
    const a = portPos(l.from[0], "out", l.from[1]), b = portPos(l.to[0], "in", l.to[1]); if (!a || !b) return;
    const n = nodeById(l.from[0]), t = spec(n)?.outputs.find(o => o.name === l.from[1])?.type || "ANY";
    const p = document.createElementNS(ns, "path"); p.setAttribute("d", curve(a, b)); p.setAttribute("stroke", typeColor(t));
    if (S.selLink === i) p.classList.add("sel");
    const hit = document.createElementNS(ns, "path"); hit.setAttribute("d", curve(a, b)); hit.classList.add("hit");
    hit.addEventListener("pointerdown", e => { e.stopPropagation(); S.selLink = i; S.sel = null; render(); });
    wires.append(p, hit);
  });
  if (temp) {
    const p = document.createElementNS(ns, "path"); p.setAttribute("d", temp.reverse ? curve(temp.b, temp.a) : curve(temp.a, temp.b));
    p.setAttribute("stroke", typeColor(temp.type)); p.setAttribute("stroke-dasharray", "6 4"); wires.append(p);
  }
}

let drag = null;
canvas.addEventListener("pointerdown", e => {
  if (e.button !== 0) return;
  const port = e.target.closest(".port"), nodeEl = e.target.closest(".node");
  canvas.focus({ preventScroll: true });
  if (port && nodeEl) {
    e.preventDefault();
    const nid = nodeEl.dataset.id, name = port.dataset.port, side = port.classList.contains("in") ? "in" : "out";
    if (side === "in") {
      const ex = S.graph.links.find(l => l.to[0] === nid && l.to[1] === name);
      if (ex) {   // take the link from the input, to move it to a different input or to drop it
        const wasDirty = S.dirty; S.graph.links = S.graph.links.filter(l => l !== ex); markDirty(); renderNodes();
        drag = { kind: "link", from: ex.from, type: port.dataset.type, a: portPos(ex.from[0], "out", ex.from[1]), taken: ex, port: [nid, name], wasDirty };
      } else drag = { kind: "link", to: [nid, name], type: port.dataset.type, a: portPos(nid, "in", name), reverse: true };
    } else drag = { kind: "link", from: [nid, name], type: port.dataset.type, a: portPos(nid, "out", name) };
    drag.b = toWorld(e.clientX, e.clientY); drag.sx = e.clientX; drag.sy = e.clientY; drag.side = side; drag.port ||= [nid, name];
    renderWires(drag); markDrops(); return;
  }
  if (nodeEl) {
    const n = nodeById(nodeEl.dataset.id); S.sel = n.id; S.selLink = null;
    const [wx, wy] = toWorld(e.clientX, e.clientY);
    drag = { kind: "node", id: n.id, dx: wx - n.pos[0], dy: wy - n.pos[1], moved: false };
    renderNodes(); renderWires(); renderInspector(); return;
  }
  drag = { kind: "pan", x: e.clientX, y: e.clientY, vx: S.view.x, vy: S.view.y, moved: false }; canvas.classList.add("panning");
});

function markDrops() {
  nodesEl.querySelectorAll(".port").forEach(p => {
    const want = drag.reverse ? "out" : "in";
    p.classList.toggle("drop-ok", p.classList.contains(want) && compatible(drag.reverse ? p.dataset.type : drag.type, drag.reverse ? drag.type : p.dataset.type));
  });
}

window.addEventListener("pointermove", e => {
  if (!drag) return;
  if (drag.kind === "pan") {
    S.view.x = drag.vx + e.clientX - drag.x; S.view.y = drag.vy + e.clientY - drag.y; drag.moved = true; applyView();
  } else if (drag.kind === "node") {
    const n = nodeById(drag.id), [wx, wy] = toWorld(e.clientX, e.clientY);
    n.pos = [Math.round(wx - drag.dx), Math.round(wy - drag.dy)]; drag.moved = true;
    const el = nodesEl.querySelector(`.node[data-id="${CSS.escape(n.id)}"]`); el.style.left = n.pos[0] + "px"; el.style.top = n.pos[1] + "px";
    renderWires();
  } else if (drag.kind === "link") { drag.b = toWorld(e.clientX, e.clientY); renderWires(drag); }
});

window.addEventListener("pointerup", e => {
  if (!drag) return;
  const d = drag; drag = null; canvas.classList.remove("panning");
  if (d.kind === "pan" && !d.moved) { S.sel = null; S.selLink = null; render(); }
  if (d.kind === "node" && d.moved) markDirty();
  if (d.kind === "link" && Math.hypot(e.clientX - d.sx, e.clientY - d.sy) < 5) {   // a click on a port, not a drag
    nodesEl.querySelectorAll(".drop-ok").forEach(p => p.classList.remove("drop-ok"));
    if (d.taken) { S.graph.links.push(d.taken); S.dirty = d.wasDirty; }   // a click changes nothing
    render(); openSuggest(d.side, d.port, d.type, e.clientX, e.clientY); return;
  }
  if (d.kind === "link") {
    const port = document.elementFromPoint(e.clientX, e.clientY)?.closest(".port"), nodeEl = port?.closest(".node");
    nodesEl.querySelectorAll(".drop-ok").forEach(p => p.classList.remove("drop-ok"));
    if (port && nodeEl) {
      const target = [nodeEl.dataset.id, port.dataset.port];
      if (!d.reverse && port.classList.contains("in")) connect(d.from, target);
      else if (d.reverse && port.classList.contains("out")) connect(target, d.to);
      else render();
    } else render();
  }
});

canvas.addEventListener("wheel", e => {
  e.preventDefault();
  const r = canvas.getBoundingClientRect(), mx = e.clientX - r.left, my = e.clientY - r.top;
  const k = Math.min(2, Math.max(0.25, S.view.k * Math.exp(-e.deltaY * 0.0015)));
  S.view.x = mx - (mx - S.view.x) * k / S.view.k; S.view.y = my - (my - S.view.y) * k / S.view.k; S.view.k = k;
  applyView(); renderWires();
}, { passive: false });

canvas.addEventListener("dragover", e => e.preventDefault());
canvas.addEventListener("drop", e => {
  e.preventDefault(); const t = e.dataTransfer.getData("text/node-type"); if (!t) return;
  const [x, y] = toWorld(e.clientX, e.clientY); addNode(t, x - 90, y - 20);
});

window.addEventListener("keydown", e => {
  const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
  if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); save(); return; }
  if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); runGraph(); return; }
  if (e.key === "Escape") { closeModal(); closeSuggest(); endTour(); return; }
  if (typing) return;
  if ((e.metaKey || e.ctrlKey) && e.key === "d" && S.sel) { e.preventDefault(); duplicateNode(S.sel); return; }
  if (e.key === "Delete" || e.key === "Backspace") {
    if (S.sel) { e.preventDefault(); removeNode(S.sel); }
    else if (S.selLink != null) { e.preventDefault(); S.graph.links.splice(S.selLink, 1); S.selLink = null; markDirty(); render(); }
  }
  if (e.key === "f") fitView();
});

// ------------------------------------------------------------------ the suggestions: a click on a port

function fits(side, type, sp) {   // the ports of a node type that a port of this type can link to
  const ports = side === "out" ? sp.inputs : sp.outputs;
  return ports.filter(p => side === "out" ? compatible(type, p.type) : compatible(p.type, type))
    .map(p => ({ port: p, exact: p.type === type, any: p.type === "ANY" || type === "ANY" }));
}

function openSuggest(side, [nid, pname], type, cx, cy) {
  closeSuggest(); hideCard();
  const n = nodeById(nid), sp = spec(n), me = (side === "out" ? sp.outputs : sp.inputs).find(p => p.name === pname);
  const rows = [];
  for (const o of Object.values(S.specs)) {
    if (o.type === "core.Note") continue;
    for (const f of fits(side, type, o)) rows.push({ sp: o, ...f });
  }
  const order = { result: 0, check: 1, step: 2, start: 3 };
  rows.sort((a, b) => (a.any - b.any) || (b.exact - a.exact) || (order[a.sp.stage] - order[b.sp.stage]) || a.sp.title.localeCompare(b.sp.title));
  const place = (o, p) => {
    closeSuggest();
    const pos = side === "out" ? [n.pos[0] + 300, n.pos[1]] : [n.pos[0] - 300, n.pos[1]];
    while (S.graph.nodes.some(x => Math.abs(x.pos[0] - pos[0]) < 120 && Math.abs(x.pos[1] - pos[1]) < 80)) pos[1] += 110;
    const m = addNode(o.type, pos[0], pos[1]);
    if (side === "out") connect([nid, pname], [m.id, p.name]); else connect([m.id, p.name], [nid, pname]);
  };
  const q = h("input", { type: "search", placeholder: "Find a node", "aria-label": "Find a node" });
  const list = h("div", { class: "sg-list" });
  const fill = () => {
    list.textContent = ""; const t = q.value.toLowerCase(); let last = null;
    for (const r of rows) {
      if (t && !(r.sp.title + " " + r.sp.doc).toLowerCase().includes(t)) continue;
      const group = r.any ? "Also: nodes that take any type" : (side === "out" ? "Nodes that take this" : "Nodes that give this");
      if (group !== last) { list.append(h("p", { class: "lg-h" }, group)); last = group; }
      list.append(h("button", { class: "sg-item", style: `border-left-color:${catColor(r.sp.category)}`,
          onmouseenter: e => showCard(r.sp, e.currentTarget), onmouseleave: hideCard, onclick: () => { hideCard(); place(r.sp, r.port); } },
        h("span", { class: "pal-title" }, r.sp.title), stageTag(r.sp.stage),
        h("span", { class: "muted sg-port" }, side === "out" ? `→ ${r.port.name}` : `${r.port.name} →`)));
    }
    if (!list.children.length) list.append(h("p", { class: "hint" }, "No node fits."));
  };
  q.addEventListener("input", fill); fill();
  const box = h("div", { class: "suggest", role: "dialog", "aria-label": "Nodes to link" },
    h("div", { class: "sg-head" }, typeDot(type), h("b", {}, `${sp.title} · ${pname}`), " ", h("span", { class: "muted" }, `${side === "out" ? "output" : "input"}, ${type.toLowerCase()}`),
      h("div", { class: "muted" }, (me && me.doc) || TYPE_INFO[type] || "")),
    h("p", { class: "hint", style: "margin:4px 0" }, side === "out" ? "Click a node to add it after this one, with a link from this output." : "Click a node to add it before this one, with a link to this input."),
    q, list);
  document.body.append(box);
  box.style.left = Math.min(cx + 8, innerWidth - box.offsetWidth - 8) + "px"; box.style.top = Math.max(8, Math.min(cy - 20, innerHeight - box.offsetHeight - 8)) + "px";
  q.focus();
  setTimeout(() => window.addEventListener("pointerdown", outside, true));
}
function outside(e) { if (!e.target.closest(".suggest") && !e.target.closest(".hovercard")) closeSuggest(); }
function closeSuggest() { $(".suggest")?.remove(); hideCard(); window.removeEventListener("pointerdown", outside, true); }

// ------------------------------------------------------------------ the palette

let palStage = "";
function renderLegend() {
  const el = $("#legend"); el.textContent = "";
  el.append(h("details", { open: localStorage.getItem("legend") === "open" ? true : null,
      ontoggle: e => localStorage.setItem("legend", e.target.open ? "open" : "closed") },
    h("summary", {}, "What the colours mean", h("div", { class: "lg-mini" }, Object.keys(CAT_INFO).map(c => h("span", {}, h("i", { class: "lg-bar", style: `background:${catColor(c)}` }), c)))),
    h("p", { class: "lg-h" }, "The colour of a node: its pack"),
    Object.entries(CAT_INFO).map(([c, [, d]]) => h("div", { class: "lg-row" }, h("i", { class: "lg-bar", style: `background:${catColor(c)}` }), h("span", {}, h("b", {}, c), ": ", d))),
    h("p", { class: "lg-h" }, "The colour of a dot: the type of data"),
    h("p", { class: "hint" }, "Dots on the left of a node are its inputs: what it needs. Dots on the right are its outputs: what it gives. A link goes from an output to an input of the same colour."),
    Object.entries(TYPE_INFO).filter(([t]) => t !== "ANY").map(([t, d]) => h("div", { class: "lg-row" }, typeDot(t), h("span", {}, h("b", {}, t.toLowerCase()), ": ", d))),
    h("p", { class: "hint" }, "A file, an audio, a video and a picture can all feed an input for a file."),
    h("p", { class: "lg-h" }, "The tag: where the node goes in a pipeline"),
    Object.entries(STAGE_INFO).map(([k, [, d]]) => h("div", { class: "lg-row" }, stageTag(k), h("span", {}, d))),
    h("p", { class: "lg-h" }, "The dot in the title of a node: its status"),
    [["var(--line)", "not run"], ["var(--run)", "running"], ["var(--ok)", "done"], ["var(--cached)", "from the cache: same key, so it did not run again"], ["var(--danger)", "failed"]]
      .map(([c, d]) => h("div", { class: "lg-row" }, h("i", { class: "tdot full", style: `--pc:${c}` }), h("span", {}, d)))));
}

function portList(items, side) {
  return h("ul", { class: "plist" }, items.map(x => h("li", {}, typeDot(x.type), h("b", {}, x.name), " ", h("span", { class: "muted" }, x.type.toLowerCase() + (x.optional ? ", optional" : "")),
    (x.doc || TYPE_INFO[x.type]) ? h("div", { class: "muted" }, x.doc || TYPE_INFO[x.type]) : null)));
}

function nodeCard(sp) {   // what a node does, needs and gives: the hover card of the palette and of the suggestions
  return h("div", { class: "ncard" },
    h("div", { class: "ncard-h", style: `border-left-color:${catColor(sp.category)}` }, h("b", {}, sp.title), " ", stageTag(sp.stage)),
    h("p", {}, sp.doc),
    sp.inputs.length ? [h("p", { class: "lg-h" }, "Needs (inputs)"), portList(sp.inputs)] : h("p", { class: "muted" }, "Needs no input: it starts a pipeline."),
    sp.outputs.length ? [h("p", { class: "lg-h" }, "Gives (outputs)"), portList(sp.outputs)] : h("p", { class: "muted" }, "Gives nothing."));
}

let hoverEl = null;
function showCard(sp, anchor) {
  hideCard(); const r = anchor.getBoundingClientRect();
  hoverEl = h("div", { class: "hovercard" }, nodeCard(sp)); document.body.append(hoverEl);
  const hh = hoverEl.offsetHeight; hoverEl.style.left = (r.right + 8) + "px"; hoverEl.style.top = Math.max(8, Math.min(innerHeight - hh - 8, r.top - 8)) + "px";
}
function hideCard() { hoverEl?.remove(); hoverEl = null; }

function renderPalette() {
  renderLegend();
  const q = $("#palette-search").value.toLowerCase(), list = $("#palette-list"); list.textContent = "";
  list.append(h("div", { class: "stage-filter", role: "group", "aria-label": "Show the nodes of 1 stage" },
    ["", "start", "step", "check", "result"].map(k => h("button", { class: palStage === k ? "on" : "", "aria-pressed": String(palStage === k),
      title: k ? STAGE_INFO[k][1] : "all the nodes", onclick: () => { palStage = k; renderPalette(); } }, k || "all"))));
  const byCat = {};
  for (const sp of Object.values(S.specs)) {
    if (q && !(sp.title + " " + sp.type + " " + sp.doc).toLowerCase().includes(q)) continue;
    if (palStage && sp.stage !== palStage) continue;
    (byCat[sp.category] ||= []).push(sp);
  }
  for (const cat of Object.keys(byCat).sort()) {
    list.append(h("h3", { style: `border-left:4px solid ${catColor(cat)};padding-left:6px` }, cat));
    for (const sp of byCat[cat].sort((a, b) => a.title.localeCompare(b.title)))
      list.append(h("button", { class: "pal-item", draggable: "true", style: `border-left-color:${catColor(sp.category)}`,
        "aria-description": sp.doc,
        onmouseenter: e => showCard(sp, e.currentTarget), onmouseleave: hideCard, onfocus: e => showCard(sp, e.currentTarget), onblur: hideCard,
        ondragstart: e => { hideCard(); e.dataTransfer.setData("text/node-type", sp.type); },
        onclick: () => { hideCard(); const r = canvas.getBoundingClientRect(); const [x, y] = toWorld(r.left + r.width / 2, r.top + r.height / 3); addNode(sp.type, x - 90 + Math.random() * 40, y + Math.random() * 40); } },
        h("span", { class: "pal-title" }, sp.title),
        h("span", { class: "pal-outs" }, sp.outputs.map(o => typeDot(o.type))),
        sp.stage !== "step" ? stageTag(sp.stage) : null));
  }
  const pe = $("#pack-errors"); pe.textContent = "";
  for (const e of S.errors) pe.append(h("p", { class: "err" }, `The pack ${e.pack} did not load:`), h("pre", {}, e.error));
}
$("#palette-search").addEventListener("input", renderPalette);

// ------------------------------------------------------------------ the inspector

function fmtVal(v) { if (v === true) return "on"; if (v === false) return "off"; const s = typeof v === "object" ? JSON.stringify(v) : String(v); return s.length > 40 ? s.slice(0, 40) + "…" : s; }

function coerce(p, v) {
  if (p.kind === "number") return v === "" ? null : parseFloat(v);
  if (p.kind === "int") return v === "" ? null : parseInt(v, 10);
  if (p.kind === "bool") return v === true || v === "true" || v === "on" || v === "1";
  return v;
}

function paramField(n, p) {
  const key = `${n.id}.${p.name}`, sweeping = S.graph.sweep && key in S.graph.sweep, id = `p-${n.id}-${p.name}`;
  const set = v => { n.params[p.name] = v; markDirty(); renderNodes(); renderWires(); };
  let input;
  if (sweeping) {
    input = h("input", { type: "text", id, value: S.graph.sweep[key].map(String).join(", "), title: "The values, with commas between them: 1 run for each value",
      onchange: e => { S.graph.sweep[key] = e.target.value.split(",").map(s => s.trim()).filter(s => s !== "").map(s => coerce(p, s)); markDirty(); renderNodes(); } });
  } else if (p.kind === "model") {
    const cur = n.params[p.name] || p.default, known = p.choices.some(c => c.value === cur);
    const sel = h("select", { id, onchange: e => { set(e.target.value); renderInspector(); } },
      known ? null : h("option", { value: cur, selected: true }, `${cur} (not in the list, or turned off)`),
      p.choices.map(c => h("option", { value: c.value, selected: c.value === cur }, c.label)));
    const note = p.choices.find(c => c.value === cur)?.note;
    input = h("div", {}, sel, note ? h("div", { class: "pdoc" }, note) : null,
      h("button", { type: "button", class: "linkish", onclick: openModels }, `Models: add or change a ${p.role}`));
  } else if (p.kind === "bool") {
    input = h("div", { class: "check-row" }, h("input", { type: "checkbox", id, checked: !!n.params[p.name], onchange: e => set(e.target.checked) }), h("span", {}, n.params[p.name] ? "on" : "off"));
  } else if (p.kind === "choice" || (p.choices && !p.suggest)) {
    input = h("select", { id, onchange: e => set(e.target.value) }, (p.choices || []).map(c => h("option", { value: c, selected: c === n.params[p.name] }, c)));
  } else if (p.multiline) {
    input = h("textarea", { id, rows: 4, oninput: e => set(e.target.value) }); input.value = n.params[p.name] ?? "";
  } else {
    const isNum = p.kind === "number" || p.kind === "int";
    const listId = p.suggest && p.choices ? `dl-${n.id}-${p.name}` : null;
    input = h("input", { type: isNum ? "number" : "text", id, value: n.params[p.name] ?? "", step: p.step ?? (p.kind === "int" ? 1 : "any"), min: p.min, max: p.max, list: listId,
      onchange: e => set(coerce(p, e.target.value)) });
    if (listId) input = h("div", {}, input, h("datalist", { id: listId }, p.choices.map(c => h("option", { value: c }))));
    if (p.pick) {
      const field = input;
      input = h("div", { class: "pick-row" }, field, h("button", { type: "button", title: `Open Finder to choose a ${p.pick}`, onclick: async e => {
        const b = e.currentTarget; b.disabled = true; b.textContent = "Finder is open…";
        try {
          const r = await api("/api/pick", { body: { kind: p.pick, start: n.params[p.name] || "" } });
          if (r.path) { set(r.path); renderInspector(); } else if (r.error) toast(r.error);
        } catch (x) { toast(x.message); }
        finally { b.disabled = false; b.textContent = "Choose…"; }
      } }, "Choose…"));
    }
  }
  const canSweep = p.kind !== "text" || !p.multiline;
  return h("div", { class: `param ${sweeping ? "sweeping" : ""}` },
    h("label", { for: id }, h("span", {}, p.name),
      canSweep ? h("button", { class: "sweep-btn", type: "button", title: "Sweep: run the graph once for each of several values of this parameter",
        onclick: () => { S.graph.sweep ||= {}; if (sweeping) delete S.graph.sweep[key]; else S.graph.sweep[key] = [n.params[p.name]]; markDirty(); render(); } }, sweeping ? "1 value" : "sweep") : null),
    input, p.doc ? h("div", { class: "pdoc" }, p.doc) : null);
}

function fileUrl(p) { return "/files" + p.split("/").map(encodeURIComponent).join("/"); }
function reveal(p) { api("/api/reveal", { body: { path: p } }).catch(e => toast(e.message)); }

function outputView(name, type, v) {
  const box = h("div", { class: "out-item" }, h("div", { class: "oname" }, name, h("span", {}, type)));
  if (v == null) { box.append(h("div", { class: "hint" }, "none")); return box; }
  if (typeof v === "string" && v.startsWith("/") && (MEDIA.has(type) || type === "WORKSPACE" || type === "ANY")) {
    const ext = (v.split(".").pop() || "").toLowerCase();
    if (["mp4", "mov", "webm", "m4v"].includes(ext)) box.append(h("video", { src: fileUrl(v), controls: true, preload: "metadata" }));
    else if (["wav", "mp3", "m4a", "aiff", "aif", "flac", "ogg"].includes(ext)) box.append(h("audio", { src: fileUrl(v), controls: true, preload: "metadata" }));
    else if (["png", "jpg", "jpeg", "gif", "webp"].includes(ext)) box.append(h("a", { href: fileUrl(v), target: "_blank" }, h("img", { src: fileUrl(v), alt: name })));
    else if (["json", "txt", "md", "srt", "vtt", "py", "log", "csv"].includes(ext)) {
      const pre = h("pre", {}, "…"); box.append(pre); api("/api/text?path=" + encodeURIComponent(v)).then(t => pre.textContent = t).catch(e => pre.textContent = e.message);
    }
    box.append(h("div", { class: "btn-row" }, h("span", { class: "path" }, v), h("button", { onclick: () => reveal(v) }, "Show in Finder")));
    return box;
  }
  box.append(h("pre", {}, typeof v === "object" ? JSON.stringify(v, null, 1) : String(v)));
  return box;
}

function renderInspector() {
  const el = $("#inspector"); el.textContent = ""; clearInterval(S.logTimer);
  const n = S.sel && nodeById(S.sel);
  if (!n) return renderGraphInfo(el);
  const sp = spec(n);
  if (!sp) { el.append(h("h2", {}, n.type), h("p", { class: "err" }, "No such node type."), h("button", { class: "danger", onclick: () => removeNode(n.id) }, "Delete")); return; }
  el.append(h("h2", { style: `border-left:4px solid ${catColor(sp.category)};padding-left:8px` }, sp.title, " ", stageTag(sp.stage)),
    h("div", { class: "type" }, `${sp.type} · ${n.id}`), sp.doc ? h("p", { class: "doc" }, sp.doc) : null);
  el.append(h("div", { class: "btn-row" },
    h("button", { class: "primary", onclick: () => runGraph({ targets: [n.id] }), title: "Run this node and the nodes it needs" }, "Run to here"),
    h("button", { onclick: () => runGraph({ targets: [n.id], fresh: [n.id] }), title: "Run this node again with no cache: for a new take of a voice" }, "Run again, no cache"),
    h("button", { onclick: () => duplicateNode(n.id), title: "A copy with the same inputs (⌘D): a second branch to compare" }, "Duplicate"),
    h("button", { onclick: () => openBuild({ target: n.type.split(".")[0] + ".py", nodeTitle: sp.title }), title: "Claude changes the file of this node; you read the changes, then keep them or not" }, "Change with Claude"),
    h("button", { class: "danger", onclick: () => removeNode(n.id) }, "Delete")));
  if (sp.params.length) {
    el.append(h("h3", {}, "Parameters"));
    const mp = sp.params.find(p => p.kind === "model");
    const feats = mp ? new Set(mp.choices.find(c => c.value === (n.params[mp.name] || mp.default))?.features || []) : null;
    for (const p of sp.params) if (!p.needs || (feats && feats.has(p.needs))) el.append(paramField(n, p));
  }
  const ioRow = (side, x) => {
    const link = side === "in" ? S.graph.links.find(l => l.to[0] === n.id && l.to[1] === x.name) : null;
    const outs = side === "out" ? S.graph.links.filter(l => l.from[0] === n.id && l.from[1] === x.name).length : 0;
    return h("li", {}, typeDot(x.type), h("b", {}, x.name), " ", h("span", { class: "muted" }, x.type.toLowerCase() + (x.optional ? ", optional" : "")),
      h("div", { class: "muted" }, x.doc || TYPE_INFO[x.type] || ""),
      h("div", { class: "muted" }, side === "in" ? (link ? `from ${spec(nodeById(link.from[0]))?.title || link.from[0]} (${link.from[0]}) · ${link.from[1]}` : (x.optional ? "not linked: the node works without it" : "not linked: link it before you run")) : (outs ? `goes to ${outs} node${outs > 1 ? "s" : ""}` : "not used by a node yet")),
      h("button", { class: "linkish", onclick: ev => { const r = ev.target.getBoundingClientRect(); openSuggest(side, [n.id, x.name], x.type, r.left, r.bottom); } },
        side === "in" ? "Add a node that gives this…" : "Add a node that takes this…"));
  };
  if (sp.inputs.length) el.append(h("h3", {}, "Inputs: what it needs"), h("ul", { class: "plist" }, sp.inputs.map(i => ioRow("in", i))));
  if (sp.outputs.length) el.append(h("h3", {}, "Outputs: what it gives"), h("ul", { class: "plist" }, sp.outputs.map(o => ioRow("out", o))));
  const st = nodeStatus(n.id);
  if (!st) { if (S.run) el.append(h("h3", {}, "Result"), h("p", { class: "hint" }, "This node is not in the run that is shown.")); return; }
  el.append(h("h3", {}, `Result of run ${S.run.id}`),
    h("dl", { class: "kv" }, h("dt", {}, "status"), h("dd", {}, h("span", { class: `badge ${st.status}` }, st.status), st.from_run ? ` from run ${st.from_run}` : ""),
      h("dt", {}, "time"), h("dd", {}, st.seconds != null ? `${st.seconds} s` : "…"), h("dt", {}, "key"), h("dd", {}, st.key || "…"),
      st.note ? [h("dt", {}, "note"), h("dd", {}, st.note)] : null));
  if (st.error) el.append(h("pre", { class: "err", style: "margin-top:6px" }, st.error));
  if (st.kept) el.append(h("p", { class: "hint" }, "The files of the failed node: ", h("span", { class: "path" }, st.kept)));
  if (st.outputs) for (const o of sp.outputs) el.append(outputView(o.name, o.type, st.outputs[o.name]));
  const logBox = h("pre", { class: "log" }, "");
  el.append(h("h3", {}, "Log"), logBox);
  const loadLog = () => api(`/api/runs/${S.run.id}/log/${n.id}?tail=300`).then(t => { const end = logBox.scrollTop + logBox.clientHeight >= logBox.scrollHeight - 8; logBox.textContent = t || "(empty)"; if (end) logBox.scrollTop = logBox.scrollHeight; }).catch(() => {});
  loadLog(); if (st.status === "running") S.logTimer = setInterval(loadLog, 1500);
}

function renderGraphInfo(el) {
  el.append(h("h2", {}, S.graph.name), h("div", { class: "type" }, `${S.graph.nodes.length} nodes · ${S.graph.links.length} links`));
  const sw = Object.entries(S.graph.sweep || {});
  if (sw.length) {
    const count = sw.reduce((a, [, v]) => a * Math.max(1, v.length), 1);
    el.append(h("h3", {}, "Sweep"), h("p", {}, `Run makes ${count} runs, 1 for each combination:`),
      h("dl", { class: "kv" }, sw.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v.map(String).join(", "))])),
      h("div", { class: "btn-row" }, h("button", { onclick: () => { S.graph.sweep = {}; markDirty(); render(); } }, "Remove the sweep")));
  }
  const errs = h("div", {}, h("p", { class: "hint" }, "…")); el.append(h("h3", {}, "Check"), errs);
  api("/api/validate", { body: { graph: S.graph } }).then(r => { errs.textContent = ""; errs.append(r.errors.length ? h("ul", { class: "err" }, r.errors.map(e => h("li", {}, e))) : h("p", {}, "The graph can run.")); });
  if (S.run) el.append(h("h3", {}, "Run that is shown"), h("dl", { class: "kv" }, h("dt", {}, "run"), h("dd", {}, S.run.id), h("dt", {}, "status"), h("dd", {}, h("span", { class: `badge ${S.run.status}` }, S.run.status)),
    h("dt", {}, "time"), h("dd", {}, S.run.seconds != null ? `${S.run.seconds} s` : "…"),
    Object.keys(S.run.overrides || {}).length ? [h("dt", {}, "values"), h("dd", {}, JSON.stringify(S.run.overrides))] : null),
    S.run.error ? h("pre", { class: "err" }, S.run.error) : null);
  el.append(h("h3", {}, "How to use it"), h("div", { class: "btn-row" },
      h("button", { onclick: () => window.open("/ui/learn.html", "_blank") }, "Watch the guide"), h("button", { onclick: startTour }, "Take the tour")),
    h("ul", { class: "hint" },
    h("li", {}, "Click a dot on a node to see the nodes that fit it. Click one, and it is added with its link."),
    h("li", {}, "Click a node to set its parameters and to see its result: video, audio, pictures, the log."),
    h("li", {}, "A node with the same code, parameters and inputs does not run again: its result comes from the cache. Change 1 parameter, and only that node and the nodes after it run."),
    h("li", {}, "To compare 2 settings: Duplicate a node (⌘D) and change the copy, or use sweep on a parameter. Then open Runs and compare."),
    h("li", {}, "Keys: ⌘S save, ⌘Enter run, ⌘D duplicate, Delete removes the node or the link that is selected.")));
}

// ------------------------------------------------------------------ runs

// The necessary inputs with no link, in the nodes that a run needs: all the nodes, or the targets and the nodes before them.
function missingLinks(targets) {
  let ids = S.graph.nodes.filter(n => n.type !== "core.Note").map(n => n.id);
  if (targets) {
    const need = new Set(), stack = [...targets];
    while (stack.length) { const id = stack.pop(); if (need.has(id)) continue; need.add(id); S.graph.links.filter(l => l.to[0] === id).forEach(l => stack.push(l.from[0])); }
    ids = [...need];
  }
  const linked = new Set(S.graph.links.map(l => l.to.join("."))), out = [];
  for (const id of ids) {
    const sp = spec(nodeById(id)); if (!sp) continue;
    for (const i of sp.inputs) if (!i.optional && !linked.has(id + "." + i.name)) out.push({ nid: id, title: sp.title, input: i.name, type: i.type, doc: i.doc });
  }
  return out;
}

// The bar on the canvas: why the graph cannot run, or why the last run stopped.
function renderProblems() {
  const box = $("#problems"); if (!box) return;
  box.textContent = ""; box.hidden = true;
  const close = h("button", { class: "linkish close", title: "Close", onclick: () => { S.blocked = null; S.closedRun = S.run?.id; renderProblems(); } }, "×");
  if (S.blocked) {
    const miss = missingLinks(S.blocked.targets);
    if (!miss.length) { S.blocked = null; toast("All the necessary links are there: the graph can run now."); }
    else {
      box.hidden = false; box.className = "problems";
      box.append(close, h("strong", {}, `The graph did not run: ${miss.length} necessary input${miss.length > 1 ? "s have" : " has"} no link`),
        h("ul", {}, miss.map(m => h("li", {},
          h("button", { class: "linkish", onclick: () => { S.sel = m.nid; render(); } }, `${m.title} (${m.nid})`), ` needs a link to its input ${m.input} (${m.type.toLowerCase()})`,
          m.doc ? h("span", { class: "muted" }, ` — ${m.doc}`) : null, " ",
          h("button", { class: "linkish", onclick: ev => { S.sel = m.nid; render(); const r = ev.target.getBoundingClientRect(); openSuggest("in", [m.nid, m.input], m.type, r.left, r.bottom); } }, "Add a node that gives this…")))));
      return;
    }
  }
  const r = S.run;
  if (r && r.status === "failed" && S.closedRun !== r.id) {
    const failed = Object.entries(r.nodes || {}).filter(([, s]) => s.status === "failed");
    const last = t => (t || "").trim().split("\n").filter(Boolean).slice(-1)[0] || "failed";
    box.hidden = false; box.className = "problems";
    box.append(close, h("strong", {}, `The run stopped (${r.id})`),
      failed.length ? h("ul", {}, failed.map(([id, s]) => h("li", {}, h("button", { class: "linkish", onclick: () => { S.sel = id; render(); } }, `${spec(nodeById(id))?.title || id} (${id})`), `: ${last(s.error)}`)))
        : h("pre", {}, (r.error || "failed").slice(-800)));
  }
}

async function runGraph(opts = {}) {
  const miss = missingLinks(opts.targets);
  if (miss.length) { S.blocked = { targets: opts.targets }; S.sel = S.sel && miss.some(m => m.nid === S.sel) ? S.sel : miss[0].nid; render(); return; }
  S.blocked = null;
  try {
    const sweep = Object.keys(S.graph.sweep || {}).length && !opts.targets ? S.graph.sweep : null;
    const r = await api("/api/run", { body: { graph: S.graph, name: S.graph.name, targets: opts.targets, fresh: opts.fresh, sweep } });
    toast(r.runs.length > 1 ? `${r.runs.length} runs are in the queue` : "The run is in the queue");
    await showRun(r.runs[0]); refreshRuns();
  } catch (e) { toast(e.data && e.data.errors ? e.data.errors.join("\n") : e.message, 8000); }
}

async function showRun(id) {
  S.run = await api("/api/runs/" + id); render(); updateRunStatus(); poll();
}

let pollTimer = null;
function poll() {
  clearTimeout(pollTimer);
  if (!S.run || !["queued", "running"].includes(S.run.status)) return;
  pollTimer = setTimeout(async () => {
    try {
      const before = JSON.stringify(Object.values(S.run.nodes).map(s => [s.status, s.progress]));
      S.run = await api("/api/runs/" + S.run.id);
      const after = JSON.stringify(Object.values(S.run.nodes).map(s => [s.status, s.progress]));
      if (before !== after) { renderNodes(); renderWires(); if (!S.sel || nodeStatus(S.sel)?.status !== "running" || !S.logTimer) renderInspector(); }
      updateRunStatus(); if (!["queued", "running"].includes(S.run.status)) { refreshRuns(); renderInspector(); renderProblems(); }
    } catch (e) { }
    poll();
  }, 1000);
}

function updateRunStatus() {
  const r = S.run, el = $("#run-status");
  if (!r) { el.textContent = ""; $("#btn-stop").disabled = true; return; }
  const c = {}; for (const s of Object.values(r.nodes)) c[s.status] = (c[s.status] || 0) + 1;
  el.textContent = `run ${r.id}: ${r.status}${r.seconds != null ? ` in ${r.seconds} s` : ""} · ` + Object.entries(c).map(([k, v]) => `${v} ${k}`).join(", ");
  $("#btn-stop").disabled = !["queued", "running"].includes(r.status);
}

async function refreshRuns() {
  S.runs = await api("/api/runs").catch(() => []);
  if (!$("#runs").hidden) renderRuns();
}

function renderRuns() {
  const list = $("#runs-list"); list.textContent = "";
  const t = h("table", {}, h("thead", {}, h("tr", {}, ["", "run", "graph", "status", "time", "values", "nodes", ""].map(x => h("th", {}, x)))));
  const tb = h("tbody");
  for (const r of S.runs) {
    const tr = h("tr", { class: S.run && S.run.id === r.id ? "current" : "", onclick: e => { if (!e.target.closest("input,button")) showRun(r.id); } },
      h("td", {}, h("input", { type: "checkbox", "aria-label": "Select for compare", checked: S.picked.has(r.id),
        onchange: e => { e.target.checked ? S.picked.add(r.id) : S.picked.delete(r.id); $("#btn-compare").disabled = S.picked.size !== 2; } })),
      h("td", {}, r.id), h("td", {}, r.name || ""), h("td", {}, h("span", { class: `badge ${r.status}` }, r.status)),
      h("td", {}, r.seconds != null ? `${r.seconds} s` : ""), h("td", {}, Object.keys(r.overrides || {}).length ? JSON.stringify(r.overrides) : ""),
      h("td", {}, Object.entries(r.counts || {}).map(([k, v]) => `${v} ${k}`).join(", ")),
      h("td", {}, ["queued", "running"].includes(r.status) ? h("button", { onclick: () => api(`/api/runs/${r.id}/stop`, { body: {} }).then(refreshRuns) }, "Stop")
        : h("button", { onclick: () => loadRunGraph(r.id), title: "Open the graph as it was in this run" }, "Open graph")));
    tb.append(tr);
  }
  t.append(tb); list.append(S.runs.length ? t : h("p", { class: "hint", style: "padding:10px" }, "No runs yet."));
  $("#btn-compare").disabled = S.picked.size !== 2;
}

async function loadRunGraph(id) {
  if (S.dirty && !await confirmBox("The graph has changes that are not saved. Open the graph of the run?")) return;
  const r = await api("/api/runs/" + id); S.graph = r.graph; S.graph.sweep ||= {}; S.dirty = true; S.sel = null; S.run = r;
  render(); updateRunStatus();
}

async function compareRuns() {
  const [a, b] = [...S.picked], A = await api("/api/runs/" + a), B = await api("/api/runs/" + b);
  const pa = Object.fromEntries(A.graph.nodes.map(n => [n.id, n])), pb = Object.fromEntries(B.graph.nodes.map(n => [n.id, n]));
  const ids = [...new Set([...Object.keys(A.nodes), ...Object.keys(B.nodes)])];
  let onlyDiff = true;
  const body = h("div");
  const draw = () => {
    body.textContent = "";
    for (const id of ids) {
      const sa = A.nodes[id], sb = B.nodes[id], same = sa && sb && sa.key === sb.key;
      if (onlyDiff && same) continue;
      const na = pa[id], nb = pb[id], sp = S.specs[(na || nb).type];
      const keys = [...new Set([...Object.keys(na?.params || {}), ...Object.keys(nb?.params || {})])].filter(k => JSON.stringify(na?.params?.[k]) !== JSON.stringify(nb?.params?.[k]));
      const col = (st) => h("div", {}, st ? [h("div", {}, h("span", { class: `badge ${st.status}` }, st.status), st.seconds != null ? ` ${st.seconds} s` : ""),
        st.error ? h("pre", { class: "err" }, st.error.slice(0, 1500)) : null,
        st.outputs && sp ? sp.outputs.map(o => outputView(o.name, o.type, st.outputs[o.name])) : null] : h("p", { class: "hint" }, "Not in this run."));
      body.append(h("div", { class: "cmp-node" },
        h("header", {}, h("strong", {}, sp ? sp.title : (na || nb).type), h("span", { class: "hint" }, id), h("span", { class: "grow" }), h("span", { class: "hint" }, same ? "same result" : "different result")),
        keys.length ? h("div", { class: "diff" }, keys.map(k => h("div", {}, `${k}: ${fmtVal(na?.params?.[k])} → ${fmtVal(nb?.params?.[k])}`))) : (same ? null : h("div", { class: "diff" }, "Same parameters: the difference is upstream, or a new take.")),
        h("div", { class: "cmp-cols" }, col(sa), col(sb))));
    }
    if (!body.children.length) body.append(h("p", {}, "The 2 runs have the same result for each node."));
  };
  draw();
  openModal(h("div", {},
    h("div", { class: "btn-row", style: "align-items:center" }, h("strong", {}, `Compare: A ${a} · B ${b}`), h("span", { class: "grow" }),
      h("label", { class: "check-row" }, h("input", { type: "checkbox", checked: true, onchange: e => { onlyDiff = e.target.checked; draw(); } }), "Only the nodes with a different result"),
      h("button", { onclick: closeModal }, "Close")),
    body), true);
}

// ------------------------------------------------------------------ graphs: open and save

async function listGraphs(select) {
  const names = await api("/api/graphs"), sel = $("#graph-select"); sel.textContent = "";
  for (const n of names) sel.append(h("option", { value: n, selected: n === select }, n));
  if (!names.includes(select)) sel.append(h("option", { value: select, selected: true }, select + " (not saved)"));
}

async function openGraph(name) {
  S.graph = await api("/api/graphs/" + encodeURIComponent(name)); S.graph.sweep ||= {}; S.graph.links ||= [];
  S.sel = null; S.selLink = null; S.dirty = false; S.run = null; localStorage.setItem("graph", name);
  updateRunStatus(); render(); fitView(); listGraphs(name);
}

async function save(asName) {
  let name = asName || S.graph.name;
  if (!name || name === "untitled") name = await askName("A name for the graph", S.graph.name === "untitled" ? "" : S.graph.name);
  if (!name) return;
  try { await api("/api/graphs/" + encodeURIComponent(name), { method: "PUT", body: { ...S.graph, name } }); S.graph.name = name; S.dirty = false; localStorage.setItem("graph", name); updateTitle(); listGraphs(name); toast("Saved: graphs/" + name + ".json"); }
  catch (e) { toast(e.message); }
}

$("#graph-select").addEventListener("change", async e => {
  if (S.dirty && !await confirmBox("The graph has changes that are not saved. Open a different graph?")) { e.target.value = S.graph.name; return; }
  openGraph(e.target.value);
});
$("#btn-new").addEventListener("click", async () => {
  if (S.dirty && !await confirmBox("The graph has changes that are not saved. Start a new graph?")) return;
  S.graph = emptyGraph(); S.sel = null; S.run = null; S.dirty = false; updateRunStatus(); render(); listGraphs("untitled");
});
$("#btn-save").addEventListener("click", () => save());
$("#btn-saveas").addEventListener("click", async () => { const n = await askName("Save the graph as", S.graph.name + "-copy"); if (n) save(n); });
$("#btn-run").addEventListener("click", () => runGraph());
$("#btn-stop").addEventListener("click", () => S.run && api(`/api/runs/${S.run.id}/stop`, { body: {} }).then(() => toast("Stop sent")));
$("#btn-fit").addEventListener("click", fitView);
$("#btn-models").addEventListener("click", openModels);
$("#btn-runs").addEventListener("click", () => { const r = $("#runs"); r.hidden = !r.hidden; if (!r.hidden) refreshRuns().then(renderRuns); });
$("#btn-runs-close").addEventListener("click", () => $("#runs").hidden = true);
$("#btn-compare").addEventListener("click", compareRuns);
$("#btn-reload").addEventListener("click", async () => { const r = await api("/api/nodes/reload", { body: {} }); await loadSpecs(); render(); toast(`${r.nodes} node types` + (r.errors.length ? `, ${r.errors.length} packs with an error` : "")); });

// ------------------------------------------------------------------ the Models page

const ROLE_TITLE = { writer: "Writers", voice: "Voices", transcriber: "Transcribers", accent: "Accent checks" };

async function openModels() {
  const d = await api("/api/models"), body = h("div");
  const draw = () => {
    body.textContent = "";
    for (const role of Object.keys(d.roles)) {
      const rows = d.models.filter(m => m.role === role);
      body.append(h("h3", { class: "role-h" }, ROLE_TITLE[role] || role, h("span", { class: "hint" }, ` · ${d.roles[role]}`)));
      const tb = h("tbody");
      for (const m of rows) {
        const result = h("td", { class: "test-cell" });
        tb.append(h("tr", { class: m.enabled ? "" : "off" },
          h("td", {}, h("strong", {}, m.label), h("div", { class: "path" }, m.id), m.note ? h("div", { class: "hint" }, m.note) : null),
          h("td", {}, h("div", { class: "path" }, m.model), h("div", { class: "hint" }, m.adapter + (m.academy_engine ? ` · academy engine ${m.academy_engine}` : "")),
            m.features.length ? h("div", { class: "hint" }, "can: " + m.features.join(", ")) : null),
          h("td", {}, h("span", { class: "hint" }, m.source)),
          h("td", {}, h("label", { class: "check-row" }, h("input", { type: "checkbox", checked: m.enabled, onchange: async e => {
            await api(`/api/models/${encodeURIComponent(m.id)}/enabled`, { body: { enabled: e.target.checked } }); await refreshModels(); } }), "on")),
          h("td", {}, h("div", { class: "btn-row" },
            h("button", { disabled: !m.enabled, title: role === "writer" ? "Asks 1 short question: it costs a little money" : "Makes the model do 1 small job", onclick: () => testModel(m, result) }, "Test"),
            h("button", { onclick: () => editModel(d, m) }, "Edit"))),
          result));
      }
      body.append(h("table", { class: "models" }, h("thead", {}, h("tr", {}, ["Model", "Runs as", "From", "", "", "Test result"].map(x => h("th", {}, x)))), tb));
    }
  };
  async function refreshModels() { Object.assign(d, await api("/api/models")); await loadSpecs(); render(); draw(); }
  openModels.refresh = refreshModels;
  draw();
  openModal(h("div", {},
    h("div", { class: "btn-row", style: "align-items:center" }, h("strong", {}, "Models"), h("span", { class: "hint" },
      "The models that the nodes can use. A node lists only the models of its role that are on."), h("span", { class: "grow" }),
      h("button", { class: "primary", onclick: () => editModel(d, null) }, "Add a model"), h("button", { onclick: closeModal }, "Close")),
    h("p", { class: "hint" }, "Team models are in models.json, in Git. Your own models, and a team model that you turn off, are in models.local.json, which Git ignores."),
    body), true);
}

async function testModel(m, cell) {
  cell.textContent = "In the queue…";
  try {
    const r = await api(`/api/models/${encodeURIComponent(m.id)}/test`, { body: {} });
    const id = r.runs[0];
    for (;;) {
      const run = await api("/api/runs/" + id), t = run.nodes.test, sc = run.nodes.score;
      cell.textContent = "";
      if (["queued", "running"].includes(run.status)) {
        cell.append(h("span", { class: "badge running" }, t?.status === "running" ? "running (a first test can download the model)" : run.status));
        await new Promise(r => setTimeout(r, 1000)); continue;
      }
      if (t?.status === "failed" || run.status === "failed") { cell.append(h("pre", { class: "err" }, (t?.error || run.error || "failed").slice(-800))); return; }
      const o = t.outputs || {};
      cell.append(h("div", {}, h("span", { class: "badge ok" }, `ok in ${t.seconds} s`)));
      if (o.audio) cell.append(h("audio", { src: fileUrl(o.audio), controls: true, preload: "metadata" }));
      if (o.text) cell.append(h("div", { class: "hint", style: "margin-top:4px" }, `“${o.text}”`));
      if (o.info) cell.append(h("div", { class: "hint" }, o.info.british !== undefined ? `British: ${o.info.british ? "yes" : "no"} · ` + Object.entries(o.info.scores).sort((a, b) => b[1] - a[1]).slice(0, 3).map(([k, v]) => `${k} ${v}`).join(", ")
        : o.info.cost_usd !== undefined ? `cost $${o.info.cost_usd}` : ""));
      if (sc?.outputs) cell.append(h("div", { class: "hint" }, `word error ${sc.outputs.wer} (${sc.outputs.wer <= 0.06 ? "passes" : "above 0.06"})`));
      return;
    }
  } catch (e) { cell.textContent = e.message; }
}

function editModel(d, m) {
  const isNew = !m, e = m ? JSON.parse(JSON.stringify(m)) : { id: "", role: "voice", adapter: "mlx-audio", model: "", label: "", features: [], settings: {}, note: "" };
  const box = h("form", { class: "model-form" });
  const err = h("p", { class: "err" });
  const draw = () => {
    box.textContent = "";
    const adapters = Object.entries(d.adapters).filter(([, a]) => a.role === e.role);
    if (!adapters.some(([k]) => k === e.adapter)) e.adapter = adapters[0]?.[0];
    const feats = d.adapters[e.adapter]?.features || [];
    const field = (label, inp, doc) => h("div", { class: "param" }, h("label", {}, h("span", {}, label)), inp, doc ? h("div", { class: "pdoc" }, doc) : null);
    const text = (k, ph) => { const i = h("input", { type: "text", value: e[k] || "", placeholder: ph || "", oninput: ev => e[k] = ev.target.value }); return i; };
    [h("h3", {}, isNew ? "Add a model" : `Edit ${m.label}`),
      field("Role", h("select", { onchange: ev => { e.role = ev.target.value; draw(); } }, Object.keys(d.roles).map(r => h("option", { value: r, selected: r === e.role }, `${r}: ${d.roles[r]}`)))),
      field("Runs as (adapter)", h("select", { onchange: ev => { e.adapter = ev.target.value; e.features = []; draw(); } }, adapters.map(([k]) => h("option", { value: k, selected: k === e.adapter }, k))), d.adapters[e.adapter]?.doc),
      field("Model id", text("model", e.adapter === "claude-cli" ? "claude-sonnet-5-5" : "mlx-community/…"), e.adapter === "claude-cli" ? "A Claude model id." : e.adapter === "macos-say" ? "Type say." : "The Hugging Face id. The first test downloads it."),
      field("Name in the lists", text("label", "a short name that says what it is")),
      field("Id", isNew ? text("id", "lower-case, for example my-voice") : h("div", { class: "path" }, e.id), "Graphs and run records name the model by this id."),
      feats.length ? field("What it can do", h("div", {}, feats.map(f => h("label", { class: "check-row" }, h("input", { type: "checkbox", checked: e.features.includes(f),
        onchange: ev => { e.features = ev.target.checked ? [...e.features, f] : e.features.filter(x => x !== f); } }), f))),
        "A node shows a setting only if the model can do it. copies_voice: copies a voice clip. uses_clip_words: also copies the pace of the clip, with its words. named_voices: has fixed voices.") : null,
      field("Settings (JSON)", (() => { const t = h("textarea", { rows: 4, oninput: ev => { try { e.settings = JSON.parse(ev.target.value || "{}"); err.textContent = ""; } catch { err.textContent = "The settings are not valid JSON."; } } }); t.value = JSON.stringify(e.settings || {}, null, 1); return t; })(),
        "The defaults that a node uses when its setting is empty: ref_audio (the clip to copy), voice, lang_code, rate."),
      e.role === "voice" ? field("Academy engine", text("academy_engine", "qwen3, drama3 or breeze"), "Only for a model that the academy voice tool (gen_beats.py) knows. Then the academy Voice node can use it for a whole video.") : null,
      field("Note", text("note", "licence, cost, what it is good for")),
      field("Save in", h("select", { id: "scope" }, h("option", { value: "team", selected: m?.source !== "local" }, "models.json: the team list, in Git"), h("option", { value: "local", selected: m?.source === "local" }, "models.local.json: only on this Mac"))),
      err,
      h("div", { class: "btn-row" }, h("button", { class: "primary", type: "submit" }, "Save"), h("button", { type: "button", onclick: openModels }, "Cancel"),
        !isNew ? h("button", { type: "button", class: "danger", onclick: async () => {
          if (!await confirmBox(`Remove ${m.label} from ${m.source === "local" ? "models.local.json" : "models.json"}? A graph that uses it stops being valid.`)) return openModels();
          await api(`/api/models/${encodeURIComponent(m.id)}?scope=${m.source === "local" ? "local" : "team"}`, { method: "DELETE" }); await loadSpecs(); render(); openModels(); } }, "Remove") : null)].forEach(x => x && box.append(x));
  };
  box.addEventListener("submit", async ev => {
    ev.preventDefault();
    if (!e.academy_engine) delete e.academy_engine;
    try { await api(`/api/models/${encodeURIComponent(e.id)}`, { method: "PUT", body: { entry: e, scope: box.querySelector("#scope").value } }); await loadSpecs(); render(); openModels(); }
    catch (x) { err.textContent = x.message; }
  });
  draw(); openModal(box, false);
}

// ------------------------------------------------------------------ small dialogs (no browser dialogs)

function openModal(content, wide) { const box = $("#modal-box"); box.className = "modal-box" + (wide ? " wide" : ""); box.textContent = ""; box.append(content); $("#modal").hidden = false; }
function closeModal() { $("#modal").hidden = true; }
$("#modal").addEventListener("pointerdown", e => { if (e.target.id === "modal") closeModal(); });
function askName(title, value) {
  return new Promise(res => {
    const inp = h("input", { type: "text", value: value || "", "aria-label": title });
    const done = v => { closeModal(); res(v); };
    openModal(h("form", { onsubmit: e => { e.preventDefault(); done(inp.value.trim().replace(/[^A-Za-z0-9_.-]/g, "-")); } },
      h("p", {}, h("strong", {}, title)), inp, h("p", { class: "hint" }, "Letters, digits, - _ and . only."),
      h("div", { class: "btn-row" }, h("button", { class: "primary", type: "submit" }, "OK"), h("button", { type: "button", onclick: () => done(null) }, "Cancel"))));
    inp.focus(); inp.select();
  });
}
function confirmBox(text) {
  return new Promise(res => {
    const done = v => { closeModal(); res(v); };
    openModal(h("div", {}, h("p", {}, text), h("div", { class: "btn-row" }, h("button", { class: "primary", onclick: () => done(true) }, "Yes"), h("button", { onclick: () => done(false) }, "No"))));
  });
}
let toastEl = null;
function toast(msg, ms = 3500) {
  toastEl?.remove();
  toastEl = h("div", { role: "status", style: "position:fixed;left:50%;transform:translateX(-50%);bottom:18px;background:var(--text);color:var(--bg);padding:8px 14px;border-radius:8px;z-index:20;white-space:pre-wrap;max-width:70vw" }, msg);
  document.body.append(toastEl); const el = toastEl; setTimeout(() => el.remove(), ms);
}

// ------------------------------------------------------------------ build a node with Claude (D8)
// A person says what a node must do; a writer model gives 1 pack file; the person reads it, then keeps it or not.

const IDEAS = [
  "Cut the silence at the start and the end of an audio file, and give the new length.",
  "Make an animated GIF of the first 5 seconds of a video, 480 pixels wide.",
  "Count the words of a text, and give the time to say it at a pace in words per minute that I set.",
  "Put the captions of an SRT file on a video.",
];

async function writers() {
  const r = await api("/api/models");
  return r.models.filter(m => m.role === "writer" && m.adapter === "claude-cli" && m.enabled !== false);
}

function lineDiff(a, b) {   // the lines of b, each marked: same, added; and the removed lines of a (a small LCS)
  const x = a.split("\n"), y = b.split("\n"), n = x.length, m = y.length;
  if (n * m > 4e6) return y.map(l => ["+", l]);
  const L = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = []; let i = 0, j = 0;
  while (i < n && j < m) { if (x[i] === y[j]) { out.push([" ", y[j]]); i++; j++; } else if (L[i + 1][j] >= L[i][j + 1]) out.push(["-", x[i++]]); else out.push(["+", y[j++]]); }
  while (i < n) out.push(["-", x[i++]]); while (j < m) out.push(["+", y[j++]]);
  return out;
}
function diffView(rows) {   // the changed lines with 3 lines around them
  const keep = new Set(); rows.forEach((r, i) => { if (r[0] !== " ") for (let k = i - 3; k <= i + 3; k++) keep.add(k); });
  const out = []; let gap = false;
  rows.forEach((r, i) => { if (keep.has(i)) { out.push(h("div", { class: "dl d" + (r[0] === "+" ? "a" : r[0] === "-" ? "r" : "s") }, r[0] + " " + r[1])); gap = false; } else if (!gap) { out.push(h("div", { class: "dl dg" }, "⋯")); gap = true; } });
  return h("pre", { class: "code diff" }, out.length ? out : "No change.");
}

async function openBuild(opts = {}) {   // opts: {target: "voice.py", nodeTitle} to change a pack; {id} to open a draft
  const ws = await writers();
  if (!ws.length) return toast("No Claude writer is on. Turn one on in Models.");
  const box = h("div", { class: "build" }); openModal(box, true);
  if (opts.id) return showDraft(box, await api("/api/builds/" + opts.id));
  const target = opts.target, base = target ? (await api("/api/packs/" + target.replace(/\.py$/, ""))).code : null;
  const req = h("textarea", { rows: 4, placeholder: target ? `What must change in ${opts.nodeTitle || target}?` : "What must the node do? What does it need (inputs), what does it give (outputs), and which settings?", "aria-label": "The request" });
  const model = h("select", { "aria-label": "The writer model" }, ws.map(m => h("option", { value: m.id, selected: m.id === (localStorage.getItem("buildModel") || "claude-opus-5-5") ? true : null }, m.label || m.id)));
  const recent = h("div", {}); api("/api/builds").then(list => { if (!list.length) return; recent.append(h("h3", {}, "Earlier drafts"), h("ul", { class: "plist" }, list.slice(0, 8).map(d =>
    h("li", {}, h("button", { class: "linkish", onclick: () => openBuild({ id: d.id }) }, d.request.slice(0, 90) + (d.request.length > 90 ? "…" : "")), " ", h("span", { class: "muted" }, `${d.file || ""} · ${d.kept ? "kept" : d.status}${d.cost_usd != null ? ` · US$${d.cost_usd}` : ""}`))))); });
  box.append(
    h("h2", { style: "margin-top:0" }, target ? `Change ${opts.nodeTitle || target} with Claude` : "Build a node with Claude"),
    h("p", { class: "muted" }, target
      ? `Claude gets nodes/${target} and gives the whole file back, changed. You read the changes, then keep them or not. Undo puts the file of before back.`
      : "Say what the node must do. Claude writes 1 file of nodes/ with no tools: it gives only text. You read the code, then keep it or not. Nothing runs before you press Keep."),
    req,
    target ? null : h("div", { class: "ideas" }, h("span", { class: "muted" }, "Ideas: "), IDEAS.map(t => h("button", { class: "chip", onclick: () => { req.value = t; req.focus(); } }, t.split(",")[0]))),
    h("div", { class: "btn-row", style: "align-items:center" },
      h("label", { class: "field-inline" }, "Writer", model),
      h("span", { class: "muted" }, "It costs money for each draft. The cost shows after."),
      h("span", { class: "grow" }),
      h("button", { onclick: closeModal }, "Cancel"),
      h("button", { class: "primary", onclick: async () => {
        if (!req.value.trim()) return req.focus();
        localStorage.setItem("buildModel", model.value);
        try { const d = await api("/api/builds", { body: { request: req.value, model: model.value, target } }); waitDraft(box, d.id, base); }
        catch (e) { toast(e.message); }
      } }, "Write the node"))),
  box.append(recent);
  req.focus();
}

async function waitDraft(box, id, base) {
  box.textContent = "";
  const t0 = Date.now(), line = h("p", {}, "Claude writes the node…");
  box.append(h("h2", { style: "margin-top:0" }, "Claude writes the node"), h("div", { class: "bar indeterminate", style: "display:block;margin:10px 0" }, h("span")), line,
    h("p", { class: "muted" }, "This takes about 1 to 3 minutes. You can close this window: the draft is kept, and Build a node lists it."));
  for (;;) {
    await new Promise(r => setTimeout(r, 1500));
    if (!box.isConnected) return;
    const d = await api("/api/builds/" + id);
    line.textContent = `Claude writes the node… ${Math.round((Date.now() - t0) / 1000)} s`;
    if (d.status !== "running") return showDraft(box, d, base);
  }
}

async function showDraft(box, d, base) {
  box.textContent = "";
  const head = h("h2", { style: "margin-top:0" }, d.target ? `A change to nodes/${d.target}` : `A new node: nodes/${d.file || "?"}`);
  const meta = h("p", { class: "muted" }, `${d.model} · ${d.seconds ?? "…"} s · US$${d.cost_usd ?? "?"} · draft ${d.id}`);
  box.append(head, h("p", {}, h("b", {}, "Request: "), d.request), meta);
  if (d.status === "failed") {
    box.append(h("p", { class: "err" }, "Claude did not give a node:"), h("pre", { class: "err" }, d.error || ""),
      h("div", { class: "btn-row" }, h("button", { class: "primary", onclick: () => openBuild(d.target ? { target: d.target } : {}) }, "Try again"), h("button", { onclick: closeModal }, "Close")));
    return;
  }
  if (d.summary) box.append(h("p", { class: "summary-box" }, d.summary));
  if (d.nodes?.length) box.append(h("ul", { class: "plist" }, d.nodes.map(n => h("li", {}, h("i", { class: "lg-bar", style: `display:inline-block;margin-right:6px;background:${catColor(n.category)}` }),
    h("b", {}, n.title), " ", stageTag(n.stage || "step"), " ", h("span", { class: "muted" }, n.category), n.doc ? h("div", { class: "muted" }, n.doc) : null))));
  const problems = [...(d.checks || []), ...(d.load_errors || [])];
  if (problems.length) box.append(h("p", { class: "err" }, d.load_errors?.length ? "The file did not load, so nodes/ is as it was before:" : "The checks found problems:"),
    h("ul", { class: "err" }, problems.map(p => h("li", {}, p.length > 600 ? p.slice(-600) : p))));
  if (d.target && base == null && !d.kept) { try { base = (await api("/api/packs/" + d.target.replace(/\.py$/, ""))).code; } catch {} }
  const codeView = h("div", {});
  const showCode = mode => { codeView.textContent = ""; codeView.append(mode === "diff" && base != null ? diffView(lineDiff(base, d.code)) : h("pre", { class: "code" }, d.code)); };
  showCode(d.target ? "diff" : "code");
  box.append(h("div", { class: "btn-row" }, h("strong", {}, "The code"), h("span", { class: "grow" }),
    d.target ? [h("button", { onclick: () => showCode("diff") }, "The changes"), h("button", { onclick: () => showCode("code") }, "The whole file")] : null), codeView);

  const more = h("textarea", { rows: 2, placeholder: "What must Claude change in this draft?", "aria-label": "A change to the draft" });
  const redo = async (body) => { try { const n = await api("/api/builds", { body: { model: d.model, target: d.target, parent: d.id, ...body } }); waitDraft(box, n.id, base); } catch (e) { toast(e.message); } };
  const actions = h("div", { class: "btn-row" });
  if (d.kept) {
    actions.append(h("span", { class: "ok-text" }, `Kept in nodes/${d.file}. New in the node list: ${(d.types || []).map(t => S.specs[t]?.title || t).join(", ")}. Not in Git: commit it when you want to keep it.`), h("span", { class: "grow" }),
      ...((d.types || []).length ? [h("button", { class: "primary", onclick: () => { closeModal(); const r = canvas.getBoundingClientRect(); const [x, y] = toWorld(r.left + r.width / 2, r.top + r.height / 3); addNode(d.types[0], x - 90, y); } }, "Put it on the canvas")] : []),
      h("button", { onclick: async () => { try { const u = await api(`/api/builds/${d.id}/undo`, { body: {} }); await loadSpecs(); render(); toast(d.target ? `nodes/${d.file} is as it was before.` : `nodes/${d.file} is removed.`); showDraft(box, u, base); } catch (e) { toast(e.message); } } }, "Undo"),
      h("button", { onclick: closeModal }, "Close"));
  } else {
    actions.append(
      h("button", { class: "primary", disabled: (d.checks || []).length ? true : null, title: "Write the file into nodes/ and load it", onclick: async () => {
        try { const k = await api(`/api/builds/${d.id}/keep`, { body: {} }); await loadSpecs(); render(); if (k.kept) toast(`Kept: nodes/${k.file}`); showDraft(box, k, base); } catch (e) { toast(e.message); } } }, "Keep"),
      ...(problems.length ? [h("button", { onclick: () => redo({ request: d.request, error: problems.join("\n") }) }, "Ask Claude to fix it")] : []),
      h("span", { class: "grow" }), h("button", { onclick: closeModal }, "Discard"));
    box.append(actions, h("div", { class: "btn-row", style: "align-items:flex-start" }, more,
      h("button", { onclick: () => { if (more.value.trim()) redo({ request: d.request + "\n\nChange: " + more.value.trim() }); else more.focus(); } }, "Change it")));
    return;
  }
  box.append(actions);
}
$("#btn-build").addEventListener("click", () => openBuild());

// ------------------------------------------------------------------ the tour: the real parts of the page, 1 at a time

const TOUR = [
  ["#graph-select", "A graph", "This list opens a graph: a set of nodes and links, kept as 1 file in graphs/. Start with hello-voices."],
  ["#legend", "The colours", "The colour of a node is its pack. The colour of a dot is the type of data. The tag says where the node goes: start, step, check or result. Hover a node in the list to see what it needs and what it gives."],
  ["#palette-list", "The nodes", "Each node is 1 step. Click one to add it, or drag it to the canvas. The buttons at the top show only the start, step, check or result nodes."],
  ["#canvas", "The canvas", "Dots on the left of a node are its inputs, dots on the right its outputs. Drag from an output to an input to link them. Click a dot to see the nodes that fit it."],
  ["#inspector", "The inspector", "Click a node: its settings, its inputs and outputs, and its result (audio, video, pictures, the log) show here."],
  ["#btn-run", "Run", "Run runs the graph in the order of the links. A node with the same code, settings and inputs as before does not run again: it comes from the cache (purple)."],
  ["#btn-runs", "Runs", "Each run is kept. Select 2 runs and press Compare to watch or hear the 2 results side by side."],
  ["#btn-build", "Build a node", "Say what a new node must do, and Claude writes it. You read the code, then keep it or not. To change a node, select it and press Change with Claude."],
  ["#btn-models", "Models", "The list of the models that the nodes can use: writers, voices, transcribers, the accent check. Turn them on or off, test them, add one."],
  ["#btn-learn", "Learn", "The animated guide, and this tour, are here."],
];
let tourAt = -1;
function startTour() { closeModal(); closeSuggest(); tourAt = 0; showTour(); }
function endTour() { if (tourAt < 0) return; tourAt = -1; $("#tour")?.remove(); localStorage.setItem("learnSeen", "1"); }
function showTour() {
  $("#tour")?.remove(); const [sel, title, text] = TOUR[tourAt], t = $(sel); if (!t) { tourAt++; return tourAt < TOUR.length ? showTour() : endTour(); }
  const r = t.getBoundingClientRect(), pad = 6;
  const hole = h("div", { class: "tour-hole", style: `left:${r.left - pad}px;top:${r.top - pad}px;width:${r.width + 2 * pad}px;height:${r.height + 2 * pad}px` });
  const bub = h("div", { class: "tour-bubble", role: "dialog", "aria-label": title },
    h("div", { class: "muted" }, `${tourAt + 1} of ${TOUR.length}`), h("h3", {}, title), h("p", {}, text),
    h("div", { class: "btn-row" }, h("button", { onclick: endTour }, "End"), h("span", { class: "grow" }),
      tourAt > 0 ? h("button", { onclick: () => { tourAt--; showTour(); } }, "Back") : null,
      h("button", { class: "primary", onclick: () => { tourAt++; tourAt < TOUR.length ? showTour() : endTour(); } }, tourAt < TOUR.length - 1 ? "Next" : "Done")));
  const wrap = h("div", { id: "tour" }, hole, bub); document.body.append(wrap);
  const bw = bub.offsetWidth, bh = bub.offsetHeight;
  let x = r.right + 14, y = r.top;
  if (x + bw > innerWidth - 8) x = r.left - bw - 14;
  if (x < 8) { x = Math.min(Math.max(8, r.left), innerWidth - bw - 8); y = r.bottom + 14; }
  if (r.height > innerHeight * 0.6) y = r.top + 40;
  bub.style.left = x + "px"; bub.style.top = Math.max(8, Math.min(y, innerHeight - bh - 8)) + "px";
  bub.querySelector(".primary").focus();
}
window.addEventListener("resize", () => { if (tourAt >= 0) showTour(); });

function welcome() {
  if (localStorage.getItem("learnSeen")) return;
  const card = h("div", { class: "welcome", role: "dialog", "aria-label": "New here?" },
    h("h3", {}, "New here?"),
    h("p", {}, "Watch the animated guide (about 6 minutes) to see how a video becomes a pipeline of nodes. Or take a short tour of this page."),
    h("div", { class: "btn-row" },
      h("button", { class: "primary", onclick: () => { card.remove(); localStorage.setItem("learnSeen", "1"); window.open("/ui/learn.html", "_blank"); } }, "Watch the guide"),
      h("button", { onclick: () => { card.remove(); startTour(); } }, "Take the tour"),
      h("button", { onclick: () => { card.remove(); localStorage.setItem("learnSeen", "1"); } }, "Not now")));
  document.body.append(card);
}
$("#btn-learn").addEventListener("click", () => {
  openModal(h("div", {}, h("h3", { style: "margin-top:0" }, "Learn the playground"),
    h("p", {}, "The guide is an animation in 9 short chapters: what a node is, links and types, a run, the cache, the models, compare, the academy pipeline, and your first 10 minutes."),
    h("div", { class: "btn-row" }, h("button", { class: "primary", onclick: () => { closeModal(); window.open("/ui/learn.html", "_blank"); } }, "Watch the guide"),
      h("button", { onclick: startTour }, "Take the tour of this page"), h("button", { onclick: closeModal }, "Close"))));
});

// ------------------------------------------------------------------ start

async function loadSpecs() {
  const r = await api("/api/nodes"); S.specs = Object.fromEntries(r.nodes.map(n => [n.type, n])); S.errors = r.errors; renderPalette();
}

window.addEventListener("beforeunload", e => { if (S.dirty) { e.preventDefault(); e.returnValue = ""; } });

(async () => {
  applyView(); await loadSpecs();
  const qs = new URLSearchParams(location.search), names = await api("/api/graphs"), want = qs.get("graph") || localStorage.getItem("graph");
  if (names.length) await openGraph(names.includes(want) ? want : (names.includes("hello-voices") ? "hello-voices" : names[0]));
  else { S.graph = emptyGraph(); render(); listGraphs("untitled"); }
  refreshRuns(); setInterval(() => { if (!$("#runs").hidden) refreshRuns(); }, 4000);
  if (qs.has("graph") || qs.has("tour")) history.replaceState(null, "", "/");
  if (qs.has("tour")) setTimeout(startTour, 300); else welcome();
})();
