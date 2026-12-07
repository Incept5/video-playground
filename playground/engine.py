"""The engine: it checks a graph, runs its nodes in order, keeps each result in the cache, and records each run.

The words:
  graph   a JSON file: {"nodes": [{"id", "type", "params", "pos"}], "links": [{"from": [id, output], "to": [id, input]}]}
  key     the hash of 1 node's code, its parameters and the keys of the nodes before it. The same key means the same
          result, so the node does not run again. A change upstream gives a new key to each node after it.
  cache   data/cache/<key>/: the files of 1 node result, and outputs.json, which is written last.
  run     data/runs/<run id>/run.json: the graph as it was, the status, the time and the key of each node, and the
          version of the code. The log of each node is in data/runs/<run id>/logs/<node id>.txt.
  sweep   1 graph, run once for each value of a parameter (or each combination of the values of 2 or more).
"""
import datetime, hashlib, itertools, json, os, queue, random, shutil, signal, subprocess, threading, time, traceback

from . import node as N

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.abspath(os.environ.get("PLAYGROUND_DATA", os.path.join(ROOT, "data")))
CACHE, RUNS = os.path.join(DATA, "cache"), os.path.join(DATA, "runs")


class Cancelled(Exception):
    pass


def now(): return datetime.datetime.now().isoformat(timespec="seconds")


def write_json(path, obj):
    tmp = f"{path}.tmp{threading.get_ident()}"
    with open(tmp, "w") as f: json.dump(obj, f, indent=1, default=str)
    os.replace(tmp, path)


# ---------------------------------------------------------------- the graph

def validate(graph, registry=None):
    """The errors of a graph, as a list of texts. An empty list: the graph can run."""
    reg = registry or N.REGISTRY
    errs, nodes = [], {}
    for n in graph.get("nodes", []):
        if n["id"] in nodes: errs.append(f"2 nodes have the id {n['id']}")
        nodes[n["id"]] = n
        if n["type"] not in reg: errs.append(f"{n['id']}: no node type {n['type']} (a pack did not load?)")
    seen = set()
    for l in graph.get("links", []):
        (a, ao), (b, bi) = l["from"], l["to"]
        if a not in nodes or b not in nodes: errs.append(f"a link names a node that is not in the graph: {a} -> {b}"); continue
        A, B = reg.get(nodes[a]["type"]), reg.get(nodes[b]["type"])
        if not A or not B: continue
        if ao not in A.outputs: errs.append(f"{a}: no output {ao}"); continue
        if bi not in B.inputs: errs.append(f"{b}: no input {bi}"); continue
        if not N.compatible(A.outputs[ao], B.inputs[bi].type): errs.append(f"{a}.{ao} ({A.outputs[ao]}) cannot feed {b}.{bi} ({B.inputs[bi].type})")
        if (b, bi) in seen: errs.append(f"{b}.{bi} has 2 links")
        seen.add((b, bi))
    for nid, n in nodes.items():
        cls = reg.get(n["type"])
        if not cls: continue
        for name, inp in cls.inputs.items():
            if not inp.optional and (nid, name) not in seen: errs.append(f"{nid} ({cls.title or cls.__name__}): the input {name} has no link")
        for name, p in cls.params.items():
            if p.kind == "model":
                err = p.check_model((n.get("params") or {}).get(name) or p.default)
                if err: errs.append(f"{nid} ({cls.title or cls.__name__}): {name}: {err}")
    try: order(graph)
    except ValueError as e: errs.append(str(e))
    return errs


def upstream(graph):
    """node id -> {input name: (node id, output name)}"""
    up = {n["id"]: {} for n in graph["nodes"]}
    for l in graph.get("links", []):
        up.setdefault(l["to"][0], {})[l["to"][1]] = tuple(l["from"])
    return up


def order(graph, targets=None):
    """The ids of the nodes to run, each after the nodes it needs. targets: only these nodes and the nodes before them."""
    up = upstream(graph)
    ids = [n["id"] for n in graph["nodes"]]
    want = set(ids) if not targets else set()
    stack = list(targets or [])
    while stack:
        x = stack.pop()
        if x in want: continue
        want.add(x); stack += [a for a, _ in up.get(x, {}).values()]
    out, state = [], {}
    def visit(x, path):
        if state.get(x) == 2: return
        if state.get(x) == 1: raise ValueError("the graph has a loop: " + " -> ".join(path + [x]))
        state[x] = 1
        for a, _ in up.get(x, {}).values(): visit(a, path + [x])
        state[x] = 2; out.append(x)
    for x in ids:
        if x in want: visit(x, [])
    return out


def expand_sweep(sweep):
    """{"n3.tail": [1.2, 2.4], "n4.model": ["a", "b"]} -> 4 dicts of overrides, 1 for each combination."""
    if not sweep: return [{}]
    keys = list(sweep)
    return [dict(zip(keys, combo)) for combo in itertools.product(*[sweep[k] for k in keys])]


def apply_overrides(graph, overrides):
    g = json.loads(json.dumps(graph))
    byid = {n["id"]: n for n in g["nodes"]}
    for k, v in overrides.items():
        nid, p = k.split(".", 1)
        byid[nid].setdefault("params", {})[p] = v
    return g


def node_key(cls, params, inputs_fp):
    h = hashlib.sha256(json.dumps({"type": cls.type, "code": cls.source_hash, "version": cls.version, "params": params,
                                   "outside": cls.fingerprint(params), "inputs": inputs_fp}, sort_keys=True, default=str).encode())
    return h.hexdigest()[:20]


# ---------------------------------------------------------------- 1 node at work

class Context:
    """What run() gets: the folder for its files, a log, a way to run a command, and the cancel signal."""

    def __init__(self, dir, log_path, cancel, on_progress, node_id, run_id):
        self.dir, self.log_path, self.cancel, self.node_id, self.run_id = dir, log_path, cancel, node_id, run_id
        self._progress, self._procs = on_progress, []
        os.makedirs(dir, exist_ok=True)

    @property
    def cancelled(self): return self.cancel.is_set()

    def log(self, *msg):
        with open(self.log_path, "a") as f: f.write(" ".join(str(m) for m in msg) + "\n")

    def progress(self, fraction=None, note=""):
        self._progress(fraction, note)

    def path(self, *parts): return os.path.join(self.dir, *parts)

    def sh(self, cmd, cwd=None, env=None, check=True, shell=False):
        """Run a command. Its output goes to the log of the node, line by line. Returns (return code, the last 200 lines)."""
        if self.cancelled: raise Cancelled()
        e = dict(os.environ); e.update({k: str(v) for k, v in (env or {}).items() if v is not None}); e["PYTHONUNBUFFERED"] = "1"
        self.log(f"$ {cmd if isinstance(cmd, str) else ' '.join(map(str, cmd))}" + (f"   (in {cwd})" if cwd else "")
                 + "".join(f"\n  {k}={v}" for k, v in (env or {}).items() if v not in (None, "")))
        p = subprocess.Popen(cmd, cwd=cwd or self.dir, env=e, shell=shell, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, bufsize=1, start_new_session=True)
        self._procs.append(p); tail = []
        with open(self.log_path, "a") as f:
            for line in p.stdout:
                f.write(line); f.flush(); tail.append(line.rstrip("\n")); tail = tail[-200:]
        p.wait(); self._procs.remove(p)
        if self.cancelled: raise Cancelled()
        if check and p.returncode: raise RuntimeError(f"the command ended with code {p.returncode}:\n" + "\n".join(tail[-25:]))
        return p.returncode, "\n".join(tail)

    def kill(self):
        for p in list(self._procs):
            try: os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError: pass


# ---------------------------------------------------------------- 1 run

class Run:
    def __init__(self, graph, name="", targets=None, fresh=None, overrides=None, group=None):
        self.id = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3] + "%02x" % random.getrandbits(8)
        self.dir = os.path.join(RUNS, self.id); os.makedirs(os.path.join(self.dir, "logs"), exist_ok=True)
        self.graph = apply_overrides(graph, overrides or {})
        self.cancel, self.ctx = threading.Event(), None
        self.fresh = set(fresh or [])
        self.rec = {"id": self.id, "name": name or graph.get("name", ""), "group": group, "overrides": overrides or {},
                    "status": "queued", "queued": now(), "started": None, "finished": None, "seconds": None,
                    "targets": targets, "graph": self.graph, "provenance": provenance(), "nodes": {}}
        try: ids = order(self.graph, targets)
        except ValueError as e: ids = []; self.rec["error"] = str(e)
        for nid in ids:
            n = self.node(nid)
            self.rec["nodes"][nid] = {"type": n["type"], "status": "waiting", "key": None, "seconds": None,
                                      "outputs": None, "error": None, "progress": None, "note": ""}
        self.save()

    def node(self, nid): return next(n for n in self.graph["nodes"] if n["id"] == nid)
    def save(self): write_json(os.path.join(self.dir, "run.json"), self.rec)

    def execute(self):
        r = self.rec; r["status"], r["started"] = "running", now(); t0 = time.time(); self.save()
        # only the nodes that this run needs are checked: an error in a different branch does not stop the run
        ids = set(r["nodes"])
        sub = {"nodes": [n for n in self.graph["nodes"] if n["id"] in ids],
               "links": [l for l in self.graph.get("links", []) if l["from"][0] in ids and l["to"][0] in ids]}
        errs = validate(sub) if not r.get("error") else [r["error"]]
        if errs:
            r["status"], r["error"], r["finished"] = "failed", "the graph is not valid:\n" + "\n".join(errs), now(); self.save(); return
        up, values, keys = upstream(self.graph), {}, {}
        for nid in r["nodes"]:
            st = r["nodes"][nid]
            if self.cancel.is_set(): st["status"] = "cancelled"; continue
            bad = [a for a, _ in up.get(nid, {}).values() if r["nodes"][a]["status"] not in ("ok", "cached")]
            if bad: st["status"], st["error"] = "skipped", f"a node before it did not finish: {', '.join(sorted(set(bad)))}"; self.save(); continue
            self.run_node(nid, up.get(nid, {}), values, keys)
        statuses = {s["status"] for s in r["nodes"].values()}
        r["status"] = "cancelled" if self.cancel.is_set() else ("failed" if statuses & {"failed", "skipped"} else "ok")
        r["finished"], r["seconds"] = now(), round(time.time() - t0, 1); self.save()

    def run_node(self, nid, ups, values, keys):
        st, n = self.rec["nodes"][nid], self.node(nid)
        cls = N.REGISTRY[n["type"]]
        params = cls.resolve_params(n.get("params"))
        inputs = {name: values[a][ao] for name, (a, ao) in ups.items()}
        key = node_key(cls, params, {name: f"{keys[a]}:{ao}" for name, (a, ao) in ups.items()})
        keys[nid], st["key"] = key, key
        # a node fed by a node that ran again with no cache runs again too: it must use the new result, not the
        # result of the old take that has the same key in the cache
        if any(a in self.fresh for a, _ in ups.values()): self.fresh.add(nid); st["note"] = "ran again: a node before it made a new result"
        cdir, log = os.path.join(CACHE, key), os.path.join(self.dir, "logs", f"{nid}.txt")
        done = os.path.join(cdir, "outputs.json")
        with key_lock(key):
            if cls.cacheable and nid not in self.fresh and os.path.exists(done):
                d = json.load(open(done)); values[nid] = d["outputs"]
                st.update(status="cached", outputs=d["outputs"], seconds=0, from_run=d["meta"].get("run"), log=d["meta"].get("log"))
                self.save(); return
            if os.path.exists(cdir): shutil.rmtree(cdir)
            st.update(status="running", started=now(), log=os.path.relpath(log, DATA)); self.save()
            t0 = time.time()
            def prog(f, note):
                st["progress"], st["note"] = f, note; self.save()
            self.ctx = Context(os.path.join(cdir, "files"), log, self.cancel, prog, nid, self.id)
            self.ctx.log(f"# {cls.type} · node {nid} · run {self.id} · key {key} · {now()}")
            self.ctx.log("# params " + json.dumps(params, default=str))
            try:
                out = cls().run(self.ctx, **{**params, **inputs}) or {}
                missing = [o for o in cls.outputs if o not in out]
                if missing: raise RuntimeError(f"run() gave no value for the outputs {missing}")
                out = {k: v for k, v in out.items() if k in cls.outputs}
                secs = round(time.time() - t0, 1)
                write_json(done, {"outputs": out, "meta": {"run": self.id, "node": nid, "type": cls.type, "params": params,
                                                           "seconds": secs, "finished": now(), "log": os.path.relpath(log, DATA)}})
                values[nid] = out; st.update(status="ok", outputs=out, seconds=secs, progress=1)
                self.ctx.log(f"# ok in {secs} s")
            except Cancelled:
                st.update(status="cancelled", seconds=round(time.time() - t0, 1)); self._keep_failed(nid, cdir)
            except Exception as e:
                st.update(status="failed", error=str(e)[-4000:], seconds=round(time.time() - t0, 1))
                self.ctx.log(traceback.format_exc()); self._keep_failed(nid, cdir)
            self.ctx = None; self.save()

    def _keep_failed(self, nid, cdir):
        """The files of a node that failed go to the run, for a person to look at, and not to the cache."""
        if os.path.exists(cdir):
            dst = os.path.join(self.dir, "failed", nid); os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.move(cdir, dst); self.rec["nodes"][nid]["kept"] = os.path.relpath(dst, DATA)

    def stop(self):
        self.cancel.set()
        if self.ctx: self.ctx.kill()
        if self.rec["status"] == "queued": self.rec["status"] = "cancelled"; self.save()


_locks, _locks_lock = {}, threading.Lock()
def key_lock(key):
    with _locks_lock: return _locks.setdefault(key, threading.Lock())


def git_state(path):
    try:
        c = subprocess.run(["git", "-C", path, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, timeout=10).stdout.strip()
        d = subprocess.run(["git", "-C", path, "status", "--porcelain"], capture_output=True, text=True, timeout=20).stdout.strip()
        return {"commit": c or None, "changed_files": len(d.splitlines()) if d else 0}
    except Exception:
        return {"commit": None, "changed_files": None}


def provenance():
    return {"playground": git_state(ROOT)}


# ---------------------------------------------------------------- the queue: 1 run at a time

class Runner:
    """Runs execute 1 after the other: a voice or a render uses the whole machine."""

    def __init__(self):
        self.q, self.active, self.queued = queue.Queue(), None, {}
        threading.Thread(target=self._loop, daemon=True).start()

    def submit(self, graph, name="", targets=None, fresh=None, sweep=None):
        group = datetime.datetime.now().strftime("sweep-%H%M%S-") + "%03x" % random.getrandbits(12) if sweep else None
        runs = [Run(graph, name, targets, fresh, ov, group) for ov in expand_sweep(sweep)]
        for r in runs: self.queued[r.id] = r; self.q.put(r)
        return runs

    def _loop(self):
        while True:
            r = self.q.get(); self.queued.pop(r.id, None)
            if r.cancel.is_set(): continue
            self.active = r
            try: r.execute()
            except Exception:
                r.rec["status"], r.rec["error"] = "failed", traceback.format_exc(); r.save()
            self.active = None

    def stop(self, run_id):
        r = self.active if self.active and self.active.id == run_id else self.queued.get(run_id)
        if r: r.stop(); return True
        return False


def list_runs(limit=200):
    if not os.path.isdir(RUNS): return []
    out = []
    for rid in sorted(os.listdir(RUNS), reverse=True)[:limit]:
        p = os.path.join(RUNS, rid, "run.json")
        try: r = json.load(open(p))
        except Exception: continue
        counts = {}
        for s in r["nodes"].values(): counts[s["status"]] = counts.get(s["status"], 0) + 1
        out.append({k: r.get(k) for k in ("id", "name", "group", "overrides", "status", "queued", "started", "finished", "seconds", "error")} | {"counts": counts})
    return out


def load_run(rid):
    return json.load(open(os.path.join(RUNS, rid, "run.json")))


def fix_interrupted():
    """A run that was running when the server stopped did not finish: say so in its record."""
    for r in list_runs(10_000):
        if r["status"] in ("running", "queued"):
            p = os.path.join(RUNS, r["id"], "run.json"); rec = json.load(open(p))
            rec["status"] = "interrupted"
            for s in rec["nodes"].values():
                if s["status"] in ("running", "waiting"): s["status"] = "interrupted"
            write_json(p, rec)
