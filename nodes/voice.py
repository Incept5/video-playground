"""Voice nodes: speak 1 text with a model, hear it back, and measure it. To compare voices on the same words.

The models run in the Python of the academy kit (nodes/_academy.py): mlx-audio for the voice, mlx-whisper for the
transcript, and the accent classifier of voice/accent.py of the academy.
"""
import json, os, re, subprocess

from playground.node import Input, Node, Param
import _academy as A

TTS_MODELS = ["mlx-community/Qwen3-TTS-12Hz-1.7B-Base-bf16", "mlx-community/Qwen3-TTS-12Hz-0.6B-Base-bf16",
              "mlx-community/Kokoro-82M-bf16", "mlx-community/fish-audio-drama-3-4bit"]
WHISPER = ["mlx-community/whisper-large-v3-turbo", "mlx-community/whisper-small-mlx"]


def mac_voices():
    out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout
    return [l.split()[0] for l in out.splitlines() if " en_" in l]


def words(t):
    return re.sub(r"[^a-z0-9' ]", " ", t.lower().replace("-", " ")).split()


def wer(ref, hyp):
    """The word error rate: the edits (in, out, change) to make the heard words the script words, divided by the script words."""
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1])); prev, d[j] = d[j], cur
    return round(d[len(h)] / max(1, len(r)), 4)


class MacSay(Node):
    category = "voice"
    title = "macOS say"
    doc = "The voice of macOS. Fast and free, with no model: a baseline to compare a model with, and a test of a graph."
    inputs = {"text": Input("TEXT")}
    outputs = {"audio": "AUDIO"}
    params = {"voice": Param("text", "Daniel", choices=mac_voices, suggest=True), "rate": Param("int", 175, doc="Words per minute.")}

    def run(self, ctx, text, voice, rate):
        out = ctx.path("say.wav")
        ctx.sh(["say", "-v", voice, "-r", str(rate), "-o", out, "--data-format=LEI16@24000", text])
        return {"audio": out}


TTS_CODE = r'''
import json, sys
import numpy as np, soundfile as sf
from mlx_audio.tts import load
a = json.load(open(sys.argv[1]))
model = load(a["model"])
kw = dict(text=a["text"], **a["kwargs"])
if a.get("ref_audio"): kw["ref_audio"] = a["ref_audio"]
if a.get("ref_text"): kw["ref_text"] = a["ref_text"]
if a.get("lang_code"): kw["lang_code"] = a["lang_code"]
if a.get("voice"): kw["voice"] = a["voice"]
chunks = list(model.generate(**kw))
audio = np.concatenate([np.asarray(c.audio).reshape(-1) for c in chunks]).astype(np.float32)
sf.write(a["out"], audio, chunks[0].sample_rate)
print(json.dumps({"seconds": round(len(audio) / chunks[0].sample_rate, 3), "sample_rate": chunks[0].sample_rate}))
'''


class MlxTTS(Node):
    category = "voice"
    title = "MLX voice model"
    doc = ("Speak a text with a voice model of mlx-audio. With a reference clip, a model that copies a voice "
           "(Qwen3-TTS Base) copies it. A take differs each time: run again with no cache for a new take.")
    inputs = {"text": Input("TEXT"), "ref_audio": Input("AUDIO", optional=True, doc="The clip of the voice to copy."),
              "ref_text": Input("TEXT", optional=True, doc="The words of the clip. With them, Qwen3-TTS also copies the pace of the clip (D62, D103 of the academy).")}
    outputs = {"audio": "AUDIO", "seconds": "NUMBER"}
    params = {"model": Param("text", TTS_MODELS[0], choices=TTS_MODELS, suggest=True, doc="Any model id of mlx-audio on Hugging Face."),
              "lang_code": Param("text", "en", doc="Qwen3-TTS: en. Kokoro: a (American) or b (British)."),
              "voice": Param("text", "", doc="A named voice, for a model that has them (Kokoro: bf_emma, bm_george)."),
              "extra": Param("text", "{}", doc="More arguments for generate(), as JSON, for example {\"temperature\": 0.7}.")}

    def run(self, ctx, text, model, lang_code, voice, extra, ref_audio=None, ref_text=None):
        out = ctx.path("voice.wav"); args = ctx.path("args.json")
        json.dump({"model": model, "text": text, "ref_audio": ref_audio, "ref_text": ref_text, "lang_code": lang_code,
                   "voice": voice, "kwargs": json.loads(extra or "{}"), "out": out}, open(args, "w"))
        _, tail = A.py_script(ctx, TTS_CODE, [args], env={"HF_HUB_DISABLE_XET": "1"})
        info = json.loads(tail.strip().splitlines()[-1])
        return {"audio": out, "seconds": info["seconds"]}


WHISPER_CODE = r'''
import json, sys, mlx_whisper
r = mlx_whisper.transcribe(sys.argv[1], path_or_hf_repo=sys.argv[2])
print(json.dumps({"text": r["text"].strip()}))
'''


class Transcribe(Node):
    category = "voice"
    doc = "The words that Whisper hears in an audio file, and the pace in words per minute."
    inputs = {"audio": Input("FILE")}
    outputs = {"text": "TEXT", "info": "JSON"}
    params = {"model": Param("text", WHISPER[0], choices=WHISPER, suggest=True)}

    def run(self, ctx, audio, model):
        _, tail = A.py_script(ctx, WHISPER_CODE, [audio, model])
        text = json.loads(tail.strip().splitlines()[-1])["text"]
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", audio], capture_output=True, text=True)
        secs = float(r.stdout.strip() or 0)
        return {"text": text, "info": {"seconds": round(secs, 2), "words": len(words(text)), "wpm": round(len(words(text)) / secs * 60, 1) if secs else None}}


class WordError(Node):
    category = "voice"
    title = "Word error"
    doc = "How far the heard words are from the script: the word error rate. The academy makes a take again above 0.06."
    inputs = {"script": Input("TEXT"), "heard": Input("TEXT")}
    outputs = {"info": "JSON", "wer": "NUMBER"}

    def run(self, ctx, script, heard):
        w = wer(script, heard)
        return {"info": {"wer": w, "pass": w <= 0.06, "script_words": len(words(script)), "heard_words": len(words(heard))}, "wer": w}


ACCENT_CODE = r'''
import json, sys
sys.path.insert(0, sys.argv[2])
import librosa, accent
a, sr = librosa.load(sys.argv[1], sr=16000)
s = accent.score(a, sr)
print(json.dumps({"scores": s, "british": accent.british(s)}))
'''


class Accent(Node):
    category = "voice"
    doc = "The accent that the classifier of the academy hears (voice/accent.py, D94): British or not, with the score of each accent."
    inputs = {"audio": Input("FILE")}
    outputs = {"info": "JSON"}

    def run(self, ctx, audio):
        _, tail = A.py_script(ctx, ACCENT_CODE, [audio, os.path.join(A.ACADEMY, "voice")])
        return {"info": json.loads(tail.strip().splitlines()[-1])}
