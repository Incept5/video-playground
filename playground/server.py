"""The server of the UI: the pages in ui/, a JSON API, and the files that the nodes made. It listens on 127.0.0.1 only.

  GET  /api/nodes                 the node types; POST /api/nodes/reload imports the packs again
  GET  /api/graphs                the names of the graphs in graphs/
  GET  /api/graphs/<name>         1 graph;  PUT saves it
  POST /api/validate              {graph} -> {errors}
  POST /api/run                   {graph, name?, targets?, fresh?, sweep?} -> {runs: [ids]}
  GET  /api/runs                  the runs, newest first;  GET /api/runs/<id> 1 run
  POST /api/runs/<id>/stop        stop a run, or take it from the queue
  GET  /api/runs/<id>/log/<node>  the log of 1 node (?tail=N lines)
  GET  /api/text?path=            a text file that a node made (JSON, a report)
  POST /api/reveal                {path} -> show the file in the Finder
  GET  /files/<path>              a file under data/, with byte ranges so that a video can seek
  GET  /api/models                the list of models, the roles and the adapters
  PUT  /api/models/<id>           {entry, scope: team|local} add or change 1 model
  POST /api/models/<id>/enabled   {enabled}
  DELETE /api/models/<id>?scope=  remove 1 model from 1 file
  POST /api/models/<id>/test      run a small graph that uses the model -> {runs: [id]}
"""
import json, mimetypes, os, re, subprocess, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import builder as B, engine as E, models as M, node as N

UI = os.path.join(E.ROOT, "ui")
GRAPHS = os.path.join(E.ROOT, "graphs")
PACKS = [os.path.join(E.ROOT, "nodes")] + [p for p in os.environ.get("PLAYGROUND_NODES", "").split(os.pathsep) if p]
NAME = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
RUNNER = None
SAMPLE_LINE = "This is a short test of the voice for the academy videos."


def test_graph(e):
    """A small graph that makes the model do 1 job, so that the Models page can show the result."""
    clip = "~/dev/i5-ai-academy/voice/samples/drama3-voice1.wav"
    n = lambda i, t, p, x: {"id": i, "type": t, "params": p, "pos": [x, 0]}
    L = lambda a, b: {"from": a.split("."), "to": b.split(".")}
    if e["role"] == "voice":
        return {"name": f"test {e['id']}", "nodes": [n("text", "core.Text", {"text": SAMPLE_LINE}, 0), n("test", "voice.Speak", {"model": e["id"]}, 300),
                n("heard", "voice.Transcribe", {}, 600), n("score", "voice.WordError", {}, 900)],
                "links": [L("text.text", "test.text"), L("test.audio", "heard.audio"), L("heard.text", "score.heard"), L("text.text", "score.script")]}
    if e["role"] == "transcriber":
        return {"name": f"test {e['id']}", "nodes": [n("clip", "media.LoadFile", {"path": clip}, 0), n("words", "media.LoadFile", {"path": clip[:-4] + ".txt"}, 0),
                n("script", "core.ReadText", {}, 300), n("test", "voice.Transcribe", {"model": e["id"]}, 300), n("score", "voice.WordError", {}, 600)],
                "links": [L("clip.file", "test.audio"), L("words.file", "script.file"), L("test.text", "score.heard"), L("script.text", "score.script")]}
    if e["role"] == "accent":
        return {"name": f"test {e['id']}", "nodes": [n("clip", "media.LoadFile", {"path": clip}, 0), n("test", "voice.Accent", {"model": e["id"]}, 300)],
                "links": [L("clip.file", "test.audio")]}
    return {"name": f"test {e['id']}", "nodes": [n("test", "core.Ask", {"model": e["id"], "prompt": "In 1 sentence: what is a token in a language model?"}, 0)], "links": []}


def inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def allowed_file(path):
    """The UI reads only files under data/. A node that reads a file from disk copies it there first."""
    return inside(path, E.DATA)


def pick(folder, start=""):
    """Open the Finder dialog to choose a file or a folder. {"path": ...}, or {"path": null} if the person cancels."""
    if sys.platform != "darwin": return {"path": None, "error": "the Finder dialog is only on macOS: type the path"}
    start = os.path.expanduser(start)
    while start and not os.path.isdir(start): start = os.path.dirname(start)
    q = lambda t: '"' + t.replace("\\", "\\\\").replace('"', '\\"') + '"'
    what = "folder" if folder else "file"
    script = f"choose {what} with prompt {q('Choose a ' + what + ' for the video playground')}"
    if start: script += f" default location (POSIX file {q(start)})"
    r = subprocess.run(["osascript", "-e", "tell me to activate", "-e", f"POSIX path of ({script})"], capture_output=True, text=True)
    if r.returncode: return {"path": None, "error": None if "-128" in r.stderr else r.stderr.strip()}
    p = r.stdout.strip()
    return {"path": p.rstrip("/") if folder and len(p) > 1 else p}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    port = 8188

    def trusted(self):
        """Only the page of the playground may use the server, not a different web page in the same browser.

        The Host must be this machine (a DNS rebinding attack gives a different name). A change (POST, PUT) must
        come with the header X-Playground: a page of a different site cannot send it without a CORS preflight,
        and the server answers no preflight. Its Origin, if any, must be this server.
        """
        mine = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        if self.headers.get("Host") not in mine: return False
        if self.command in ("POST", "PUT", "DELETE"):
            if self.headers.get("X-Playground") != "1": return False
            o = self.headers.get("Origin")
            if o and o.split("://", 1)[-1] not in mine: return False
        return True

    def log_message(self, fmt, *a):
        if os.environ.get("PLAYGROUND_VERBOSE"): sys.stderr.write("%s\n" % (fmt % a))

    # -- replies
    def send(self, code, body=b"", ctype="application/json", headers=None):
        if self.command in ("POST", "PUT", "DELETE"): self.body()   # read the body of the request before the answer
        if isinstance(body, (dict, list)): body = json.dumps(body, default=str).encode()
        elif isinstance(body, str): body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items(): self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)

    def err(self, code, msg): self.send(code, {"error": msg})

    def body(self):
        """The JSON body, read once for each request. 1 handler serves all the requests of a connection (HTTP/1.1),
        so the body is kept with the request that sent it. A body that stays unread breaks the next request."""
        if getattr(self, "_body_of", None) is not self.headers:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if n else b""
            self._body_of, self._body = self.headers, raw
        try: return json.loads(self._body or b"{}")
        except ValueError: return {}

    def send_file(self, path):
        if not os.path.isfile(path): return self.err(404, "no such file")
        size = os.path.getsize(path); ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        rng = self.headers.get("Range"); start, end = 0, size - 1
        if rng and (m := re.match(r"bytes=(\d*)-(\d*)", rng)):
            if m.group(1): start = int(m.group(1)); end = int(m.group(2)) if m.group(2) else size - 1
            elif m.group(2): start = max(0, size - int(m.group(2)))
            end = min(end, size - 1)
            if start > end: return self.send(416, b"", "text/plain", {"Content-Range": f"bytes */{size}"})
            self.send_response(206); self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype); self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1)); self.send_header("Cache-Control", "no-store"); self.end_headers()
        if self.command == "HEAD": return
        with open(path, "rb") as f:
            f.seek(start); left = end - start + 1
            while left > 0:
                chunk = f.read(min(1 << 20, left))
                if not chunk: break
                try: self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError): return
                left -= len(chunk)

    # -- routes
    def do_HEAD(self): self.do_GET()

    def do_GET(self):
        if not self.trusted(): return self.err(403, "only the page of the playground can use this server")
        u = urllib.parse.urlparse(self.path); p, q = u.path, urllib.parse.parse_qs(u.query)
        try:
            if p == "/" or p == "/index.html": return self.send_file(os.path.join(UI, "index.html"))
            if p == "/learn": return self.send_file(os.path.join(UI, "learn.html"))
            if m := re.match(r"^/narration/([\w.-]+)$", p):   # the voice of the guide: python3 -m playground narrate
                f = os.path.join(E.DATA, "narration", m.group(1))
                return self.send_file(f) if os.path.exists(f) else self.err(404, "no narration: run python3 -m playground narrate")
            if p.startswith("/ui/"):
                f = os.path.join(UI, p[4:])
                return self.send_file(f) if inside(f, UI) else self.err(403, "outside ui/")
            if p.startswith("/files/"):
                f = urllib.parse.unquote(p[len("/files"):])
                return self.send_file(f) if allowed_file(f) else self.err(403, "the UI reads only files of the playground and of its runs")
            if p == "/api/nodes":
                return self.send(200, {"nodes": [c.spec() for c in sorted(N.REGISTRY.values(), key=lambda c: (c.category, c.type))],
                                       "errors": N.LOAD_ERRORS, "types": N.TYPES})
            if p == "/api/graphs":
                return self.send(200, sorted(f[:-5] for f in os.listdir(GRAPHS) if f.endswith(".json")))
            if m := re.match(r"^/api/graphs/([^/]+)$", p):
                name = urllib.parse.unquote(m.group(1))
                if not NAME.match(name): return self.err(400, "a graph name has letters, digits, - _ and . only")
                f = os.path.join(GRAPHS, name + ".json")
                return self.send_file(f) if os.path.exists(f) else self.err(404, "no such graph")
            if p == "/api/models":
                return self.send(200, {"models": M.all_entries(), "roles": M.ROLES, "adapters": M.ADAPTERS})
            if p == "/api/runs": return self.send(200, E.list_runs())
            if p == "/api/builds": return self.send(200, B.list_builds())
            if m := re.match(r"^/api/builds/([\w-]+)$", p):
                try: return self.send(200, B.load(m.group(1)))
                except (OSError, ValueError): return self.err(404, "no such draft")
            if m := re.match(r"^/api/packs/([a-z][a-z0-9_]{0,40})$", p):   # the source of a pack, for "Change this node with Claude"
                f = os.path.join(E.ROOT, "nodes", m.group(1) + ".py")
                return self.send(200, {"file": m.group(1) + ".py", "code": open(f).read()}) if os.path.exists(f) else self.err(404, "no pack in nodes/")
            if m := re.match(r"^/api/runs/([\w-]+)$", p):
                try: return self.send(200, E.load_run(m.group(1)))
                except FileNotFoundError: return self.err(404, "no such run")
            if m := re.match(r"^/api/runs/([\w-]+)/log/([\w-]+)$", p):
                rec = E.load_run(m.group(1)); st = rec["nodes"].get(m.group(2))
                if not st or not st.get("log"): return self.send(200, "", "text/plain; charset=utf-8")
                f = os.path.join(E.DATA, st["log"])
                if not inside(f, E.DATA) or not os.path.exists(f): return self.send(200, "", "text/plain; charset=utf-8")
                text = open(f, errors="replace").read()
                tail = int(q.get("tail", ["0"])[0])
                if tail: text = "\n".join(text.splitlines()[-tail:])
                return self.send(200, text, "text/plain; charset=utf-8")
            if p == "/api/text":
                f = q.get("path", [""])[0]
                if not allowed_file(f) or not os.path.isfile(f): return self.err(403, "not a file of the playground")
                return self.send(200, open(f, errors="replace").read(200_000), "text/plain; charset=utf-8")
            return self.err(404, "no such route")
        except Exception as e:
            return self.err(500, f"{type(e).__name__}: {e}")

    def do_PUT(self):
        if not self.trusted(): return self.err(403, "only the page of the playground can use this server")
        p = urllib.parse.urlparse(self.path).path
        if m := re.match(r"^/api/graphs/([^/]+)$", p):
            name = urllib.parse.unquote(m.group(1))
            if not NAME.match(name): return self.err(400, "a graph name has letters, digits, - _ and . only")
            g = self.body(); g["name"] = name
            E.write_json(os.path.join(GRAPHS, name + ".json"), g)
            return self.send(200, {"saved": name})
        if m := re.match(r"^/api/models/([^/]+)$", p):
            b = self.body(); e = b.get("entry", {}); e["id"] = urllib.parse.unquote(m.group(1))
            try: M.save(e, "local" if b.get("scope") == "local" else "team")
            except ValueError as x: return self.err(400, str(x))
            return self.send(200, {"saved": e["id"]})
        return self.err(404, "no such route")

    def do_DELETE(self):
        if not self.trusted(): return self.err(403, "only the page of the playground can use this server")
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query)
        if m := re.match(r"^/api/models/([^/]+)$", u.path):
            M.remove(urllib.parse.unquote(m.group(1)), q.get("scope", ["team"])[0]); return self.send(200, {"removed": True})
        return self.err(404, "no such route")

    def do_POST(self):
        if not self.trusted(): return self.err(403, "only the page of the playground can use this server")
        p = urllib.parse.urlparse(self.path).path
        try:
            if p == "/api/nodes/reload":
                N.load_packs(PACKS); return self.send(200, {"nodes": len(N.REGISTRY), "errors": N.LOAD_ERRORS})
            if p == "/api/builds":   # a draft by Claude: it costs money (the page says so before)
                b = self.body()
                if not (b.get("request") or "").strip(): return self.err(400, "say what the node must do")
                try: return self.send(200, B.start(b["request"].strip(), b.get("model") or "claude-opus-5-5", b.get("target"), b.get("parent"), b.get("error")))
                except ValueError as e: return self.err(400, str(e))
            if m := re.match(r"^/api/builds/([\w-]+)/(keep|undo)$", p):
                try: return self.send(200, (B.keep if m.group(2) == "keep" else B.undo)(m.group(1), PACKS))
                except (OSError, ValueError) as e: return self.err(400, str(e))
            if p == "/api/pick":   # the Finder dialog of macOS: the answer comes when the person chooses or cancels
                b = self.body(); return self.send(200, pick(b.get("kind") == "folder", b.get("start") or ""))
            if p == "/api/validate": return self.send(200, {"errors": E.validate(self.body()["graph"])})
            if p == "/api/run":
                b = self.body(); g = b["graph"]
                errs = E.validate(g) if not b.get("targets") else []
                if errs: return self.send(400, {"error": "the graph is not valid", "errors": errs})
                runs = RUNNER.submit(g, b.get("name", g.get("name", "")), b.get("targets"), b.get("fresh"), b.get("sweep"))
                return self.send(200, {"runs": [r.id for r in runs]})
            if m := re.match(r"^/api/models/([^/]+)/enabled$", p):
                M.set_enabled(urllib.parse.unquote(m.group(1)), bool(self.body().get("enabled"))); return self.send(200, {"ok": True})
            if m := re.match(r"^/api/models/([^/]+)/test$", p):
                e = M.get(urllib.parse.unquote(m.group(1)))
                if not e: return self.err(404, "no such model")
                if not e["enabled"]: return self.err(400, "the model is turned off: turn it on to test it")
                g = test_graph(e); errs = E.validate(g)
                if errs: return self.send(400, {"error": "the test graph is not valid", "errors": errs})
                runs = RUNNER.submit(g, g["name"], ["test"] + [x["id"] for x in g["nodes"] if x["id"] == "score"], ["test"])
                return self.send(200, {"runs": [r.id for r in runs]})
            if m := re.match(r"^/api/runs/([\w-]+)/stop$", p):
                return self.send(200, {"stopped": RUNNER.stop(m.group(1))})
            if p == "/api/reveal":
                f = self.body().get("path", "")
                if not allowed_file(f) or not os.path.exists(f): return self.err(403, "not a file of the playground")
                subprocess.run(["open", "-R", f]); return self.send(200, {"ok": True})
            return self.err(404, "no such route")
        except Exception as e:
            return self.err(500, f"{type(e).__name__}: {e}")


def serve(port=8188):
    global RUNNER
    N.load_packs(PACKS); E.fix_interrupted(); RUNNER = E.Runner()
    for e in N.LOAD_ERRORS: print(f"pack {e['pack']} did not load:\n{e['error']}", file=sys.stderr)
    H.port = port
    httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"video playground: http://127.0.0.1:{port}   ({len(N.REGISTRY)} node types, data in {E.DATA})", flush=True)
    try: httpd.serve_forever()
    except KeyboardInterrupt: pass
