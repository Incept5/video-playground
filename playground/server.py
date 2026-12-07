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
"""
import json, mimetypes, os, re, subprocess, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import engine as E, node as N

UI = os.path.join(E.ROOT, "ui")
GRAPHS = os.path.join(E.ROOT, "graphs")
PACKS = [os.path.join(E.ROOT, "nodes")] + [p for p in os.environ.get("PLAYGROUND_NODES", "").split(os.pathsep) if p]
NAME = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
RUNNER = None


def inside(path, root):
    path, root = os.path.realpath(path), os.path.realpath(root)
    return path == root or path.startswith(root + os.sep)


def allowed_file(path):
    """The UI reads only files under data/. A node that reads a file from disk copies it there first."""
    return inside(path, E.DATA)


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
        if self.command in ("POST", "PUT"):
            if self.headers.get("X-Playground") != "1": return False
            o = self.headers.get("Origin")
            if o and o.split("://", 1)[-1] not in mine: return False
        return True

    def log_message(self, fmt, *a):
        if os.environ.get("PLAYGROUND_VERBOSE"): sys.stderr.write("%s\n" % (fmt % a))

    # -- replies
    def send(self, code, body=b"", ctype="application/json", headers=None):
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
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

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
            if p == "/api/runs": return self.send(200, E.list_runs())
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
        return self.err(404, "no such route")

    def do_POST(self):
        if not self.trusted(): return self.err(403, "only the page of the playground can use this server")
        p = urllib.parse.urlparse(self.path).path
        try:
            if p == "/api/nodes/reload":
                N.load_packs(PACKS); return self.send(200, {"nodes": len(N.REGISTRY), "errors": N.LOAD_ERRORS})
            if p == "/api/validate": return self.send(200, {"errors": E.validate(self.body()["graph"])})
            if p == "/api/run":
                b = self.body(); g = b["graph"]
                errs = E.validate(g) if not b.get("targets") else []
                if errs: return self.send(400, {"error": "the graph is not valid", "errors": errs})
                runs = RUNNER.submit(g, b.get("name", g.get("name", "")), b.get("targets"), b.get("fresh"), b.get("sweep"))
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
