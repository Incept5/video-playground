"""Build a node with Claude (D8): a person describes a node in words, a writer model writes 1 pack file, the person reads
it, then keeps it or not.

  start(request, model, target=None, base=None)   a draft, in a thread: data/builds/<id>/build.json
  keep(id)                                         write the file into nodes/ and import the packs again
  undo(id)                                         remove the file, or put back the file of before

Claude gets no tools (--tools ""): it only gives text. The playground parses the code (ast) and shows it, and runs
it only when the person presses Keep. A change to an existing pack keeps the file of before, for Undo.
"""
import ast, datetime, json, os, random, re, shutil, subprocess, threading, time

from . import engine as E, models as M, node as N

ROOT = E.ROOT
NODES = os.path.join(ROOT, "nodes")
BUILDS = os.path.join(E.DATA, "builds")
NAME = re.compile(r"^[a-z][a-z0-9_]{1,40}\.py$")
STAGES = ("start", "step", "check", "result", "note")


def _read(p):
    return open(p, encoding="utf-8").read()


def _section(text, start, end):
    i = text.find(start); j = text.find(end, i + 1)
    return text[i:j] if i >= 0 else ""


def catalog():
    """1 line for each node type that exists: the new node can use them and must not repeat them."""
    out = []
    for c in sorted(N.REGISTRY.values(), key=lambda c: c.type):
        sp = c.spec()
        ins = ", ".join(f"{i['name']}:{i['type']}" for i in sp["inputs"]); outs = ", ".join(f"{o['name']}:{o['type']}" for o in sp["outputs"])
        out.append(f"- {sp['type']} ({sp['stage']}): {sp['doc'][:140]} | in: {ins or '-'} | out: {outs or '-'}")
    return "\n".join(out)


def prompt(request, target=None, base=None, error=None):
    readme = _read(os.path.join(ROOT, "README.md"))
    models = "\n".join(f"- {e['id']} (role {e['role']}, adapter {e['adapter']}): {e.get('label', '')}" for e in M.all_entries() if e.get("enabled", True))
    parts = [
        "You write 1 node pack for the video playground: a Python file in nodes/. A person asked for this node:",
        f"<request>\n{request}\n</request>",
        "Rules:",
        "- 1 file, Python 3.10+, the standard library only in the file itself. A library that the playground does not have "
        "(numpy, mlx, transformers) runs in the Python of the academy kit: use the helper py_script of nodes/_academy.py, as the packs do.",
        "- Each node is a class that extends playground.node.Node, with category, title, doc, inputs, outputs, params, stage, "
        "output_docs (a short text for EACH output) and run(self, ctx, ...). run gets the inputs and the params as keyword "
        "arguments and returns a dict with 1 value for each output.",
        "- category is the group in the node list, and its colour: core (text, notes, commands), media (files, video, sound with ffmpeg), "
        "voice (speak, hear, check a voice) or academy (the steps of the academy kit). Make a new group only if none of these fits.",
        "- stage is one of start (no inputs), step, check (gives a score or a report), result (a video or a picture to look at).",
        "- Write the files of the node only in its folder: ctx.path(name). Run commands with ctx.sh([...]) so that the output goes to the log.",
        "- A path parameter: Param(\"text\", \"\", pick=\"file\") or pick=\"folder\": the person can then choose it in Finder.",
        "- A model of the list of models: Param(\"model\", \"<id>\", role=\"<role>\"); call it through nodes/_adapters.py (speak, transcribe, accent, ask).",
        "- Do not repeat a node that exists; use the same types. Prefer a few clear params with a doc each.",
        "- Texts (doc, title, docs of params and outputs, comments): Simplified Technical English. Short sentences, active voice, "
        "numerals for numbers, no contractions.",
        "- The file name: lower case, letters, digits and _, ending in .py, not starting with _. Do not use the name of a pack that exists "
        "unless you change that pack.",
        "- The node must work as soon as it is kept, with no setup by the person. Do not ask the person to make a folder, to "
        "fill it with files, or to install a tool. If the node needs content (pictures, GIFs, sounds, data), it gets the content "
        "itself: from an input, or from the internet with urllib (a service that needs no key first; a key only from an "
        "environment variable, as an option, with a clear error that names it), or it makes the content (ffmpeg, Python). "
        "A folder of the person's own files can be 1 more choice, never the only way. Keep the source, the page and the "
        "licence of content from the internet in an output.",
        "- Send to the internet only what the node needs (for example the search words), never a file of the person.",
        "- Each input in inputs must be necessary: an input that the node can work without is Input(..., optional=True), "
        "and run gets None for it. The page marks a necessary input with no link, and does not run the graph.",
        "- Do not delete files outside the folder of the node, and do not change anything outside it.",
        "Answer in exactly this form, and nothing else:",
        "SUMMARY: <2 to 4 short sentences: what the node does, its inputs and outputs, and how to test it>\nFILE: <name>.py\n```python\n<the whole file>\n```",
        "## How to write a node (README.md)\n" + _section(readme, "## Write a node", "## The command line"),
        "## The types\n" + _section(readme, "The types:", "The colours:"),
        "## playground/node.py\n```python\n" + _read(os.path.join(ROOT, "playground", "node.py")) + "\n```",
        "## nodes/_academy.py (a helper)\n```python\n" + _read(os.path.join(NODES, "_academy.py")) + "\n```",
        "## nodes/_adapters.py (the calls of the models)\n```python\n" + _read(os.path.join(NODES, "_adapters.py")) + "\n```",
        "## An example pack: nodes/media.py\n```python\n" + _read(os.path.join(NODES, "media.py")) + "\n```",
        "## An example pack: nodes/voice.py\n```python\n" + _read(os.path.join(NODES, "voice.py")) + "\n```",
        "## The nodes that exist\n" + catalog(),
        "## The models of the list\n" + models,
    ]
    if target:
        parts.insert(2, f"Change the pack {target}. Give the whole new file, with the same file name. Keep its other nodes as they are.\n"
                        f"```python\n{base}\n```")
    elif base:
        parts.insert(2, f"This is your earlier draft. Change it as the request says, and give the whole new file.\n```python\n{base}\n```")
    if error:
        parts.insert(2, f"The draft did not load or did not pass the checks. Correct it:\n<error>\n{error}\n</error>")
    return "\n\n".join(parts)


def parse(text):
    """SUMMARY, FILE and the code block of the answer."""
    summary = re.search(r"SUMMARY:\s*(.+?)(?:\n\s*FILE:|\Z)", text, re.S)
    name = re.search(r"FILE:\s*`?([\w.]+)`?", text)
    code = re.search(r"```python\n(.*?)```", text, re.S)
    if not code: raise ValueError("the answer has no ```python block")
    return (summary.group(1).strip() if summary else ""), (name.group(1).strip() if name else ""), code.group(1)


def static_check(name, code, target=None):
    """Checks with no run of the code: the name, the syntax, the node classes and their stage and output texts."""
    errs, nodes = [], []
    if not NAME.match(name or ""): errs.append(f"the file name {name!r} must be lower case, letters, digits and _, ending in .py")
    elif os.path.exists(os.path.join(NODES, name)) and name != target: errs.append(f"nodes/{name} exists: a new node needs a new file name")
    try: tree = ast.parse(code)
    except SyntaxError as e: return errs + [f"syntax error, line {e.lineno}: {e.msg}"], nodes
    for c in [n for n in tree.body if isinstance(n, ast.ClassDef)]:
        if not any(getattr(b, "id", getattr(b, "attr", "")) in ("Node", "Step") for b in c.bases): continue
        attrs = {}
        for st in c.body:
            if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
                try: attrs[st.targets[0].id] = ast.literal_eval(st.value)
                except ValueError: attrs[st.targets[0].id] = ast.unparse(st.value)
        if attrs.get("abstract") is True: continue
        outs = attrs.get("outputs") if isinstance(attrs.get("outputs"), dict) else {}
        docs = attrs.get("output_docs") if isinstance(attrs.get("output_docs"), dict) else {}
        stage = attrs.get("stage")
        nodes.append({"class": c.name, "title": attrs.get("title") or c.name, "doc": attrs.get("doc") if isinstance(attrs.get("doc"), str) else "",
                      "category": attrs.get("category", "other"), "stage": stage, "outputs": outs})
        if stage is not None and stage not in STAGES: errs.append(f"{c.name}: stage {stage!r} is not one of {', '.join(STAGES)}")
        for o in outs:
            if not docs.get(o): errs.append(f"{c.name}: the output {o!r} has no text in output_docs")
        if not any(isinstance(f, ast.FunctionDef) and f.name == "run" for f in c.body): errs.append(f"{c.name}: no run() method")
    if not nodes: errs.append("the file has no class that extends Node")
    return errs, nodes


def _save(b):
    E.write_json(os.path.join(BUILDS, b["id"], "build.json"), b)


def load(bid):
    if not re.match(r"^[\w-]+$", bid): raise FileNotFoundError(bid)
    return json.load(open(os.path.join(BUILDS, bid, "build.json")))


def list_builds(n=30):
    if not os.path.isdir(BUILDS): return []
    out = []
    for d in sorted(os.listdir(BUILDS), reverse=True)[:n]:
        try: b = load(d); out.append({k: b.get(k) for k in ("id", "status", "request", "file", "kept", "created", "cost_usd")})
        except (OSError, ValueError): pass
    return out


def start(request, model_id, target=None, parent=None, error=None):
    """A draft in a thread. target: the file name of a pack to change. parent: the id of the draft to change."""
    entry = M.get(model_id)
    if not entry or entry.get("role") != "writer" or entry.get("adapter") != "claude-cli": raise ValueError(f"{model_id} is not a Claude writer of the list of models")
    base = None
    if target:
        if not NAME.match(target) or not os.path.exists(os.path.join(NODES, target)): raise ValueError(f"no pack nodes/{target}")
        base = _read(os.path.join(NODES, target))
    if parent:
        p = load(parent); base = p.get("code"); target = target or p.get("target")
    bid = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-") + "%04x" % random.getrandbits(16)
    os.makedirs(os.path.join(BUILDS, bid), exist_ok=True)
    b = {"id": bid, "status": "running", "request": request, "model": model_id, "target": target, "parent": parent,
         "created": E.now(), "seconds": None, "cost_usd": None, "summary": "", "file": "", "code": "", "checks": [], "nodes": [],
         "error": None, "kept": False, "load_errors": []}
    _save(b)
    threading.Thread(target=_write, args=(b, entry, prompt(request, target, base, error)), daemon=True).start()
    return b


def _write(b, entry, text):
    t0 = time.time(); d = os.path.join(BUILDS, b["id"])
    open(os.path.join(d, "prompt.md"), "w").write(text)
    try:
        # no tools, and no settings of a project: Claude only answers with text, in an empty folder
        r = subprocess.run(["claude", "-p", "--model", entry["model"], "--output-format", "json", "--max-turns", "1", "--tools", "",
                            "--setting-sources", "local", "--strict-mcp-config"],
                           input=text, capture_output=True, text=True, cwd=d, timeout=900)
        j = json.loads(r.stdout[r.stdout.index("{"):]) if "{" in r.stdout else {}
        b["cost_usd"] = round(j.get("total_cost_usd") or 0, 4)
        answer = j.get("result") or ""
        open(os.path.join(d, "answer.md"), "w").write(answer or r.stdout + r.stderr)
        if r.returncode or not answer: raise RuntimeError((j.get("result") or r.stderr or r.stdout)[-1500:] or f"claude ended with {r.returncode}")
        b["summary"], name, b["code"] = parse(answer)
        b["file"] = b["target"] or name
        b["checks"], b["nodes"] = static_check(b["file"], b["code"], b["target"])
        open(os.path.join(d, "draft.py"), "w").write(b["code"])
        b["status"] = "ready"
    except Exception as e:
        b["status"], b["error"] = "failed", str(e)[-2000:]
    b["seconds"] = round(time.time() - t0, 1); _save(b)


def keep(bid, packs):
    """Write the draft into nodes/ and import the packs. The person read the code before."""
    b = load(bid)
    if b["status"] != "ready": raise ValueError("this draft is not ready")
    if b["checks"]: raise ValueError("the draft has problems: " + "; ".join(b["checks"]))
    dst = os.path.join(NODES, b["file"]); d = os.path.join(BUILDS, bid)
    if os.path.exists(dst):
        if b["file"] != b.get("target"): raise ValueError(f"nodes/{b['file']} exists")
        shutil.copyfile(dst, os.path.join(d, "before.py"))
    open(dst, "w", encoding="utf-8").write(b["code"])
    N.load_packs(packs)
    pack = b["file"][:-3]
    errs = [e["error"] for e in N.LOAD_ERRORS if e["pack"] == pack]
    types = [t for t, c in N.REGISTRY.items() if t.startswith(pack + ".")]
    for t in types:   # the rules of the test of the packs: the page explains each node with these
        sp = N.REGISTRY[t].spec()
        if sp["stage"] not in STAGES: errs.append(f"{t}: stage {sp['stage']!r}")
        errs += [f"{t}: the output {o['name']!r} has no text in output_docs" for o in sp["outputs"] if not o["doc"]]
    if not types and not errs: errs.append("the file loaded, but it has no node")
    if errs:   # put nodes/ back at once: a file that does not load does not stay
        before = os.path.join(d, "before.py")
        if os.path.exists(before): shutil.copyfile(before, dst)
        else: os.remove(dst)
        N.load_packs(packs)
        b.update(kept=False, types=[], load_errors=errs); _save(b); return b
    b.update(kept=True, kept_at=E.now(), types=types, load_errors=[]); _save(b)
    return b


def undo(bid, packs):
    b = load(bid)
    if not b.get("kept"): raise ValueError("this draft was not kept")
    dst, before = os.path.join(NODES, b["file"]), os.path.join(BUILDS, bid, "before.py")
    if os.path.exists(before): shutil.copyfile(before, dst)
    elif os.path.exists(dst): os.remove(dst)
    N.load_packs(packs)
    b.update(kept=False, undone_at=E.now()); _save(b)
    return b
