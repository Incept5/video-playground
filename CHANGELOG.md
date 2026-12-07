# Changelog

Newest first. Each entry says what changed, why, and where it is visible. The decisions are in `DECISIONS.md`.

## 2026-12-07

- **ui, nodes** A missing link shows, and a node gets its own content (D9). Why: Sasha's graph `Gif-test` stopped
  with "the input text has no link", and the page did not say so; its GIF node needed a folder `~/gifs` that did not
  exist. Now: each necessary input with no link is red on its node, with "needs a link: …"; Run and Run to here do
  not start, and a bar lists the missing links with "Add a node that gives this…"; when a run stops, the bar names
  the node that failed and its error. GIF overlay (`nodes/gif_overlay.py`) searches Giphy (with `GIPHY_API_KEY`) or
  Wikimedia Commons (no key), takes the first animated GIF, and keeps its page, licence and credit; a folder is an
  option. The rules of Build a node now say that a node must work with no setup. Tested: a real run put an animated
  rocket GIF of Wikimedia Commons (CC BY-SA 4.0) on a test video in 6.4 seconds; the page refused a run of
  `Gif-test` and listed its 2 missing links; a run with a wrong path showed "Load file (n3): no file at …"; light
  and dark.
- **ui, engine** Load file has a **Choose…** button beside its path: it opens the Finder dialog of macOS, and the
  path that you choose goes into the field. Why: Sasha asked for a file selection like Finder. How: a text parameter
  can have `pick="file"` or `pick="folder"`; the route `POST /api/pick` runs `osascript` (`choose file` or `choose
  folder`), starting in the folder of the current path. Cancel changes nothing. The path stays a text field, so you
  can still type it. A new node with a path can use `pick` too. Load file gets a new key (D4), so its next run is
  not from the cache. Tested: the AppleScript compiles; the button puts the path in the field, in light and dark.
- **ui, engine** Build a node with Claude (D8). The button **Build a node** asks for what the node must do; a Claude
  writer gives 1 file of `nodes/` as text, with no tools. The page shows the summary, the nodes and the code, with
  Keep, Undo, Change it and Ask Claude to fix it. **Change with Claude** in the inspector changes the file of a node
  and shows the changed lines. New: `playground/builder.py`, the routes `/api/builds` and `/api/packs/<name>`, 4
  tests. Also a fix of the server: a POST body that the server did not read broke the next request on the same
  connection ("Unsupported method ('{}GET')"); the server now reads each body before it answers. Tested: a real
  draft by Claude Haiku 5.5 (15 seconds, US$0.006) gave a node that counts words; it was kept, ran in a graph
  (19 words, 7.6 seconds at 150 words per minute), put on the canvas and undone, in the light and dark colours.
- **ui** The guide has a slider to move in a chapter, the speeds 1×, 1.1×, 1.25× and 1.5×, and a drawn folder icon.
  Why: Sasha asked for a slider and for these speeds, and found the folder icon of chapter 8 wrong (2 boxes with round
  corners, which looked like a blob). How: 1 clock for each chapter; each move waits on it. A jump starts the chapter
  again and runs it with no time, out of view, up to the chosen place; the same run measures the length of the
  chapter. The voice follows the clock. "Voice: off" now only mutes. The speed is kept for the next visit. The labels
  of the costs in chapter 8 no longer cover the copy folders. Tested in headless Chrome: each of the 9 chapters runs
  to its end (13.5 to 73.8 seconds, about 8 minutes in all); a jump to 0:40 of chapter 2 shows the right caption and
  ring, and the voice is 0.04 seconds from the clock; Pause stops the clock and the voice; a jump while paused stays
  paused; no error in the console.
- **ui** The animation of chapter 2 of the guide follows the voice. Why: Sasha found chapter 2 not in sync. 3 causes:
  the rings were measured without the scale of the large node, so they missed the inputs, the outputs and the
  settings; the status dot changed on a timer of 0.9 seconds, not on the words; the lists of types and tags appeared
  before the voice named them. Now `narrate` stores the time of each word of each clip (Whisper), a move starts on its
  word (cues of `say()`), and positions are measured on the screen. The caption of the status names all 5 colours.
  Tested in headless Chrome: each of the 23 moves of chapter 2 starts within 0.04 seconds of its word, and each ring
  is on the part that the voice names.
- **ui**, **engine**, **nodes**, **graphs** The animated guide has a voice: the voice of the academy pipeline (D7). Why:
  Sasha asked for the whole animation to be narrated with the usual voice. New: `python3 -m playground narrate`
  (`playground/narrate.py`) writes and runs `graphs/learn-narration.json` (Text, Speak with Qwen3-TTS 1.7B, Transcribe,
  Word error, Accent for each caption), makes a failed take again up to 3 times, and writes `data/narration/` (not in
  Git); the server gives the clips at `/narration/`; the guide starts with a button (a browser plays sound only after
  a click), plays each clip, waits for its end, and follows Pause, Speed and the chapter; the button "Voice: on" and
  the key V turn it off. Tested: 68 captions, 7.3 minutes of voice; each take has a word error of 0.06 or less
  (64 have 0) and a British accent; 4 needed a second take. In headless Chrome, chapter 3 plays its 11 clips in order
  in 72 seconds, and Pause stops and continues the voice. 20 tests pass.
- **engine** Fix: "Run again, no cache" did not run the nodes after it. The new take had the same key as the old one,
  so Transcribe, Word error and Accent came from the cache and showed the results of the old take. Now each node fed
  by a fresh node runs again too. Found when the retries of the narration gave the same word error each time. Tested:
  a new case in `test_fresh`.
- **nodes** The word check (Word error, version 2) does not count as errors a number in digits or in words ("1",
  "one"), American spelling ("color", "gray"), or a file name said with "dot" ("models dot JSON"). Why: Whisper writes
  these forms, and 3 good takes of the narration failed for them.
- **ui**, **nodes**, **docs** An animated guide and explanations in the page (D6). Why: Sasha did not understand how to
  use the playground, or what the nodes are, and asked for an animated onboarding, colours with their meanings, inputs
  and outputs explained, and suggestions of the next node. New: `/learn` (`ui/learn.html`), an animation in 9 chapters;
  the button Learn, a tour of the parts of the page, and a card "New here?" on the first visit; in the node list, a
  colour bar for each pack, the type dots of the outputs, a stage tag (start, step, check, result), a filter by stage,
  a hover card (what the node needs and gives), and "What the colours mean"; a click on a port lists the nodes that fit
  it, and a click adds the node with its link; the inspector lists the inputs and outputs with their text and links;
  `?graph=<name>` opens a graph. Each node has `stage` and `output_docs`: each node gets a new key, so its next run is
  not from the cache. Tested: 17 tests pass (a new check: each output has a text); each chapter of the guide and the
  page were checked in headless Chrome, in the dark and the light colours, with no error in the console.
- **engine**, **ui**, **nodes**, **graphs** A list of models that the person sets up, and lists in place of text
  boxes (D5). Why: Sasha found the model choices unclear, and asked for models that the person configures and
  selects from a set, for writing and for transcription too. New: `models.json` (13 models: 4 Claude writers, 6
  voices, 2 Whisper transcribers, 1 accent classifier), `playground/models.py`, the adapters in `nodes/_adapters.py`,
  a Models page (add, change, turn off, test) and the server routes `/api/models`. The node Speak takes the place of
  "macOS say" and "MLX voice model"; a node shows a setting only if its model can use it; new node "Ask a writer".
  Tested: 17 tests pass; `hello-voices` runs in full with the word error 0 for the 2 voices; the test of each model
  that is on passed (Qwen3-TTS 1.7B and 0.6B, Drama 3, macOS Daniel: word error 0; Whisper large-v3-turbo 0.018 and
  small 0; the accent check: British; Claude Haiku: 1 answer for US$0.0047). Kokoro failed: it needs the package
  `misaki` in the Academy kit environment, so it is off in `models.json`. Drama 3 failed first, because it needs the
  words of its clip; its entry now gives them (`always_clip_words`, `ref_text_file`). The UI was tested in headless
  Chrome: the lists, the feature rule, the Models page and the form.
- **engine** The server takes requests only from the page of the playground. Why: before this change, a different
  web page open in the same browser could send `POST /api/run` to 127.0.0.1:8188 with a "Shell command" node, and
  so run any command on the machine. The browser stops that page from reading the answer, but not from sending the
  request. Now the Host must be 127.0.0.1 or localhost with the port of the server (against DNS rebinding); a POST
  or a PUT must have the header `X-Playground: 1`, which a page of a different site cannot send without a CORS
  preflight that the server does not answer; and its Origin, if any, must be the server. Tested with curl: a POST
  from a different origin and a request with a different Host get 403; the page gets 200. In
  `playground/server.py` (`trusted`) and `ui/app.js` (`api`).
- **repo** The first version of the playground (D1 to D4). Why: Sasha wants a UI that shows that the explainer
  videos are made by a pipeline, where a step can be added, changed or switched, and where 2 results can be
  compared. The engine runs a graph of nodes with a cache of results and a record of each run; the UI
  (`python3 -m playground serve`, http://127.0.0.1:8188) has a node editor, an inspector with video, audio and
  pictures, sweeps, a list of runs and a compare view. 31 node types in 4 packs: `core`, `media`, `voice` (macOS
  say, any voice model of mlx-audio, Whisper, the word error, the accent) and `academy` (each step of the kit of
  `i5-ai-academy`, in its own copy of that repository). 4 graphs in `graphs/`. Tested: the 12 tests of the engine
  pass; `hello-voices` runs in full; `academy-pace` runs to the preview, a sweep of 2 pauses gives a video 6 seconds
  longer for the longer pause, and a render of 1 scene of `pqc-brief` gives a full mp4 of 4 minutes 15 seconds; the
  working copy of `i5-ai-academy` did not change. The UI was tested in headless Chrome: link, unlink, select, run,
  the runs list, the compare view, the light and the dark colours. Not tested: the nodes Write, Revise and Voice of the academy pack, and the
  graphs `academy-topic` and `academy-voice-ab` (they cost money or 5 to 15 minutes); the page at a width of 320
  pixels.
