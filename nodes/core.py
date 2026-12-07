"""Core nodes: text, a note, a template, and a shell command for any step that has no node yet."""
import json, os

from playground.node import Input, Node, Param
import _adapters as AD


class Text(Node):
    category = "core"
    doc = "A text that you type: a line of narration, a prompt, a reason for a change."
    outputs = {"text": "TEXT"}
    stage = "start"
    output_docs = {"text": "the text that you typed"}
    params = {"text": Param("text", "", multiline=True)}

    def run(self, ctx, text):
        return {"text": text}


class Note(Node):
    category = "core"
    doc = "A note on the canvas. It has no inputs and no outputs, and it does nothing."
    stage = "note"
    params = {"text": Param("text", "", multiline=True)}

    def run(self, ctx, text):
        return {}


class Template(Node):
    category = "core"
    doc = "A text with {a} and {b} in it, filled with the 2 inputs."
    inputs = {"a": Input("ANY", optional=True), "b": Input("ANY", optional=True)}
    outputs = {"text": "TEXT"}
    output_docs = {"text": "the template, with {a} and {b} filled in"}
    params = {"template": Param("text", "{a}", multiline=True)}

    def run(self, ctx, template, a=None, b=None):
        fix = lambda v: json.dumps(v) if isinstance(v, (dict, list)) else ("" if v is None else str(v))
        return {"text": template.replace("{a}", fix(a)).replace("{b}", fix(b))}


class ReadText(Node):
    category = "core"
    doc = "The text of a file that a node made, for example a report or a JSON file."
    inputs = {"file": Input("FILE")}
    outputs = {"text": "TEXT"}
    output_docs = {"text": "the text in the file"}

    def run(self, ctx, file):
        return {"text": open(file, errors="replace").read()}


class Shell(Node):
    category = "core"
    title = "Shell command"
    doc = ("Any command, for a step that has no node yet. The inputs are in the variables $A and $B, the folder for "
           "files is $OUT. The output file is $OUT/<output file>, and the output text is what the command prints.")
    inputs = {"a": Input("ANY", optional=True), "b": Input("ANY", optional=True)}
    outputs = {"file": "FILE", "text": "TEXT"}
    output_docs = {"file": "the file that the command wrote in $OUT", "text": "what the command printed"}
    params = {"command": Param("text", 'echo "$A" > "$OUT/out.txt"', multiline=True, doc="Runs with zsh in $OUT."),
              "output_file": Param("text", "out.txt", doc="The name of the file that the command writes in $OUT.")}

    def run(self, ctx, command, output_file, a=None, b=None):
        fix = lambda v: json.dumps(v) if isinstance(v, (dict, list)) else ("" if v is None else str(v))
        _, out = ctx.sh(["/bin/zsh", "-c", command], env={"A": fix(a), "B": fix(b), "OUT": ctx.dir})
        f = ctx.path(output_file) if output_file else ""
        return {"file": f if f and os.path.exists(f) else None, "text": out}


class Ask(Node):
    category = "core"
    title = "Ask a writer"
    doc = "Ask a writer model of the list of models 1 question, and get its answer. It costs money for each run."
    inputs = {"text": Input("TEXT", optional=True, doc="If linked, it is added after the prompt.")}
    outputs = {"text": "TEXT", "info": "JSON"}
    output_docs = {"text": "the answer of the writer", "info": "the model, the cost in US dollars and the time"}
    params = {"model": Param("model", "claude-haiku-5-5", role="writer"),
              "prompt": Param("text", "", multiline=True)}

    def run(self, ctx, model, prompt, text=None):
        q = prompt + (("\n\n" + text) if text else "")
        if not q.strip(): raise RuntimeError("give a prompt")
        answer, info = AD.ask(ctx, model, q)
        return {"text": answer, "info": {"model": model["id"], **info}}
