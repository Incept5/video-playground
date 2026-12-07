"""Voice nodes: speak 1 text with a model from the list of models, hear it back, and measure it.

Each node has a list of the models of its role (the Models page). The adapters in nodes/_adapters.py call them.
"""
import os, re, subprocess

from playground.node import Input, Node, Param
import _adapters as AD


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def spell(n):
    """A whole number below 100 as words, so that "1" and "one" are the same word for the check. Others stay digits."""
    n = int(n)
    if n < 20: return ONES[n]
    if n < 100: return TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])
    return str(n)


# Whisper writes American spelling; the academy writes British spelling. The same word is not an error.
US_UK = {"color": "colour", "colors": "colours", "colored": "coloured", "gray": "grey", "center": "centre", "centers": "centres",
         "behavior": "behaviour", "favorite": "favourite", "organize": "organise", "recognize": "recognise", "analyze": "analyse",
         "program": "programme", "license": "licence", "catalog": "catalogue", "normalize": "normalise", "optimize": "optimise"}


def words(t):
    t = t.lower().replace("-", " ")
    t = re.sub(r"(?<=[a-z])\.(?=[a-z])", " dot ", t)    # "models.json" as it is said: "models dot json"
    t = re.sub(r"\d+", lambda m: " " + spell(m.group()) + " ", t)
    return [US_UK.get(w, w) for w in re.sub(r"[^a-z' ]", " ", t).split()]


def wer(ref, hyp):
    """The word error rate: the edits (in, out, change) to make the heard words the script words, divided by the script words."""
    r, h = words(ref), words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1])); prev, d[j] = d[j], cur
    return round(d[len(h)] / max(1, len(r)), 4)


def seconds(path):
    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True).stdout
    return float(d.strip() or 0)


class Speak(Node):
    category = "voice"
    doc = ("Speak a text with a voice from the list of models. A model that copies a voice uses the clip that you link, "
           "or the clip of its entry on the Models page. A take differs each time: 'Run again, no cache' gives a new take.")
    inputs = {"text": Input("TEXT"), "ref_audio": Input("AUDIO", optional=True, doc="A clip of a different voice to copy (only for a model that copies a voice)."),
              "ref_text": Input("TEXT", optional=True, doc="The words of the clip (with 'use clip words').")}
    outputs = {"audio": "AUDIO", "seconds": "NUMBER"}
    output_docs = {"audio": "the voice take (WAV), to listen to", "seconds": "the length of the take"}
    params = {"model": Param("model", "qwen3-tts-1.7b", role="voice", doc="The voice. Add a voice on the Models page."),
              "use_clip_words": Param("bool", False, needs="uses_clip_words",
                                      doc="Give the model the words of the clip too. Qwen3-TTS then also copies the pace and the intonation of the clip (D103 of the academy)."),
              "voice": Param("text", "", needs="named_voices", doc="A named voice of the model. Empty: the voice of its entry."),
              "lang_code": Param("text", "", needs="lang_code", doc="The language code. Empty: the code of its entry."),
              "rate": Param("int", 0, needs="rate", doc="Words per minute. 0: the rate of its entry."),
              "extra": Param("text", "", needs="extra", doc="More arguments for the model, as JSON, for example {\"temperature\": 0.7}.")}

    @classmethod
    def fingerprint(cls, params):
        clip = os.path.expanduser((params.get("model") or {}).get("settings", {}).get("ref_audio", ""))
        if not clip or not os.path.exists(clip): return ""
        st = os.stat(clip); return f"{st.st_size}:{st.st_mtime_ns}"

    def run(self, ctx, text, model, use_clip_words, voice, lang_code, rate, extra, ref_audio=None, ref_text=None):
        ctx.log(f"# model {model['id']}: {model['model']} ({model['adapter']})")
        out, secs = AD.speak(ctx, model, text, ref_audio, ref_text, use_clip_words, voice, lang_code, rate, extra)
        return {"audio": out, "seconds": secs}


class Transcribe(Node):
    category = "voice"
    doc = "The words that a transcriber hears in an audio file, and the pace in words per minute."
    inputs = {"audio": Input("FILE")}
    outputs = {"text": "TEXT", "info": "JSON"}
    output_docs = {"text": "the words that the model heard", "info": "the model, the pace in words per minute, the time"}
    params = {"model": Param("model", "whisper-large-v3-turbo", role="transcriber", doc="Add a transcriber on the Models page.")}

    def run(self, ctx, audio, model):
        text = AD.transcribe(ctx, model, audio); secs = seconds(audio)
        return {"text": text, "info": {"model": model["id"], "seconds": round(secs, 2), "words": len(words(text)),
                                       "wpm": round(len(words(text)) / secs * 60, 1) if secs else None}}


class WordError(Node):
    category = "voice"
    title = "Word error"
    doc = "How far the heard words are from the script: the word error rate. 0 is perfect. The academy makes a take again above 0.06."
    inputs = {"script": Input("TEXT"), "heard": Input("TEXT")}
    outputs = {"info": "JSON", "wer": "NUMBER"}
    stage = "check"
    version = 2   # 2: numbers, American spelling and "x.y" file names do not count as errors (words(), outside the class)
    output_docs = {"info": "the words that are different", "wer": "the word error rate: 0 is perfect, 0.1 is 1 word in 10 wrong"}

    def run(self, ctx, script, heard):
        w = wer(script, heard)
        return {"info": {"wer": w, "pass": w <= 0.06, "script_words": len(words(script)), "heard_words": len(words(heard))}, "wer": w}


class Accent(Node):
    category = "voice"
    doc = "The accent that a classifier hears: British or not, with the score of each accent (the check of the academy, D94)."
    inputs = {"audio": Input("FILE")}
    outputs = {"info": "JSON"}
    stage = "check"
    output_docs = {"info": "the score of each accent, and British: yes or no"}
    params = {"model": Param("model", "english-accents", role="accent", doc="Add a classifier on the Models page.")}

    def run(self, ctx, audio, model):
        return {"info": AD.accent(ctx, model, audio)}
