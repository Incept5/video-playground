"""Media nodes, with ffmpeg: load a file, measure it, cut a contact sheet, join a picture and a sound."""
import json, os, shutil, subprocess

from playground.node import Input, Node, Param


def clone(src, dst):
    """A copy that costs no space on APFS (copy on write); a plain copy on a different disk."""
    if subprocess.run(["cp", "-c", src, dst], capture_output=True).returncode: shutil.copy2(src, dst)


def duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


class LoadFile(Node):
    category = "media"
    title = "Load file"
    doc = "A file from disk: a clip of a voice, a video, a picture. The node keeps a copy, so a later change to the file gives a new result."
    outputs = {"file": "FILE"}
    stage = "start"
    output_docs = {"file": "the file, copied into the playground"}
    params = {"path": Param("text", "", pick="file", doc="The absolute path of the file. ~ is your home folder. Choose… opens Finder.")}

    @classmethod
    def fingerprint(cls, params):
        p = os.path.expanduser(params.get("path") or "")
        if not os.path.exists(p): return "missing"
        st = os.stat(p); return f"{st.st_size}:{st.st_mtime_ns}"

    def run(self, ctx, path):
        p = os.path.expanduser(path)
        if not os.path.isfile(p): raise FileNotFoundError(f"no file at {p}")
        dst = ctx.path(os.path.basename(p)); clone(p, dst)
        side = p + ".txt"          # the words of a voice clip, beside it (the rule of voice/gen_beats.py)
        if os.path.exists(side): clone(side, dst + ".txt")
        return {"file": dst}


class Probe(Node):
    category = "media"
    doc = "The length, the size and the streams of a media file, from ffprobe."
    inputs = {"file": Input("FILE")}
    outputs = {"info": "JSON", "seconds": "NUMBER"}
    stage = "check"
    output_docs = {"info": "the size, the streams and the codecs", "seconds": "the length"}

    def run(self, ctx, file):
        r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", file], capture_output=True, text=True, check=True)
        j = json.loads(r.stdout); f = j.get("format", {})
        info = {"seconds": round(float(f.get("duration", 0)), 3), "bytes": int(f.get("size", 0)), "format": f.get("format_name"),
                "streams": [{k: s.get(k) for k in ("codec_type", "codec_name", "width", "height", "r_frame_rate", "sample_rate", "channels") if s.get(k)} for s in j.get("streams", [])]}
        path = ctx.path("info.json"); json.dump(info, open(path, "w"), indent=1)
        return {"info": info, "seconds": info["seconds"]}


class ContactSheet(Node):
    category = "media"
    title = "Contact sheet"
    doc = "Frames from a video at equal steps, in 1 picture, to see a whole video at a glance."
    inputs = {"video": Input("VIDEO")}
    outputs = {"image": "IMAGE"}
    stage = "result"
    output_docs = {"image": "1 picture with frames from the whole video, to look at"}
    params = {"columns": Param("int", 4, min=1, max=10), "rows": Param("int", 3, min=1, max=10), "width": Param("int", 480, doc="The width of 1 frame, in pixels.")}

    def run(self, ctx, video, columns, rows, width):
        n, d = columns * rows, duration(video); out = ctx.path("sheet.jpg")
        ctx.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf", f"fps={n}/{max(d, 0.1):.3f},scale={width}:-1,tile={columns}x{rows}:padding=4:margin=4",
                "-frames:v", "1", "-q:v", "3", out])
        return {"image": out}


class Frame(Node):
    category = "media"
    doc = "1 frame of a video, at a time in seconds."
    inputs = {"video": Input("VIDEO")}
    outputs = {"image": "IMAGE"}
    stage = "result"
    output_docs = {"image": "1 frame of the video, to look at"}
    params = {"seconds": Param("number", 5.0, step=0.1)}

    def run(self, ctx, video, seconds):
        out = ctx.path(f"frame_{seconds:.2f}.png")
        ctx.sh(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(seconds), "-i", video, "-frames:v", "1", out])
        return {"image": out}


class ExtractAudio(Node):
    category = "media"
    title = "Extract audio"
    doc = "The sound of a video, as a WAV file at 24 kHz, mono."
    inputs = {"video": Input("VIDEO")}
    outputs = {"audio": "AUDIO"}
    output_docs = {"audio": "the sound of the video"}

    def run(self, ctx, video):
        out = ctx.path("audio.wav")
        ctx.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vn", "-ac", "1", "-ar", "24000", out])
        return {"audio": out}


class Mux(Node):
    category = "media"
    doc = "A video with a different sound: the picture of the video and the audio file."
    inputs = {"video": Input("VIDEO"), "audio": Input("AUDIO")}
    outputs = {"video": "VIDEO"}
    stage = "result"
    output_docs = {"video": "the video with the new sound, to watch"}

    def run(self, ctx, video, audio):
        out = ctx.path("muxed.mp4")
        ctx.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-i", audio, "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", out])
        return {"video": out}


class Tempo(Node):
    category = "media"
    doc = "An audio file made faster or slower with no change of pitch (ffmpeg atempo). To compare with a new voice at a faster pace."
    inputs = {"audio": Input("AUDIO")}
    outputs = {"audio": "AUDIO"}
    output_docs = {"audio": "the audio, faster or slower, at the same pitch"}
    params = {"factor": Param("number", 1.1, min=0.5, max=2.0, step=0.05)}

    def run(self, ctx, audio, factor):
        out = ctx.path(f"tempo_{factor}.wav")
        ctx.sh(["ffmpeg", "-y", "-loglevel", "error", "-i", audio, "-af", f"atempo={factor}", out])
        return {"audio": out}


class Loudness(Node):
    category = "media"
    doc = "The loudness of an audio file (EBU R128): integrated loudness in LUFS, the true peak, the range."
    inputs = {"audio": Input("FILE")}
    outputs = {"info": "JSON"}
    stage = "check"
    output_docs = {"info": "the loudness in LUFS, the true peak and the range"}

    def run(self, ctx, audio):
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", audio, "-af", "loudnorm=print_format=json", "-f", "null", "-"], capture_output=True, text=True)
        j = json.loads(r.stderr[r.stderr.rindex("{"):r.stderr.rindex("}") + 1])
        info = {"lufs": float(j["input_i"]), "true_peak": float(j["input_tp"]), "range": float(j["input_lra"])}
        return {"info": info}
