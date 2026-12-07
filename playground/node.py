"""A node is 1 step of a pipeline: 1 Python class in a file of nodes/.

A node class names its inputs, its outputs and its parameters, and its method run() does the work. The file name
is the pack: the class Voice in nodes/academy.py is the node type "academy.Voice". README.md, part "Write a node",
has an example.
"""
import glob, hashlib, importlib.util, inspect, os, sys, traceback

# The types of a value that goes along a link. A file type holds the absolute path of a file.
TYPES = ["TEXT", "NUMBER", "JSON", "FILE", "AUDIO", "VIDEO", "IMAGE", "WORKSPACE", "ANY"]
MEDIA = {"FILE", "AUDIO", "VIDEO", "IMAGE"}


def compatible(out_type, in_type):
    """An output can feed an input of the same type, of ANY, and a media file can feed any media input."""
    return out_type == in_type or "ANY" in (out_type, in_type) or (out_type in MEDIA and in_type in MEDIA)


class Param:
    """1 setting of a node, shown as 1 field in the inspector.

    kind: text, number, int, bool or choice. choices: a list, or a function that gives a list. A text parameter
    with choices shows them as suggestions and still accepts any value (suggest=True).
    """
    def __init__(self, kind="text", default=None, choices=None, doc="", min=None, max=None, step=None,
                 multiline=False, suggest=False):
        self.kind, self.default, self.choices, self.doc = kind, default, choices, doc
        self.min, self.max, self.step, self.multiline, self.suggest = min, max, step, multiline, suggest

    def spec(self, name):
        choices = self.choices
        if callable(choices):
            try: choices = list(choices())
            except Exception as e: choices = [f"(error: {e})"]
        return {"name": name, "kind": self.kind, "default": self.default, "choices": choices, "doc": self.doc,
                "min": self.min, "max": self.max, "step": self.step, "multiline": self.multiline, "suggest": self.suggest}

    def coerce(self, v):
        if v is None or v == "": return self.default if v is None else ("" if self.kind == "text" else self.default)
        if self.kind == "number": return float(v)
        if self.kind == "int": return int(float(v))
        if self.kind == "bool": return v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on")
        return v


class Input:
    def __init__(self, type, doc="", optional=False):
        assert type in TYPES, type
        self.type, self.doc, self.optional = type, doc, optional


class Node:
    """The base class. A subclass sets the class attributes and writes run()."""
    title = None          # the name on the canvas; the class name if None
    category = "other"    # the group in the palette
    doc = ""              # what the node does, in 1 to 3 sentences
    version = 1           # add 1 when a helper outside the class changes what the node makes
    cacheable = True      # False: the node runs each time, for example when it reads the clock
    inputs = {}           # name -> Input
    outputs = {}          # name -> type
    params = {}           # name -> Param
    type = None           # set when the pack loads: "<pack>.<ClassName>"
    source_hash = ""      # set when the pack loads: a change to the code of the class changes the cache key
    abstract = False      # True: a base class for other nodes, not in the palette (set it in the class itself)

    @classmethod
    def fingerprint(cls, params):
        """A text that changes when a thing outside the graph that the node reads changes (a file on disk)."""
        return ""

    def run(self, ctx, **values):
        raise NotImplementedError

    @classmethod
    def spec(cls):
        return {"type": cls.type, "title": cls.title or cls.__name__, "category": cls.category, "doc": cls.doc,
                "cacheable": cls.cacheable,
                "inputs": [{"name": n, "type": i.type, "doc": i.doc, "optional": i.optional} for n, i in cls.inputs.items()],
                "outputs": [{"name": n, "type": t} for n, t in cls.outputs.items()],
                "params": [p.spec(n) for n, p in cls.params.items()]}

    @classmethod
    def resolve_params(cls, given):
        return {n: p.coerce((given or {}).get(n, p.default)) for n, p in cls.params.items()}


REGISTRY = {}
LOAD_ERRORS = []


def load_packs(dirs):
    """Import each file of nodes/ (and of each folder in dirs) again, and register its node classes."""
    REGISTRY.clear(); LOAD_ERRORS.clear()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in [root] + list(dirs):       # a pack imports playground.node, and a helper file of its folder (_name.py)
        if p not in sys.path: sys.path.insert(0, p)
    for m in [m for m in sys.modules if m.startswith("_") and getattr(sys.modules[m], "__file__", "") and
              os.path.dirname(sys.modules[m].__file__ or "") in [os.path.abspath(d) for d in dirs]]:
        del sys.modules[m]              # a helper file is imported again too, so that a reload sees its changes
    for d in dirs:
        for path in sorted(glob.glob(os.path.join(d, "*.py"))):
            pack = os.path.splitext(os.path.basename(path))[0]
            if pack.startswith("_"): continue
            name = f"playground_nodes_{pack}"
            try:
                spec = importlib.util.spec_from_file_location(name, path)
                mod = importlib.util.module_from_spec(spec); sys.modules[name] = mod; spec.loader.exec_module(mod)
            except Exception:
                LOAD_ERRORS.append({"pack": pack, "error": traceback.format_exc(limit=4)}); continue
            for obj in vars(mod).values():
                if inspect.isclass(obj) and issubclass(obj, Node) and obj is not Node and obj.__module__ == name \
                        and not obj.__dict__.get("abstract"):
                    register(obj, pack)
    return REGISTRY


def register(cls, pack):
    cls.type = f"{pack}.{cls.__name__}"
    try: src = inspect.getsource(cls)
    except (OSError, TypeError): src = cls.__name__
    cls.source_hash = hashlib.sha256(src.encode()).hexdigest()[:16]
    REGISTRY[cls.type] = cls
    return cls
