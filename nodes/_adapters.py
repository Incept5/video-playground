"""The adapters: how to call each family of models in the list of models (playground/models.py). Not a pack.

A node calls 1 function for its role, with the entry of the model that the person selected:
  speak(ctx, entry, text, ...)      -> (path of a WAV file, seconds)     role voice
  transcribe(ctx, entry, audio)     -> text                              role transcriber
  accent(ctx, entry, audio)         -> {"scores": {...}, "british": bool} role accent
  ask(ctx, entry, prompt)           -> (text, {"cost_usd", "seconds"})   role writer
To add a family of models: add it to ADAPTERS in playground/models.py, and its branch here.
"""
import json, os, subprocess

import _academy as A


def _last_json(tail):
    return json.loads(tail.strip().splitlines()[-1])


SPEAK_MLX = r'''
import json, sys
import numpy as np, soundfile as sf
from mlx_audio.tts import load
a = json.load(open(sys.argv[1]))
model = load(a["model"])
kw = dict(text=a["text"], **a["kwargs"])
for k in ("ref_audio", "ref_text", "lang_code", "voice"):
    if a.get(k): kw[k] = a[k]
chunks = list(model.generate(**kw))
audio = np.concatenate([np.asarray(c.audio).reshape(-1) for c in chunks]).astype(np.float32)
sf.write(a["out"], audio, chunks[0].sample_rate)
print(json.dumps({"seconds": round(len(audio) / chunks[0].sample_rate, 3)}))
'''


def speak(ctx, entry, text, ref_audio=None, ref_text=None, use_clip_words=False, voice="", lang_code="", rate=0, extra="", out=None):
    """Speak a text with the model. A setting that is empty takes the value in the entry (settings)."""
    st, feats = entry.get("settings", {}), set(entry.get("features", []))
    out = out or ctx.path("voice.wav")
    if entry["adapter"] == "macos-say":
        v, r = voice or st.get("voice", ""), int(rate or st.get("rate") or 175)
        ctx.sh(["say", *(["-v", v] if v else []), "-r", str(r), "-o", out, "--data-format=LEI16@24000", text])
        d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", out], capture_output=True, text=True).stdout
        return out, round(float(d or 0), 3)
    if entry["adapter"] == "mlx-audio":
        args = {"model": entry["model"], "text": text, "out": out, "kwargs": {**st.get("extra", {}), **json.loads(extra or "{}")}}
        if "copies_voice" in feats:
            clip = ref_audio or os.path.expanduser(st.get("ref_audio", ""))
            if not clip or not os.path.exists(clip): raise RuntimeError(f"the model {entry['id']} copies a voice: link a clip, or set settings.ref_audio on the Models page")
            args["ref_audio"] = clip
            if use_clip_words or st.get("always_clip_words"):     # Drama 3 cannot copy a clip without its words
                side = clip + ".txt" if os.path.exists(clip + ".txt") else os.path.expanduser(st.get("ref_text_file", ""))
                words = ref_text or (open(side).read().strip() if side and os.path.exists(side) else "")
                if not words: raise RuntimeError("'use clip words' needs the words of the clip: link a text, or put <clip>.txt beside the clip, or set settings.ref_text_file")
                args["ref_text"] = words
        if "lang_code" in feats: args["lang_code"] = lang_code or st.get("lang_code", "")
        if "named_voices" in feats: args["voice"] = voice or st.get("voice", "")
        path = ctx.path("speak_args.json"); json.dump(args, open(path, "w"))
        _, tail = A.py_script(ctx, SPEAK_MLX, [path], env={"HF_HUB_DISABLE_XET": "1"})
        return out, _last_json(tail)["seconds"]
    raise RuntimeError(f"no adapter {entry['adapter']} for the role voice")


WHISPER = r'''
import json, sys, mlx_whisper
r = mlx_whisper.transcribe(sys.argv[1], path_or_hf_repo=sys.argv[2])
print(json.dumps({"text": r["text"].strip()}))
'''


def transcribe(ctx, entry, audio):
    if entry["adapter"] == "mlx-whisper":
        _, tail = A.py_script(ctx, WHISPER, [audio, entry["model"]], env={"HF_HUB_DISABLE_XET": "1"})
        return _last_json(tail)["text"]
    raise RuntimeError(f"no adapter {entry['adapter']} for the role transcriber")


CLASSIFY = r'''
import json, sys
import numpy as np, librosa
from transformers import pipeline
a, sr = librosa.load(sys.argv[1], sr=16000)
pipe = pipeline("audio-classification", model=sys.argv[2])
print(json.dumps({r["label"]: round(float(r["score"]), 3) for r in pipe({"raw": a, "sampling_rate": 16000}, top_k=10)}))
'''


def accent(ctx, entry, audio):
    if entry["adapter"] == "hf-audio-classifier":
        _, tail = A.py_script(ctx, CLASSIFY, [audio, entry["model"]])
        s = _last_json(tail); st = entry.get("settings", {})
        brit, rivals = st.get("british", "england"), st.get("rivals", ["us", "canada"])
        # the rule of the academy (voice/accent.py, D94): British is the top label, or beats the rivals together
        british = max(s, key=s.get) == brit or s.get(brit, 0) >= sum(s.get(r, 0) for r in rivals)
        return {"scores": s, "british": british}
    raise RuntimeError(f"no adapter {entry['adapter']} for the role accent")


def ask(ctx, entry, prompt):
    if entry["adapter"] == "claude-cli":
        _, tail = ctx.sh(["claude", "-p", prompt, "--model", entry["model"], "--output-format", "json", "--max-turns", "1"])
        j = json.loads(tail[tail.index("{"):])
        return j.get("result", ""), {"cost_usd": round(j.get("total_cost_usd") or 0, 4), "seconds": round((j.get("duration_ms") or 0) / 1000, 1)}
    raise RuntimeError(f"no adapter {entry['adapter']} for the role writer")
