# Decisions

Each choice that a future contributor could question. Newest last. Do not edit a past entry: add one that
supersedes it, and link the 2.

## D1 · 2026-12-07 · A playground of our own, not ComfyUI

**Context.** Sasha wants a UI for the video pipeline of Incept5 Academy: to see that a video is made by a
pipeline, to test different models, to add steps and to change them, and to compare the results. ComfyUI gives a
node editor, a queue, a cache of node results and App Mode. But ComfyUI is made for image and video models in
PyTorch. The Academy pipeline is different: writers (`claude -p`) that run for up to 50 minutes with loops of
check and correct, a voice in MLX with checks of the words and the accent, and pictures drawn by Python code that a
model writes for each video. In ComfyUI each of these steps is a custom node that only starts a command.

**Decision.** A separate repository, `video-playground`, with its own engine, server and node editor. The Academy
kit stays in `i5-ai-academy` and runs as nodes.

**Consequences.** The nodes, the result views (video, audio, contact sheets, JSON reports, logs) and the compare
view are made for explainer videos. We keep the code of the engine and of the editor ourselves.

**What lost.** ComfyUI: its large set of community nodes (image and video models), its App Mode, and a team that
keeps it. A ComfyUI node can still be called from a node here, with its API, if a test needs one. ComfyUI is under
GPL-3.0, and the Academy has no licence stance yet (D13 of the Academy).

## D2 · 2026-12-07 · The Python standard library only, and a page with no build step

**Context.** The playground runs on 1 laptop, next to the Academy kit, which has its own environment
(`.venv-tts`, 1.4 GB).

**Decision.** The engine and the server use only the Python standard library (`http.server`, `threading`,
`subprocess`). The page is plain HTML, CSS and JavaScript, with a node editor of about 600 lines and no library.

**Consequences.** `python3 -m playground serve` works on a new clone with nothing to install. A node that needs a
library runs it in the Python that has it (the academy nodes use `.venv-tts`).

**What lost.** A library for the editor (LiteGraph, the editor of ComfyUI; Rete; React Flow) has more features:
groups, a minimap, undo. A web framework (FastAPI) has validation and live updates. The page polls the server each
second instead.

## D3 · 2026-12-07 · Each academy step works in its own copy of the Academy repository

**Context.** The scripts of the kit write into the repository: `build/series/<video>/` and
`build/series/out/<video>/`. A test must not change the working copy of the Academy, and 2 branches of 1 graph
(2 voices of 1 script) must not write over each other.

**Decision.** The node `academy.Workspace` copies the repository (less `.git`, the virtual environments and the
media) into its folder, with a link to `.venv-tts`. Each step copies the workspace that it gets and runs its
command in the copy. The copy is a clone on APFS (`cp -c`), so it costs no space until a file changes.

**Consequences.** The working copy of the Academy does not change: checked on 7 December 2026 with
`git status --porcelain` before and after a run. A result in the cache stays true, because no later step writes
into it. A result to keep goes back to the Academy by hand.

**What lost.** A copy of the repository takes about 3 seconds for each Workspace node, and about 0.1 seconds for
each step. On a disk that cannot clone, each copy takes space.

## D4 · 2026-12-07 · The key of a node is its code, its parameters and the keys before it

**Context.** A test changes 1 thing. Only the steps after that change must run again: a voice takes about 13
minutes and a render about 10.

**Decision.** The key of a node is a hash of the source of its class, its `version`, its parameters, a
`fingerprint()` of what it reads outside the graph, and the keys of the nodes that feed it. A result is kept in
`data/cache/<key>/`, and `outputs.json` is written last, so a node that failed or stopped is not in the cache.
Each run writes `data/runs/<run id>/run.json` with the graph as it was and the commit of the playground.

**Consequences.** A change to the code of a node makes it run again with no flag. A voice take is different each
time: "Run again, no cache" (`--fresh`) makes a new take. A change to a helper outside the class does not change the
key: add 1 to `version`.

**What lost.** A hash of the content of each output file would see a change that the key does not (a file changed
by hand in the cache). It costs time on a workspace of 100 MB.

## D5 · 2026-12-07 · A list of models that the person sets up, with adapters and features

**Context.** Each node had a text box for its model, with names typed into the code. The academy Voice node could
choose only `qwen3`, `drama3` or `breeze`. Sasha found the choices unclear, and asked for a set of models that the
person configures, and a list to choose from, for the writer models and for the transcription too.

**Decision.** 1 list of models, by role (writer, voice, transcriber, accent). An adapter (`nodes/_adapters.py`) calls
each family of models; the adapter sets the role and the features that a model can have. A node lists only the
models of its role that are on, and shows a setting only if the selected model has its feature. The node gets the
whole entry, so a change to an entry changes the key. The Models page adds, changes, turns off and tests a model;
a test runs a small graph (for a voice: speak 1 line, transcribe it, and give the word error). The list is in
`models.json` (the team, in Git) and `models.local.json` (1 person, not in Git), as Sasha agreed.

**Consequences.** To compare 2 models is to pick 2 items in a list, or to sweep `model`. A graph and a run record
name a model by an id, and the record keeps the whole entry. The academy Voice node can use only the models with an
`academy_engine`, because `gen_beats.py` knows only those: a voice for a whole video from any model needs a new node,
"Voice each beat" (the next step of the plan). The writer of the academy nodes can only be a Claude model.

**What lost.** A free text box accepts any model with no step on the Models page. A model of a new family needs code
in 2 places (`ADAPTERS` and `_adapters.py`).

## D6 · 2026-12-07 · The node explains itself: a stage and a text for each output, in its class

**Context.** Sasha did not understand how to use the playground, or what the nodes are. Sasha asked for an animated
onboarding, colours in the node list with their meaning explained, inputs and outputs explained, a click on an
output that suggests the nodes that take it, and a way to see which nodes give a final result.

**Decision.** Each node class says its `stage` (start, step, check, result) and gives `output_docs`, a short text for
each output. The page uses them in the node list (a tag, the type dots of the outputs, a hover card), in the inspector,
and in the list that opens on a click on a port: the nodes that fit, with the results and the checks first. The
colour of a pack is the colour of the type that it uses most, so 1 set of colours has 1 meaning. An animated guide
(`ui/learn.html`, no library) and a tour of the real page teach the rest. A test makes sure that each output has a text.

**Consequences.** A new node needs 1 or 2 more lines. The explanations stay next to the code that they explain.

**What lost.** The stage and the texts are in the source of the class, so this change gave each node a new key (D4):
the first run after it runs each node again, 1 time. A separate file of texts would not change the keys, but it
would go out of date when a node changes.

## D7 · 2026-12-07 · The guide is narrated by the academy voice, made by a graph of the playground

**Context.** Sasha asked for a voice for the whole animated guide (D6), with the voice that the pipeline usually uses:
Qwen3-TTS 1.7B, which copies `voice/samples/drama3-voice1.wav`, with no words of the clip, checked for its words and its
accent, up to 3 takes (`voice/gen_beats.py` of the academy).

**Decision.** `python3 -m playground narrate` reads the captions of `ui/learn.js`, writes the graph
`graphs/learn-narration.json` (Text, Speak, Transcribe, Word error, Accent for each caption), and runs it with the
engine. A take that fails a check is made again with no cache. The best take of each caption goes to
`data/narration/<key>.m4a`; the key is a hash of the caption, so the page finds the clip of each caption. The guide
plays each clip and waits for its end; with no clip, it waits a time for reading. The word check now treats "1" and
"one" as the same word.

**Consequences.** The voice of the guide is made the same way as the voice of a video, and a test of a different voice
for the guide is 1 setting (`--model`). A caption that did not change keeps its take, from the cache. The clips are
not in Git (as media of the academy, D7 of the academy): a new clone runs `narrate` once, about 17 minutes, or uses
the guide with no sound.

**What lost.** Clips in Git would give the voice to each clone at once, for about 4 MB.

## D8 · 2026-12-07 · Claude writes a node as text; the person keeps it or not

**Context.** Sasha asked to make a new node with Claude. A node is Python that runs with the permissions of the
person. Claude can write the file with its own tools, or give the text of the file only.

**Decision.** The server calls the `claude` command with no tools (`--tools ""`), 1 turn, no settings of a project
and no MCP servers, in an empty folder. The prompt has the README part "Write a node", `playground/node.py`, the
2 helpers, 2 example packs, 1 line for each node that exists, and the list of models. Claude answers with a summary,
a file name and the file. The server checks the file with no run (the syntax, a class that extends Node, a valid
stage, a text for each output, a new file name). Nothing runs before the person presses Keep. Keep writes the file
into `nodes/` and loads the packs; a file that does not load is removed at once. Undo puts `nodes/` back as before.
A change to a pack that exists sends the whole file and shows the changed lines. The drafts stay in `data/builds/`.

**Consequences.** The person reads all the code before it runs. A draft that is wrong costs 1 more draft, not a
broken `nodes/`. A kept file is not committed: the person commits it. The writer is a Claude writer of the list of
models (Opus 5.5 by default; Haiku 5.5 made a correct first test node in 15 seconds for US$0.006).

**What lost.** Claude with tools (Edit, Bash) can run the node, see the error and correct it in 1 session. It is
faster for a hard node, but it runs code before the person reads it, and it can change files outside `nodes/`.
"Ask Claude to fix it" gives the same loop, 1 step at a time, with the person in it.

## D9 · 2026-12-07 · A node gets its own content; a missing link shows before a run

**Context.** Sasha made a GIF overlay node with Build a node (D8). Claude followed the rule "do not use the network",
so the node read GIFs from a folder `~/gifs` that did not exist. The run also stopped with "the input text has no
link", and the page did not show it: the reason was only in the record of the run. Sasha asked that a missing
necessary link shows, and that a node does not need a folder: it must be dynamic, or Claude must add the content.

**Decision.**
- A node must work as soon as it is kept, with no setup. If it needs content, it gets it from an input, from the
  internet (a service with no key first; a key only as an option, from an environment variable), or it makes it. A
  folder of the person's files is an option, never the only way. It sends only what it needs (for example the search
  words), and keeps the source, the page and the licence. The rules of Build a node say this.
- GIF overlay searches Giphy if `GIPHY_API_KEY` is set, else Wikimedia Commons (no key), and takes the first
  animated GIF. The folder is the 3rd source.
- The page marks each necessary input with no link (red), and a run that needs it does not start: a bar lists the
  missing links, with "Add a node that gives this…". When a run stops, the bar says which node failed and why.
- A saved graph can miss a link (a draft); the test of the packs accepts that, and nothing else.

**Consequences.** The search words of a beat go to Giphy or to Wikimedia. A GIF of Wikimedia has a licence such as
CC BY-SA: the result keeps the credit, and a published video must show it. A result is cached by the text and the
settings, so the same text gives the same GIF until "Run again, no cache".

**What lost.** Openverse (many sources, no key) timed out on the first try. Tenor needs a Google key. A GIF made by
ffmpeg from the text needs no network, but it is not a GIF that a person expects.
