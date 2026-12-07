# Video playground

A place to build a video pipeline as a graph of nodes, run it, and compare the results. The aim is the best
explainer videos for Incept5 Academy: test a different model, a different voice, a different pace or a new step,
and see and hear the result next to the result of before.

The playground does not copy the video kit of the Academy. It runs the kit of
[`Incept5/i5-ai-academy`](https://github.com/Incept5/i5-ai-academy) (`build/series/`, `voice/`) as nodes, in a
copy of that repository, so a test never changes your working copy of the Academy (D3 in `DECISIONS.md`).

```
python3 -m playground serve          # then http://127.0.0.1:8188
```

New here? Open http://127.0.0.1:8188/learn: an animated guide in 9 short chapters (about 6 minutes). It shows what a
node is, links and types, a run, the cache, the models, compare, the academy pipeline, and your first 10 minutes. The
button **Learn** in the playground opens the guide, or a tour of the parts of the page. The slider under the guide
moves to any place in a chapter; the speed is 1×, 1.1×, 1.25× or 1.5×.

The guide is narrated by the voice of the academy pipeline (Qwen3-TTS 1.7B, which copies
`voice/samples/drama3-voice1.wav` of the academy). The playground makes this voice itself, with a graph (D7):

```
python3 -m playground narrate        # about 15 seconds for each new caption; a caption that did not change is cached
```

It writes `graphs/learn-narration.json` (for each caption: Text, Speak, Transcribe, Word error, Accent), runs it, makes
a take again if its word error is above 0.06 or it is not British (up to 3 takes, as the academy does), and writes the
clips to `data/narration/`, with the time of each word (from Whisper). In `ui/learn.js`, a move of the animation
starts on a word: `say("Green is audio, grey is text.", [["green", () => ...], ["grey", () => ...]])`. Run it again
after a change to a caption in `ui/learn.js`. With no clips, the guide shows
the captions with no sound.

It needs Python 3.10 or later and ffmpeg. The playground itself uses only the Python standard library: there is
nothing to install. The academy nodes and the voice nodes use the Python of the Academy kit
(`$ACADEMY_ROOT/.venv-tts/bin/python`, with mlx-audio, mlx-whisper and skia). `ACADEMY_ROOT` is
`~/dev/i5-ai-academy` if you do not set it.

## The words

- **A node** is 1 step: 1 Python class in a file of `nodes/`. It has inputs, outputs and parameters.
- **A link** takes 1 output of a node to 1 input of a different node. Each value has a type (below).
- **A graph** is a set of nodes and links, kept as 1 JSON file in `graphs/`.
- **A run** is 1 execution of a graph. Each run is recorded in `data/runs/<run id>/run.json`: the graph as it
  was, and the status, time, outputs and log of each node.
- **The key** of a node is a hash of its code, its parameters and the keys of the nodes before it. If the key is
  the same as in an earlier run, the node does not run again: its result comes from the cache
  (`data/cache/<key>/`). Change 1 parameter, and only that node and the nodes after it run.
- **A sweep** runs 1 graph once for each value of a parameter, or for each combination of the values of 2 or more.
- **A workspace** is a copy of the Academy repository (its code, not its media or `.git`). Each academy step gets a
  workspace, copies it, and runs its command in the copy. On APFS the copy costs no space until a file changes.

The types: `TEXT`, `NUMBER`, `JSON`, `FILE`, `AUDIO`, `VIDEO`, `IMAGE`, `WORKSPACE` and `ANY`. A file type holds
the absolute path of a file. A media type (`FILE`, `AUDIO`, `VIDEO`, `IMAGE`) can feed any media input.

The colours:

| Colour of | Means | For example |
|---|---|---|
| a dot (a port) | the type of the data | grey text, yellow number, orange JSON, teal file, green audio, red video, pink image, blue workspace |
| the bar of a node | its pack: the colour of the type that the pack uses most | grey core, red media, green voice, blue academy |
| the tag of a node | its stage: where it goes in a pipeline | **start** (gives the first data, needs no input), **step**, **check** (gives a score or a report), **result** (a video or a picture to look at) |
| the dot in the title | its status in the run that is shown | grey not run, blue running, green done, purple from the cache, red failed |

## The UI

| Part | What it does |
|---|---|
| The palette (left) | The node types, by pack. Hover one to see what it needs and what it gives. Click one, or drag it to the canvas. The buttons start, step, check and result show only the nodes of that stage. "What the colours mean" explains each colour |
| The canvas | Drag from an output (right side of a node) to an input (left side). **Click** a dot: a list of the nodes that fit it; click one, and it is added with its link. Drag a link off an input to remove it. Drag the background to move, scroll to zoom, F to fit |
| The inspector (right) | The parameters of the node that is selected, its inputs (what it needs, and where each comes from) and its outputs (what it gives, and where each goes), and its result in the run that is shown: video, audio, pictures, JSON, the log. "Run to here" runs the node and the nodes it needs. "Run again, no cache" gives a new take of a voice |
| Sweep | The button "sweep" beside a parameter. Give the values with commas between them. Run makes 1 run for each value |
| Runs | The list of runs. Click a run to show its status on the canvas. Select 2 and press Compare: for each node with a different result, the 2 sets of parameters and the 2 results side by side, to watch and to listen |

Keys: ⌘S save, ⌘Enter run, ⌘D duplicate (the copy keeps the same inputs: a second branch to compare), Delete
removes the node or the link that is selected.

The runs execute 1 after the other: a voice or a render uses the whole machine.

## The graphs

| Graph | What it shows | Time |
|---|---|---|
| `hello-voices` | 1 line spoken by 2 voices from the list of models: the macOS voice Daniel, and Qwen3-TTS copying the Academy voice. Whisper hears each take back, and Word error compares it with the script | About 10 seconds |
| `academy-pace` | A made video (`pqc-brief`) with new pauses: Timing, the frame check, a preview of 1 scene, then the render | 5 seconds to the preview; about 10 minutes for the full render |
| `academy-voice-ab` | 1 real beat of a topic, voiced 2 ways: the Academy clip as it is, and the clip 1.2 times faster with its words (the method of D103 of the Academy). Whisper and the accent classifier check each take | About 1 minute |
| `academy-topic` | The topic pipeline of the Academy, 1 node for each step: brief, write, check, voice, timing, render, QA | 15 to 70 minutes. Write costs money if the topic has no script yet |

## The models

A node that uses a model shows a list, not a text box. The list has the models of its **role** that are on:

| Role | Its job | Nodes that use it |
|---|---|---|
| writer | Writes the script and the drawing code, or answers a question | academy Write and Revise (Claude models only: they use the tools of `claude -p`), Ask a writer |
| voice | Speaks a text | Speak; academy Voice (only the models with an academy engine: `gen_beats.py` knows only qwen3, drama3 and breeze) |
| transcriber | Writes down the words that it hears | Transcribe |
| accent | Says which accent it hears | Accent |

Press **Models** at the top to see the list, turn a model on or off, **Test** it (it does 1 small job, and you see or
hear the result), change it, or add one. An **adapter** is the code that calls 1 family of models:

| Adapter | Role | Runs |
|---|---|---|
| `claude-cli` | writer | A Claude model, through `claude -p`. It costs money for each run |
| `mlx-audio` | voice | A voice model of mlx-audio on this Mac, in the Python of the Academy kit |
| `macos-say` | voice | A voice of macOS. Free and instant |
| `mlx-whisper` | transcriber | A Whisper model of mlx-whisper on this Mac |
| `hf-audio-classifier` | accent | An audio classifier of Hugging Face transformers on this Mac |

Each model can have **features**. A node shows a setting only if the model that is selected has its feature:
`copies_voice` (copies a voice clip), `uses_clip_words` (also copies the pace of the clip, with its words),
`named_voices`, `lang_code`, `rate`, `extra`. The **settings** of a model are the defaults that a node uses when its
own setting is empty, for example `ref_audio`, the clip that the model copies.

The list is in 2 files (D5). `models.json` is the team list, in Git. `models.local.json` is for 1 person, and Git
ignores it: a model that you add only for yourself, and a team model that you turn off. The whole entry of a model
is part of the key of a node, so a change to the entry runs the node again. To compare 2 models, use **sweep** on
`model` with 2 ids, or **Duplicate** the node and pick a different model in the copy.

To add a family of models that no adapter knows (for example a voice of a web API): add it to `ADAPTERS` in
`playground/models.py`, and add its branch to `nodes/_adapters.py`.

On 7 December 2026 the test of each model passed, except 1: Kokoro needs the Python package `misaki` in the
Academy kit environment, so it is off in the team list.

## The nodes

```
python3 -m playground nodes          # each node type, with its inputs, outputs and parameters
```

| Pack | Nodes |
|---|---|
| `core` | Text, Note, Template, ReadText, Ask a writer, Shell command (any command, for a step that has no node yet) |
| `media` | Load file, Probe, Contact sheet, Frame, Extract audio, Mux, Tempo, Loudness |
| `voice` | Speak, Transcribe, Word error, Accent. Each uses a model from the list of models |
| `academy` | Workspace, Patch (change 1 file of the workspace), Topic brief, Write, Revise, Check, Voice, Timing, Preview, Render, QA, Narration, File of workspace |

`Patch` is for a test that has no parameter: for example `engine_light.PACE` in a `scenes_light.py`, or a rule in
`topics/WRITER.md`. It changes only the copy in the workspace.

## Write a node

### With Claude

Press **Build a node** and say what the node must do: what it needs, what it gives, and which settings. A Claude
writer of the list of models writes 1 file of `nodes/`. Claude gets no tools: it gives only text, and nothing runs.
The page shows a summary, the nodes of the file and the code, then:

- **Keep** writes the file into `nodes/` and loads it. If the file does not load, `nodes/` is put back at once.
- **Undo** removes the file, or puts back the file of before.
- **Change it** sends your words and the draft back to Claude for a new draft.
- **Ask Claude to fix it** sends the problems of the checks back to Claude.

To change a node that exists, select it and press **Change with Claude**. The page shows the changed lines. Each
draft costs money; the page shows its cost and its time. The drafts are in `data/builds/<id>/` (the prompt, the
answer, the code). A kept file is not in Git: read it, then commit it when you want to keep it (D8).

### By hand

1 file in `nodes/` is 1 pack. A text parameter that is a path can have `pick="file"` or `pick="folder"`: the inspector then
shows a **Choose…** button that opens the Finder dialog of macOS. A class that extends `Node` is 1 node type. Press "Reload nodes" in the UI after a
change: there is no need to stop the server.

```python
from playground.node import Input, Node, Param

class Louder(Node):
    category = "media"
    doc = "An audio file made louder by a number of decibels."
    inputs = {"audio": Input("AUDIO")}
    outputs = {"audio": "AUDIO"}
    params = {"db": Param("number", 3.0, step=0.5)}

    def run(self, ctx, audio, db):
        out = ctx.path("louder.wav")                      # each file goes in the folder of the node
        ctx.sh(["ffmpeg", "-y", "-i", audio, "-af", f"volume={db}dB", out])   # the output goes to the log
        return {"audio": out}
```

- `ctx.path(name)`: a path in the folder of the node. A node writes only there.
- `ctx.sh(cmd, cwd=, env=)`: runs a command, sends its output to the log, and stops it if the run stops. It raises
  an error if the command fails.
- `ctx.log(text)` and `ctx.progress(fraction, note)`: shown in the inspector.
- A change to the code of the class gives the node a new key, so it runs again. A change to a helper outside the
  class does not: add 1 to `version` in the class.
- A node that reads a thing outside the graph (a file on disk) gives a `fingerprint()` that changes with it.
  `LoadFile` and `academy.Workspace` do this.
- `cacheable = False`: the node runs each time.
- `stage = "check"` (or `start`, `step`, `result`): the tag in the UI. Without it, a node with no input is a start and
  the others are steps. `output_docs = {"wer": "the word error rate: 0 is perfect"}`: what each output holds, in a few
  words. The UI shows these texts, and a test fails if an output has none.
- A model parameter: `Param("model", "qwen3-tts-1.7b", role="voice")`. The node gets the whole entry of the model
  (`model["model"]`, `model["settings"]`), not only its id. `Param(..., needs="rate")` shows a setting only for a
  model with that feature. Call the model through `nodes/_adapters.py` (`speak`, `transcribe`, `accent`, `ask`).
- `PLAYGROUND_NODES` adds more folders of packs, with `:` between them.

## The command line

```
python3 -m playground run graphs/academy-pace.json --to n4                 # only n4 and the nodes it needs
python3 -m playground run graphs/academy-pace.json --sweep n2.tail=1.2,2.4  # 2 runs
python3 -m playground run graphs/hello-voices.json --set n4.model=qwen3-tts-0.6b --fresh n4
python3 -m playground runs
python3 -m playground compare <run id> <run id>
python3 -m playground narrate                                               # the voice of the animated guide
python3 -m unittest                                                         # the tests of the engine
```

## The map of the repository

```
playground/   the engine (engine.py), the node base class (node.py), the list of models (models.py), the server
              (server.py), the command line
nodes/        the packs of nodes: 1 file is 1 pack. _academy.py and _adapters.py are helpers, not packs
models.json   the team list of models (D5); models.local.json, not in Git, is the list of 1 person
ui/           the page: index.html, app.js, style.css; the animated guide: learn.html, learn.js, learn.css. No build step
graphs/       the graphs, 1 JSON file each
tests/        the tests of the engine
data/         not in Git: cache/ (the results of nodes), runs/ (the records and the logs), narration/ (the voice of
              the guide), builds/ (the drafts of Build a node)
```

## What the playground does not do

- It does not put a result back in the Academy. A result to keep goes back by hand, and the rules of the Academy
  (`CHANGELOG.md`, `DECISIONS.md`) apply to it there.
- It does not delete old results. `data/` grows; delete `data/cache` to start again (the runs then show results
  that are not on disk).
- It does not run a graph with a necessary input that has no link. The input is red, and a bar lists what is missing.
- It does not commit a node that Claude wrote. Keep puts the file in `nodes/`; you read it and commit it.
- It listens on 127.0.0.1 only, and it has no accounts. Do not open its port to a network.
- A node runs its command with your permissions. A graph from a different person can run any command (the node
  Shell command): read a graph before you run it.
