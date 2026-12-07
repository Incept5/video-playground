"""The Incept5 Academy kit as nodes: each node is 1 step of build/series/ and voice/ of i5-ai-academy.

How a step stays apart from the academy and from the other steps:
  1. The node Workspace copies the academy repository (its code, not its media or .git) into its own folder, and,
     if you ask, the made outputs of 1 video (build/series/out/<video>). On APFS a copy costs no space until a
     file changes (copy on write).
  2. Each step copies the workspace that it gets, and runs its command of the kit in the copy. The input stays as
     it was. So 2 steps can start from 1 workspace (2 voices of 1 script), and a cached step is still true.
  3. The working copy of the academy never changes. A result that you want to keep goes back by hand, and the
     academy rules (CHANGELOG.md, DECISIONS.md) apply to it there.

The commands of the kit, and the environment variables that each node sets, are those of
docs/how-to/video-pipeline.md and skill/topic-video/SKILL.md of the academy.
"""
import glob, hashlib, json, os, shutil, subprocess

from playground.node import Input, Node, Param
import _academy as A

SKIP_NAMES = {".git", "node_modules", "__pycache__", ".DS_Store"}
SKIP_PATHS = {"build/series/out", "build/series/dist", "site/videos", "prototype/ask/media", "prototype/learner/demo"}
META = ".playground.json"


def skip(rel, name):
    return name in SKIP_NAMES or name.startswith(".venv") or rel in SKIP_PATHS or name.endswith((".mp4", ".wav")) and rel.startswith("course/")


def code_files(root=A.ACADEMY, rel=""):
    """The files that Workspace copies: the repository less its media, .git and virtual environments."""
    for name in sorted(os.listdir(os.path.join(root, rel) if rel else root)):
        r = f"{rel}/{name}" if rel else name
        if skip(r, name): continue
        p = os.path.join(root, r)
        if os.path.isdir(p) and not os.path.islink(p): yield from code_files(root, r)
        else: yield r


def clone(src, dst):
    """A copy on write of a file or a folder (APFS); a plain copy if the disk cannot clone."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if subprocess.run(["cp", "-cRP", src, dst], capture_output=True).returncode:
        if os.path.isdir(src): shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)
        else: shutil.copy2(src, dst, follow_symlinks=False)


def clone_workspace(src, dst):
    """A step's own copy of the workspace that it gets. The link to the Python of the kit stays a link."""
    clone(src, dst)
    return dst


def meta(ws): return json.load(open(os.path.join(ws, META)))


def is_topic(video): return video.startswith("topics/")
def topic_id(video): return video.split("/", 1)[1]
def out_dir(ws, video): return os.path.join(ws, "build", "series", "out", video)


def videos():
    """The videos of the kit: each folder of build/series/ with a script.py, and each topic of the syllabus."""
    s = os.path.join(A.ACADEMY, "build", "series"); found = []
    for p in sorted(glob.glob(f"{s}/*/script.py")): found.append(os.path.basename(os.path.dirname(p)))
    for p in sorted(glob.glob(f"{s}/topics/*/")):
        n = os.path.basename(p.rstrip("/"))
        if not n.startswith("_"): found.append(f"topics/{n}")
    return found


def newest(pattern):
    files = glob.glob(pattern)
    return max(files, key=os.path.getmtime) if files else None


class Step(Node):
    """The base of a step of the kit: it copies the workspace, then runs a command in the copy."""
    category = "academy"
    abstract = True

    def begin(self, ctx, workspace):
        ws = clone_workspace(workspace, ctx.path("kit")); m = meta(ws)
        return ws, m, m["video"]

    def kit(self, ctx, ws, args, cwd="build/series", env=None, check=True):
        py = os.path.join(ws, ".venv-tts", "bin", "python")
        return ctx.sh([py, *map(str, args)], cwd=os.path.join(ws, cwd), env=env, check=check)


class Workspace(Node):
    category = "academy"
    doc = ("The start of an academy pipeline: a copy of the academy repository, for 1 video. The working copy of the "
           "academy never changes. With 'outputs', the copy also has the made voice and timings of the video, so that a "
           "test of the picture or the pace does not need a new voice.")
    outputs = {"workspace": "WORKSPACE"}
    stage = "start"
    output_docs = {"workspace": "a copy of the academy repository, for 1 video"}
    params = {"video": Param("text", "topics/token", choices=videos, suggest=True,
                             doc="A folder of build/series/ (pqc-brief, ep04), or topics/<id> for 1 topic of the syllabus."),
              "outputs": Param("bool", True, doc="Copy build/series/out/<video> too: the voice takes, timings.json, the video.")}

    @classmethod
    def fingerprint(cls, params):
        """A change to a file of the academy gives a new key, so the next steps run again."""
        h = hashlib.sha256()
        for r in code_files():
            st = os.lstat(os.path.join(A.ACADEMY, r)); h.update(f"{r}:{st.st_size}:{st.st_mtime_ns}\n".encode())
        if params.get("outputs"):
            o = os.path.join(A.ACADEMY, "build", "series", "out", params.get("video") or "")
            for dp, _, fs in os.walk(o):
                for f in fs:
                    st = os.lstat(os.path.join(dp, f)); h.update(f"{dp}/{f}:{st.st_size}:{st.st_mtime_ns}\n".encode())
        return h.hexdigest()[:16]

    def run(self, ctx, video, outputs):
        A.need(); ws = ctx.path("kit"); os.makedirs(ws)
        files = list(code_files())
        for top in sorted({r.split("/")[0] for r in files}):
            # a top folder with no skipped path inside is 1 clone; a folder with one is cloned file by file
            if any(s.startswith(top + "/") or s == top for s in SKIP_PATHS) or top in ("course",):
                for r in (r for r in files if r == top or r.startswith(top + "/")): clone(os.path.join(A.ACADEMY, r), os.path.join(ws, r))
            else:
                clone(os.path.join(A.ACADEMY, top), os.path.join(ws, top))
        os.symlink(os.path.join(A.ACADEMY, ".venv-tts"), os.path.join(ws, ".venv-tts"))
        src_out = os.path.join(A.ACADEMY, "build", "series", "out", video)
        if outputs and os.path.isdir(src_out): clone(src_out, out_dir(ws, video))
        ctx.log(f"copied {len(files)} files of {A.ACADEMY}" + (f", and {src_out}" if outputs and os.path.isdir(src_out) else ""))
        g = subprocess.run(["git", "-C", A.ACADEMY, "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        d = subprocess.run(["git", "-C", A.ACADEMY, "status", "--porcelain"], capture_output=True, text=True).stdout.strip()
        m = {"video": video, "academy": A.ACADEMY, "academy_commit": g, "academy_changed_files": len(d.splitlines()) if d else 0, "outputs_copied": bool(outputs and os.path.isdir(src_out))}
        json.dump(m, open(os.path.join(ws, META), "w"), indent=1)
        ctx.log(json.dumps(m))
        return {"workspace": ws}


class Patch(Step):
    doc = ("Change 1 file of the workspace: replace a text with a different text. For a test that has no parameter, "
           "for example engine_light.PACE in a scenes_light.py, or a rule in topics/WRITER.md.")
    inputs = {"workspace": Input("WORKSPACE"), "text": Input("TEXT", optional=True, doc="If linked, it replaces 'replace'.")}
    outputs = {"workspace": "WORKSPACE"}
    output_docs = {"workspace": "the workspace, with the 1 file changed"}
    params = {"file": Param("text", "build/series/topics/WRITER.md", doc="The path in the repository. {video} is the folder of the video in build/series/."),
              "find": Param("text", "", multiline=True, doc="The text to find. It must be in the file 1 time. Empty: add 'replace' at the end of the file."),
              "replace": Param("text", "", multiline=True)}

    def run(self, ctx, workspace, file, find, replace, text=None):
        ws, m, video = self.begin(ctx, workspace)
        p = os.path.join(ws, file.replace("{video}", f"build/series/{video}"))
        new = text if text is not None else replace
        body = open(p).read() if os.path.exists(p) else ""
        if find:
            n = body.count(find)
            if n != 1: raise RuntimeError(f"the text to find is in {file} {n} times, not 1 time")
            body = body.replace(find, new)
        else:
            body += new
        os.unlink(p) if os.path.exists(p) else None   # a clone shares its blocks: write a new file, not into the shared one
        open(p, "w").write(body)
        ctx.log(f"changed {p}")
        return {"workspace": ws}


class TopicBrief(Step):
    title = "Topic brief"
    doc = "topics.py brief: the brief of 1 topic, from the syllabus (the topic, its type, its 3 questions, the earlier topics)."
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"workspace": "WORKSPACE", "brief": "TEXT"}
    output_docs = {"workspace": "the workspace, with the brief", "brief": "the brief: the topic, its type, its 3 questions"}
    params = {"path_to": Param("text", "llm", doc="TOPIC_PATH: the topic at the end of the learning path.")}

    def run(self, ctx, workspace, path_to):
        ws, m, video = self.begin(ctx, workspace)
        if not is_topic(video): raise RuntimeError(f"{video} is not a topic: a brief is for topics/<id>")
        self.kit(ctx, ws, ["build/series/topics.py", "brief", topic_id(video)], cwd=".", env={"TOPIC_PATH": path_to})
        return {"workspace": ws, "brief": open(os.path.join(ws, "build/series", video, "brief.md")).read()}


class Write(Step):
    doc = ("topics.py write: the writers (claude -p, no person) write script.py and the picture parts, and run the "
           "check until it passes. It costs money and up to 50 minutes. With 'again' off, a topic with a script keeps it.")
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"workspace": "WORKSPACE", "script": "TEXT"}
    output_docs = {"workspace": "the workspace, with the new script and the picture parts", "script": "script.py: the beats and the words of the video"}
    params = {"model": Param("model", "claude-fable-5-2", role="writer", adapters=["claude-cli"], doc="TOPIC_MODEL: the model of the writers. The academy writers use the tools of claude -p, so only Claude models."),
              "again": Param("bool", False, doc="--force: write the topic from nothing."),
              "path_to": Param("text", "llm", doc="TOPIC_PATH.")}

    def run(self, ctx, workspace, model, again, path_to):
        ws, m, video = self.begin(ctx, workspace)
        if not is_topic(video): raise RuntimeError(f"{video} is not a topic. A video of a different type is written in a session (the skill episode-video)")
        self.kit(ctx, ws, ["build/series/topics.py", "write", topic_id(video)] + (["--force"] if again else []), cwd=".",
                 env={"TOPIC_MODEL": model["model"], "TOPIC_PATH": path_to})
        return {"workspace": ws, "script": open(os.path.join(ws, "build/series", video, "script.py")).read()}


class Revise(Step):
    doc = ("topics.py revise: 1 writer changes a made topic for 1 reason, the changed beats get a new voice, and the "
           "video is made again. It costs money.")
    inputs = {"workspace": Input("WORKSPACE"), "reason": Input("TEXT", optional=True)}
    outputs = {"workspace": "WORKSPACE", "video": "VIDEO"}
    stage = "result"
    output_docs = {"workspace": "the workspace, with the changed video", "video": "the new video (mp4), to watch"}
    params = {"reason_text": Param("text", "", multiline=True, doc="What to change, and why. A linked text wins."),
              "model": Param("model", "claude-fable-5-2", role="writer", adapters=["claude-cli"])}

    def run(self, ctx, workspace, reason_text, model, reason=None):
        ws, m, video = self.begin(ctx, workspace)
        why = reason or reason_text
        if not why.strip(): raise RuntimeError("give a reason")
        self.kit(ctx, ws, ["build/series/topics.py", "revise", topic_id(video), why], cwd=".", env={"TOPIC_MODEL": model["model"]})
        return {"workspace": ws, "video": newest(os.path.join(out_dir(ws, video), "*.mp4"))}


class Check(Step):
    doc = ("The checks of the kit: for a topic, topics.py check (11 criteria and 12 frame requirements); for a different "
           "video, check_light.py (12 frame requirements). A failed check does not stop the graph: read 'passed'.")
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"workspace": "WORKSPACE", "report": "JSON", "passed": "TEXT"}
    stage = "check"
    output_docs = {"workspace": "the same workspace", "report": "the result of each check", "passed": "yes or no"}
    params = {"stop_on_fail": Param("bool", False, doc="Stop the graph when a check fails.")}

    def run(self, ctx, workspace, stop_on_fail):
        ws, m, video = self.begin(ctx, workspace)
        if is_topic(video): code, out = self.kit(ctx, ws, ["build/series/topics.py", "check", topic_id(video)], cwd=".", check=False)
        else: code, out = self.kit(ctx, ws, ["check_light.py", video], check=False)
        rep = {}
        for f in ("report.json", "criteria.json"):
            p = os.path.join(out_dir(ws, video), f)
            if os.path.exists(p): rep[f[:-5]] = json.load(open(p))
        passed = "PASS" if code == 0 and "FAIL" not in out.upper().replace("ALL PASS", "") else "FAIL"
        if passed == "FAIL" and stop_on_fail: raise RuntimeError("a check fails:\n" + out[-2000:])
        return {"workspace": ws, "report": rep, "passed": passed + "\n" + "\n".join(out.splitlines()[-20:])}


class Voice(Step):
    doc = ("voice/gen_beats.py: a new take of each beat (or of the beats you name), checked for its words and its accent. "
           "About 13 minutes for a full episode. The timings are not changed: link Timing after it.")
    inputs = {"workspace": Input("WORKSPACE"), "ref_audio": Input("AUDIO", optional=True, doc="REF_AUDIO: a different voice to copy."),
              "ref_text": Input("TEXT", optional=True, doc="The words of the clip; REF_TEMPO needs them.")}
    outputs = {"workspace": "WORKSPACE", "qc": "JSON"}
    output_docs = {"workspace": "the workspace, with the new voice takes", "qc": "the checks of each take: its words and its accent"}
    params = {"model": Param("model", "qwen3-tts-1.7b", role="voice", where="academy_engine",
                             doc="The voice. The academy voice tool knows only the models with an academy engine (qwen3, drama3, breeze). The academy rule (D72): qwen3 for narration."),
              "beats": Param("text", "", doc="Only these beats, for example 'hook_00 how_02'. Empty: each beat."),
              "ref_tempo": Param("number", 0, step=0.05, doc="REF_TEMPO: the clip made this much faster, for a faster pace (D103). 0: off."),
              "faster": Param("number", 0, step=0.025, doc="FASTER: each take this much shorter than the take before (D103). 0: off."),
              "takes": Param("int", 6, doc="TAKES, with FASTER."),
              "temp": Param("number", 1.0, step=0.05, doc="TEMP (drama3 only)."),
              "accent": Param("bool", True, doc="ACCENT: make a take again if it is not British (D94).")}

    def run(self, ctx, workspace, model, beats, ref_tempo, faster, takes, temp, accent, ref_audio=None, ref_text=None):
        ws, m, video = self.begin(ctx, workspace)
        env = {"ENGINE": model["academy_engine"], "TEMP": temp, "ACCENT": "on" if accent else "off", "HF_HUB_DISABLE_XET": "1"}
        clip = os.path.expanduser(model.get("settings", {}).get("ref_audio", ""))
        if not ref_audio and clip and os.path.exists(clip): ref_audio = clip     # the clip of the entry of the model
        if ref_audio:
            clip = ctx.path("ref.wav"); shutil.copy(ref_audio, clip); env["REF_AUDIO"] = clip
            if ref_text: open(clip + ".txt", "w").write(ref_text)
            elif os.path.exists(ref_audio + ".txt"): shutil.copy(ref_audio + ".txt", clip + ".txt")
        if ref_tempo: env["REF_TEMPO"] = ref_tempo
        if faster:
            before = ctx.path("takes_before"); src = os.path.join(out_dir(ws, video), "audio", "beats")
            if not os.path.isdir(src): raise RuntimeError("FASTER needs the takes of before: set 'outputs' on in Workspace")
            clone(src, before); env.update(FASTER=faster, TARGET_FROM=before, TAKES=takes)
        self.kit(ctx, ws, ["voice/gen_beats.py", video, *beats.split()], cwd=".", env=env)
        qc = os.path.join(out_dir(ws, video), "qc.json")
        return {"workspace": ws, "qc": json.load(open(qc)) if os.path.exists(qc) else {}}


class Timing(Step):
    doc = ("pipeline.py tts: the time of each beat from the voice takes, with the pauses that you set. Fast. A beat with no "
           "take gets the placeholder voice (Kokoro), if it is installed.")
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"workspace": "WORKSPACE", "timings": "JSON", "narration": "AUDIO"}
    output_docs = {"workspace": "the workspace, with the new timings", "timings": "the start and the length of each beat", "narration": "the whole narration in 1 audio file, to listen to"}
    params = {"lead": Param("number", 0.45, step=0.05, doc="LEAD: seconds of quiet before the first word of a scene."),
              "gap": Param("number", 0.42, step=0.02, doc="GAP: seconds of quiet between 2 beats."),
              "tail": Param("number", 2.4, step=0.1, doc="TAIL: seconds of quiet after the last word of a scene.")}

    def run(self, ctx, workspace, lead, gap, tail):
        ws, m, video = self.begin(ctx, workspace)
        self.kit(ctx, ws, ["pipeline.py", "tts", video], env={"LEAD": lead, "GAP": gap, "TAIL": tail})
        o = out_dir(ws, video); t = json.load(open(os.path.join(o, "timings.json")))
        summary = {"total_seconds": round(t.get("total", 0), 2), "scenes": [{"id": s["id"], "seconds": round(s["dur"], 2), "beats": len(s["beats"])} for s in t["scenes"]]}
        # the scene files of this timing, joined in order (video/narration.wav is from the last render, not from now)
        lst, nar = ctx.path("scenes.txt"), ctx.path("narration.wav")
        with open(lst, "w") as f:
            for s in t["scenes"]: f.write(f"file '{os.path.join(o, 'audio', 'scenes', s['id'] + '.wav')}'\n")
        ctx.sh(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", nar])
        return {"workspace": ws, "timings": summary, "narration": nar}


class Preview(Step):
    doc = "A sheet of frames of 1 scene with no render: the last frame of each beat. Fast, to see a change to the pictures."
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"workspace": "WORKSPACE", "image": "IMAGE"}
    stage = "result"
    output_docs = {"workspace": "the same workspace", "image": "a sheet with the last frame of each beat of 1 scene, to look at"}
    params = {"scene": Param("text", "hook", doc="The id of the scene in script.py, for example hook, what, how.")}

    def run(self, ctx, workspace, scene):
        ws, m, video = self.begin(ctx, workspace); o = out_dir(ws, video)
        if is_topic(video):
            self.kit(ctx, ws, ["build/series/topics.py", "preview", topic_id(video), scene], cwd=".")
        else:
            t = json.load(open(os.path.join(o, "timings.json"))); sc = next((s for s in t["scenes"] if s["id"] == scene), None)
            if not sc: raise RuntimeError(f"no scene {scene}; the scenes: {[s['id'] for s in t['scenes']]}")
            B = [b["start"] for b in sc["beats"]]
            ends = [B[i + 1] - 1 / 30 for i in range(len(B) - 1)] + [sc["dur"] - 0.35 - 1 / 30]
            self.kit(ctx, ws, ["pipeline.py", "preview", video, scene] + [f"{x:.2f}" for x in ends])
        img = newest(os.path.join(o, "preview", f"{scene}*sheet*.png")) or newest(os.path.join(o, "preview", "*.png"))
        if not img: raise RuntimeError("the kit made no preview picture")
        return {"workspace": ws, "image": img}


class Render(Step):
    doc = ("pipeline.py render, then docs: the video, the captions and the descriptions. About 10 minutes for a full "
           "episode. Name scenes to make only those again.")
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"workspace": "WORKSPACE", "video": "VIDEO"}
    stage = "result"
    output_docs = {"workspace": "the workspace, with the video", "video": "the finished video (mp4), to watch"}
    params = {"scenes": Param("text", "", doc="Only these scenes, for example 'hook how'. Empty: each scene."),
              "docs": Param("bool", True, doc="Write the captions and the descriptions too.")}

    def run(self, ctx, workspace, scenes, docs):
        ws, m, video = self.begin(ctx, workspace)
        self.kit(ctx, ws, ["pipeline.py", "render", video, *scenes.split()])
        if docs: self.kit(ctx, ws, ["pipeline.py", "docs", video])
        mp4 = newest(os.path.join(out_dir(ws, video), "*.mp4"))
        if not mp4: raise RuntimeError("the kit made no mp4")
        return {"workspace": ws, "video": mp4}


class QA(Step):
    title = "QA"
    doc = "qa.py: the lengths of the picture and the sound, the sync at the start of beats, and a sheet of 6 frames."
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"workspace": "WORKSPACE", "report": "TEXT", "image": "IMAGE"}
    stage = "check"
    output_docs = {"workspace": "the same workspace", "report": "the lengths and the sync of the picture and the sound", "image": "a sheet of 6 frames"}

    def run(self, ctx, workspace):
        ws, m, video = self.begin(ctx, workspace)
        _, out = self.kit(ctx, ws, ["qa.py", video])
        o = out_dir(ws, video)
        return {"workspace": ws, "report": out, "image": newest(os.path.join(o, "preview", "final_sheet*")) or newest(os.path.join(o, "*.png"))}


class Narration(Node):
    category = "academy"
    doc = "The words of the narration of the video in the workspace: of 1 beat (for example hook_00), of 1 scene, or of all."
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"text": "TEXT"}
    output_docs = {"text": "the words of the narration"}
    params = {"beat": Param("text", "hook_00", doc="A beat (hook_00), a scene (hook), or empty for the whole narration.")}

    CODE = r'''
import importlib, json, sys
sys.path.insert(0, sys.argv[1]); s = importlib.import_module("script")
want = sys.argv[2]; out = []
for sc in s.SCENES:
    for i, (narr, _cue) in enumerate(sc["beats"]):
        if not want or want == sc["id"] or want == f"{sc['id']}_{i:02d}": out.append(narr)
print(json.dumps(" ".join(out)))
'''

    def run(self, ctx, workspace, beat):
        video = meta(workspace)["video"]
        _, tail = A.py_script(ctx, self.CODE, [os.path.join(workspace, "build", "series", video), beat])
        text = json.loads(tail.strip().splitlines()[-1])
        if not text: raise RuntimeError(f"no beat or scene {beat!r} in the script of {video}")
        return {"text": text}


class TakeFile(Node):
    category = "academy"
    title = "File of workspace"
    doc = "1 file of the workspace as an output, to listen to it, look at it or give it to a media node. {video} is out/<video>."
    inputs = {"workspace": Input("WORKSPACE")}
    outputs = {"file": "FILE"}
    output_docs = {"file": "the file of the workspace"}
    params = {"path": Param("text", "build/series/out/{video}/audio/beats/hook_00.wav", doc="The path in the repository; a * takes the newest match.")}

    def run(self, ctx, workspace, path):
        video = meta(workspace)["video"]
        p = newest(os.path.join(workspace, path.replace("{video}", video)))
        if not p: raise FileNotFoundError(f"no file {path} in the workspace")
        return {"file": p}
