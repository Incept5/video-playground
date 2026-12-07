# Changelog

Newest first. Each entry says what changed, why, and where it is visible. The decisions are in `DECISIONS.md`.

## 2026-12-07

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
