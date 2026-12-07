"""Where the Incept5 Academy repository is, and how a node runs its Python. Not a pack: the name starts with _.

ACADEMY_ROOT is the clone of Incept5/i5-ai-academy (default ~/dev/i5-ai-academy). Its Python is
.venv-tts/bin/python, with mlx-audio, mlx-whisper and skia (docs/how-to/video-pipeline.md of that repository).
"""
import os, sys

ACADEMY = os.path.abspath(os.path.expanduser(os.environ.get("ACADEMY_ROOT", "~/dev/i5-ai-academy")))
PY = os.path.join(ACADEMY, ".venv-tts", "bin", "python")


def need():
    if not os.path.exists(PY):
        raise RuntimeError(f"no Python of the academy kit at {PY}. Set ACADEMY_ROOT to the clone of i5-ai-academy, "
                           "and make .venv-tts there (docs/how-to/video-pipeline.md of that repository).")
    return PY


def py_script(ctx, code, args=(), cwd=None, env=None):
    """Write a short script to the folder of the node and run it with the Python of the kit."""
    path = ctx.path("_step.py")
    with open(path, "w") as f: f.write(code)
    return ctx.sh([need(), path, *map(str, args)], cwd=cwd, env=env)
