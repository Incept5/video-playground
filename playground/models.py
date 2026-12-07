"""The list of models: which models a node can use, for each role. The person sets it up, on the Models page.

The words:
  role      the job of a model: writer, voice, transcriber, accent.
  adapter   the code that knows how to call 1 family of models (nodes/_adapters.py). The adapter decides the role,
            and the features that a model of that family can have.
  feature   1 thing that a model can do, and that a node shows a setting for only if the model can do it:
            copies_voice (copies a voice clip), uses_clip_words (copies the pace of the clip with its words),
            named_voices, lang_code, rate, extra.
  entry     1 model in the list: {id, role, adapter, model, label, features, settings, note, enabled}.

The list is in 2 files (D5): models.json, in Git, for the team; and models.local.json, not in Git, for 1 person.
An entry in the local file with the id of a team entry changes only the fields that it gives (for example
{"id": "kokoro-82m", "enabled": false}).
"""
import json, os, re, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEAM = os.environ.get("PLAYGROUND_MODELS", os.path.join(ROOT, "models.json"))
LOCAL = os.environ.get("PLAYGROUND_MODELS_LOCAL", os.path.join(ROOT, "models.local.json"))
ROLES = {
    "writer": "Writes the script and the drawing code of a video, or answers a question",
    "voice": "Speaks a text",
    "transcriber": "Writes down the words that it hears in an audio file",
    "accent": "Says which accent it hears in an audio file",
}
ADAPTERS = {
    "claude-cli": {"role": "writer", "doc": "A Claude model, through the command claude -p. It costs money for each run.",
                   "features": []},
    "mlx-audio": {"role": "voice", "doc": "A voice model of mlx-audio, on this Mac, in the Python of the academy kit.",
                  "features": ["copies_voice", "uses_clip_words", "named_voices", "lang_code", "extra"]},
    "macos-say": {"role": "voice", "doc": "A voice of macOS (the command say). No model to download.",
                  "features": ["named_voices", "rate"]},
    "mlx-whisper": {"role": "transcriber", "doc": "A Whisper model of mlx-whisper, on this Mac.", "features": []},
    "hf-audio-classifier": {"role": "accent", "doc": "An audio classifier of Hugging Face transformers, on this Mac. "
                            "settings.british: the label of British English; settings.rivals: the labels that it must beat together.",
                            "features": []},
}
FIELDS = ("id", "role", "adapter", "model", "label", "features", "settings", "note", "enabled", "academy_engine")
ID = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_lock = threading.Lock()


def _read(path):
    if not os.path.exists(path): return []
    with open(path) as f: return json.load(f).get("models", [])


def _write(path, entries):
    tmp = path + ".tmp"
    with open(tmp, "w") as f: json.dump({"models": entries}, f, indent=1); f.write("\n")
    os.replace(tmp, path)


def all_entries():
    """The merged list: the team entries, changed or added to by the local entries. Each has 'source'."""
    out = {}
    for e in _read(TEAM): out[e["id"]] = {**e, "source": "team"}
    for e in _read(LOCAL):
        if e["id"] in out: out[e["id"]] = {**out[e["id"]], **e, "source": "team, changed here"}
        else: out[e["id"]] = {**e, "source": "local"}
    for e in out.values():
        e.setdefault("features", []); e.setdefault("settings", {}); e.setdefault("enabled", True)
        e.setdefault("label", e["id"]); e.setdefault("note", "")
    return list(out.values())


def get(model_id):
    return next((e for e in all_entries() if e["id"] == model_id), None)


def of_role(role, where=None, adapters=None, enabled=True):
    return [e for e in all_entries() if e.get("role") == role and (not enabled or e["enabled"])
            and (not where or e.get(where)) and (not adapters or e.get("adapter") in adapters)]


def check(entry):
    """The errors of 1 entry, as a list of texts."""
    errs = []
    if not ID.match(str(entry.get("id", ""))): errs.append("the id has lower-case letters, digits, . _ and - only")
    a = ADAPTERS.get(entry.get("adapter"))
    if not a: errs.append(f"no adapter {entry.get('adapter')!r}; the adapters: {', '.join(ADAPTERS)}")
    elif entry.get("role") != a["role"]: errs.append(f"the adapter {entry['adapter']} is for the role {a['role']}, not {entry.get('role')}")
    if entry.get("role") not in ROLES: errs.append(f"no role {entry.get('role')!r}")
    if not str(entry.get("model", "")).strip(): errs.append("give the model id (for example a Hugging Face id, or a Claude model id)")
    if a:
        bad = [f for f in entry.get("features", []) if f not in a["features"]]
        if bad: errs.append(f"the adapter {entry['adapter']} has no feature {', '.join(bad)}")
    if not isinstance(entry.get("settings", {}), dict): errs.append("settings must be a JSON object")
    return errs


def save(entry, scope="team"):
    """Add or change 1 entry, in models.json (scope team) or models.local.json (scope local)."""
    entry = {k: entry[k] for k in FIELDS if k in entry}
    errs = check(entry)
    if errs: raise ValueError("; ".join(errs))
    path = TEAM if scope == "team" else LOCAL
    with _lock:
        entries = [e for e in _read(path) if e["id"] != entry["id"]]
        old = next((e for e in _read(path) if e["id"] == entry["id"]), None)
        entries.insert(_read(path).index(old) if old else len(entries), entry)
        _write(path, entries)


def set_enabled(model_id, enabled):
    """Turn a model on or off. A team model is turned off only for this person: in the local file."""
    e = get(model_id)
    if not e: raise KeyError(model_id)
    with _lock:
        if e["source"] == "local":
            _write(LOCAL, [{**x, "enabled": enabled} if x["id"] == model_id else x for x in _read(LOCAL)])
        else:
            local = [x for x in _read(LOCAL) if x["id"] != model_id]
            over = next((x for x in _read(LOCAL) if x["id"] == model_id), {"id": model_id})
            over = {**over, "enabled": enabled}
            if list(over) == ["id", "enabled"] and enabled: _write(LOCAL, local)   # nothing left to change
            else: _write(LOCAL, local + [over])


def remove(model_id, scope):
    path = TEAM if scope == "team" else LOCAL
    with _lock: _write(path, [e for e in _read(path) if e["id"] != model_id])
