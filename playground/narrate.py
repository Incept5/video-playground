"""The voice of the animated guide (ui/learn.js), made by a graph of the playground (D7).

  python3 -m playground narrate [--model qwen3-tts-1.7b] [--tries 3] [--only N: the first N captions, for a test]

1. Read each caption of the guide: the text of each say("...") and the title card of each chapter.
2. Write the graph graphs/learn-narration.json: for each caption, Text -> Speak -> Transcribe -> Word error, and
   Accent. The voice is the voice of the academy pipeline: Qwen3-TTS 1.7B copies voice/samples/drama3-voice1.wav.
3. Run it. A take with a word error above 0.06, or that is not British, is made again ("no cache"), up to --tries
   takes, as voice/gen_beats.py of the academy does. The best take is kept: British first, then the lowest error.
4. Write data/narration/<hash>.m4a (loudness -18 LUFS) and data/narration/index.json. The guide plays them.

A caption that did not change keeps its take: its nodes come from the cache.
"""
import json, os, re, shutil, subprocess, time

from . import engine as E

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEARN = os.path.join(ROOT, "ui", "learn.js")
GRAPH = os.path.join(ROOT, "graphs", "learn-narration.json")
OUT = os.path.join(E.DATA, "narration")
TOL = 0.06

# Words that the voice says better in a different form. The caption on the screen does not change.
SPOKEN = [("Qwen3-TTS", "Qwen 3 TTS"), ("macOS", "Mac OS"), ("hello-voices", "hello voices"), ("models.local.json", "models dot local dot JSON"),
          ("models.json", "models dot JSON"), ("mlx-audio", "MLX audio"), ("claude-cli", "Claude CLI"), ("skia + ffmpeg", "skia and FFmpeg"),
          (" 0.1 ", " zero point one "), ("graphs/", "graphs")]


def key(text):
    """FNV-1a, 32 bits, over the code points of the text. ui/learn.js computes the same key."""
    h = 0x811C9DC5
    for ch in text: h = ((h ^ ord(ch)) * 0x01000193) & 0xFFFFFFFF
    return f"{h:08x}"


def spoken(text):
    for a, b in SPOKEN: text = text.replace(a, b)
    return text


def captions():
    src = open(LEARN, encoding="utf-8").read()
    lines = [json.loads(f'"{m}"') for m in re.findall(r'\bsay\("((?:[^"\\]|\\.)*)"', src)]
    titles = [json.loads(f'"{m}"') for m in re.findall(r'^\s*\{ title: "((?:[^"\\]|\\.)*)"', src, re.M)]
    lines += [f"Chapter {i + 1}. {t}." for i, t in enumerate(titles)]
    seen, out = set(), []
    for t in lines:
        if t not in seen: seen.add(t); out.append(t)
    return out


def build(texts, model):
    g = {"name": "learn-narration", "nodes": [{"id": "note", "type": "core.Note", "pos": [40, -220], "params": {"text":
         "The voice of the animated guide. Made by `python3 -m playground narrate`, which writes this graph from the captions "
         "in ui/learn.js: do not change it by hand. Each row: 1 caption, spoken by the academy voice, then heard back by "
         "Whisper and checked for its words and its accent."}}], "links": [], "sweep": {}}
    for i, t in enumerate(texts):
        k, y = key(t), i * 230
        g["nodes"] += [
            {"id": f"t{k}", "type": "core.Text", "pos": [40, y], "params": {"text": spoken(t)}},
            {"id": f"s{k}", "type": "voice.Speak", "pos": [380, y], "params": {"model": model}},
            {"id": f"r{k}", "type": "voice.Transcribe", "pos": [720, y], "params": {}},
            {"id": f"w{k}", "type": "voice.WordError", "pos": [1060, y], "params": {}},
            {"id": f"a{k}", "type": "voice.Accent", "pos": [1060, y + 110], "params": {}}]
        g["links"] += [{"from": [f"t{k}", "text"], "to": [f"s{k}", "text"]}, {"from": [f"s{k}", "audio"], "to": [f"r{k}", "audio"]},
                       {"from": [f"r{k}", "text"], "to": [f"w{k}", "heard"]}, {"from": [f"t{k}", "text"], "to": [f"w{k}", "script"]},
                       {"from": [f"s{k}", "audio"], "to": [f"a{k}", "audio"]}]
    return g


def take(rec, k):
    n = rec["nodes"]
    s, w, a = n.get(f"s{k}"), n.get(f"w{k}"), n.get(f"a{k}")
    if not (s and w and a) or s["status"] not in ("ok", "cached"): return None
    if not (s.get("outputs") and w.get("outputs") and a.get("outputs")): return None
    # a new take replaces the file in the cache (same key), so keep a copy of each take to choose from
    os.makedirs(os.path.join(OUT, "takes"), exist_ok=True)
    copy = os.path.join(OUT, "takes", f"{k}-{rec['id']}.wav"); shutil.copyfile(s["outputs"]["audio"], copy)
    return {"audio": copy, "seconds": s["outputs"]["seconds"], "wer": w["outputs"]["wer"],
            "british": bool(a["outputs"]["info"].get("british")), "run": rec["id"]}


def better(a, b):
    if b is None: return a
    if a is None: return b
    return a if (a["british"], -a["wer"]) > (b["british"], -b["wer"]) else b


def wait(runs):
    for r in runs:
        while r.rec["status"] in ("queued", "running"): time.sleep(1)
    return runs


def main(model="qwen3-tts-1.7b", tries=3, only=0):
    texts = captions()[:only] if only else captions()
    g = build(texts, model)
    json.dump(g, open(GRAPH, "w"), indent=1)
    errs = E.validate(g)
    if errs: print("\n".join(errs)); return 1
    keys = [key(t) for t in texts]
    print(f"{len(texts)} captions; graph: {os.path.relpath(GRAPH, ROOT)}", flush=True)
    runner = E.Runner()
    best = {}
    todo = keys
    for attempt in range(1, tries + 1):
        targets = [f"{p}{k}" for k in todo for p in "wa"]
        fresh = [f"s{k}" for k in todo] if attempt > 1 else None
        t0 = time.time()
        run, = wait(runner.submit(g, "learn-narration", targets, fresh))
        for k in todo: best[k] = better(take(run.rec, k), best.get(k))
        todo = [k for k in keys if not best.get(k) or best[k]["wer"] > TOL or not best[k]["british"]]
        print(f"try {attempt}: run {run.id} {run.rec['status']} in {time.time() - t0:.0f} s; {len(keys) - len(todo)} of {len(keys)} pass", flush=True)
        if run.rec["status"] not in ("ok",) and run.rec.get("error"): print("  " + run.rec["error"][:500])
        if not todo: break
    os.makedirs(OUT, exist_ok=True)
    index = {}
    for t, k in zip(texts, keys):
        b = best.get(k)
        if not b: print(f"  NO TAKE  {t}"); continue
        f = os.path.join(OUT, f"{k}.m4a")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", b["audio"], "-af", "loudnorm=I=-18:TP=-1.5:LRA=11",
                        "-ar", "24000", "-ac", "1", "-c:a", "aac", "-b:a", "64k", f], check=True)
        index[k] = {"file": f"{k}.m4a", "text": t, "seconds": b["seconds"], "wer": b["wer"], "british": b["british"], "run": b["run"]}
        flag = "" if b["wer"] <= TOL and b["british"] else "   <- kept, but did not pass"
        print(f"  {k}  {b['seconds']:5.1f} s  WER {b['wer']:.3f}  {'British' if b['british'] else 'NOT British'}  {t[:60]}{flag}")
    for f in ([] if only else os.listdir(OUT)):   # the takes of captions that are no longer in the guide
        if f.endswith(".m4a") and f[:-4] not in index: os.remove(os.path.join(OUT, f))
    if not only: shutil.rmtree(os.path.join(OUT, "takes"), ignore_errors=True)
    json.dump({"model": model, "made": time.strftime("%Y-%m-%d %H:%M"), "clips": index}, open(os.path.join(OUT, "index.json"), "w"), indent=1)
    print(f"{len(index)} clips in {os.path.relpath(OUT, ROOT)}; {sum(1 for v in index.values() if v['wer'] <= TOL and v['british'])} pass the checks")
    return 0
