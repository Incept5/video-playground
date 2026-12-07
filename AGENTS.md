# Working in video-playground

This file is the same text as `CLAUDE.md`, for agents other than Claude Code. Change the 2 together. Read it at the start of every session in this repo, with the
other files it names.

## What this is

A node editor and engine to build, run and compare video pipelines for the explainer videos of Incept5 Academy.
`README.md` has the words, the UI, the nodes and how to write a node. `DECISIONS.md` has why it is made this way.

The video kit is in a different repository, `Incept5/i5-ai-academy` (`ACADEMY_ROOT`, default `~/dev/i5-ai-academy`).
The academy nodes run that kit in a copy of it (D3). Do not change the Academy repository from this repository.

## The 2 rules

1. **Every commit that changes files updates `CHANGELOG.md`.** A bullet under today's date (`## YYYY-MM-DD`, newest
   first), starting with the area in bold: **engine**, **ui**, **nodes**, **graphs**, **docs**, **repo**. Say what
   changed, why, and how it was tested.
2. **Every decision goes in `DECISIONS.md`**: number, date, context, decision, consequences, what lost. Never edit a
   past entry; add one that supersedes it.

## Where a file goes

| The file is | It goes in |
|---|---|
| the engine, the server, the command line | `playground/` |
| a node type | `nodes/<pack>.py`; a helper that is not a pack: `nodes/_<name>.py` |
| a model that the team uses | `models.json` (on the Models page, "Save in: models.json"); a model for 1 person: `models.local.json`, not in Git |
| a family of models | `ADAPTERS` in `playground/models.py`, and its branch in `nodes/_adapters.py` |
| the page | `ui/` |
| a graph to keep | `graphs/<name>.json` |
| a test | `tests/` |
| a result, a log, a cache | `data/` (not in Git) |

## Before a commit

- Run `python3 -m unittest`. It also checks that each graph in `graphs/` is valid.
- A change to a node or to the engine: run a graph that uses it, with `python3 -m playground run`.
- A change to the page: open it (`python3 -m playground serve`) and try the change. Look at the light and the dark
  colours.
- A change to the words, the nodes or the UI: change `README.md` in the same commit.
- A change to a caption of the guide (`say("...")` in `ui/learn.js`): run `python3 -m playground narrate`, so that
  the caption has its voice.

## Things you must not do without asking the user

- Run a node that costs money (academy Write, Revise) or that takes more than 5 minutes (academy Voice, a full
  Render).
- Change the Academy repository, or copy a result into it.
- Push to a remote, or make one.
- Add a LICENSE file or any licence text.
