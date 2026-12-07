"""Core nodes: text, a note, a template, and a shell command for any step that has no node yet."""
import json, os

from playground.node import Input, Node, Param


class Text(Node):
    category = "core"
    doc = "A text that you type: a line of narration, a prompt, a reason for a change."
    outputs = {"text": "TEXT"}
    params = {"text": Param("text", "", multiline=True)}

    def run(self, ctx, text):
        return {"text": text}


class Note(Node):
    category = "core"
    doc = "A note on the canvas. It has no inputs and no outputs, and it does nothing."
    params = {"text": Param("text", "", multiline=True)}

    def run(self, ctx, text):
        return {}


class Template(Node):
    category = "core"
    doc = "A text with {a} and {b} in it, filled with the 2 inputs."
    inputs = {"a": Input("ANY", optional=True), "b": Input("ANY", optional=True)}
    outputs = {"text": "TEXT"}
    params = {"template": Param("text", "{a}", multiline=True)}

    def run(self, ctx, template, a=None, b=None):
        fix = lambda v: json.dumps(v) if isinstance(v, (dict, list)) else ("" if v is None else str(v))
        return {"text": template.replace("{a}", fix(a)).replace("{b}", fix(b))}


class ReadText(Node):
    category = "core"
    doc = "The text of a file that a node made, for example a report or a JSON file."
    inputs = {"file": Input("FILE")}
    outputs = {"text": "TEXT"}

    def run(self, ctx, file):
        return {"text": open(file, errors="replace").read()}


class Shell(Node):
    category = "core"
    title = "Shell command"
    doc = ("Any command, for a step that has no node yet. The inputs are in the variables $A and $B, the folder for "
           "files is $OUT. The output file is $OUT/<output file>, and the output text is what the command prints.")
    inputs = {"a": Input("ANY", optional=True), "b": Input("ANY", optional=True)}
    outputs = {"file": "FILE", "text": "TEXT"}
    params = {"command": Param("text", 'echo "$A" > "$OUT/out.txt"', multiline=True, doc="Runs with zsh in $OUT."),
              "output_file": Param("text", "out.txt", doc="The name of the file that the command writes in $OUT.")}

    def run(self, ctx, command, output_file, a=None, b=None):
        fix = lambda v: json.dumps(v) if isinstance(v, (dict, list)) else ("" if v is None else str(v))
        _, out = ctx.sh(["/bin/zsh", "-c", command], env={"A": fix(a), "B": fix(b), "OUT": ctx.dir})
        f = ctx.path(output_file) if output_file else ""
        return {"file": f if f and os.path.exists(f) else None, "text": out}
