"""The command line of the playground.

  python3 -m playground serve [--port 8188]          the UI at http://127.0.0.1:8188
  python3 -m playground nodes                        the node types, with their inputs, outputs and parameters
  python3 -m playground check graphs/<name>.json     the errors of a graph
  python3 -m playground run graphs/<name>.json [--to <node id>] [--fresh <node id>] [--set <node>.<param>=<value>]
                                                     [--sweep <node>.<param>=<v1>,<v2>]
  python3 -m playground runs                         the last runs
  python3 -m playground compare <run id> <run id>    what is different between 2 runs, node by node
  python3 -m playground narrate [--model <id>]       the voice of the animated guide, made by a graph (D7)
"""
import argparse, json, os, sys, time

from . import engine as E, narrate as NR, node as N, server as S


def parse_value(v):
    try: return json.loads(v)
    except ValueError: return v


def main(argv=None):
    ap = argparse.ArgumentParser(prog="playground", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve"); s.add_argument("--port", type=int, default=int(os.environ.get("PLAYGROUND_PORT", 8188)))
    sub.add_parser("nodes")
    c = sub.add_parser("check"); c.add_argument("graph")
    r = sub.add_parser("run"); r.add_argument("graph"); r.add_argument("--to", action="append"); r.add_argument("--fresh", action="append")
    r.add_argument("--set", action="append", default=[]); r.add_argument("--sweep", action="append", default=[])
    sub.add_parser("runs")
    cp = sub.add_parser("compare"); cp.add_argument("a"); cp.add_argument("b")
    nr = sub.add_parser("narrate"); nr.add_argument("--model", default="qwen3-tts-1.7b"); nr.add_argument("--tries", type=int, default=3)
    nr.add_argument("--only", type=int, default=0)
    a = ap.parse_args(argv)

    if a.cmd == "serve": return S.serve(a.port)
    N.load_packs(S.PACKS)
    for e in N.LOAD_ERRORS: print(f"pack {e['pack']} did not load:\n{e['error']}", file=sys.stderr)

    if a.cmd == "nodes":
        for c in sorted(N.REGISTRY.values(), key=lambda c: c.type):
            sp = c.spec()
            print(f"{sp['type']}  ({sp['category']})  {sp['doc']}")
            for i in sp["inputs"]: print(f"    in   {i['name']}: {i['type']}" + (" (optional)" if i["optional"] else ""))
            for o in sp["outputs"]: print(f"    out  {o['name']}: {o['type']}")
            for p in sp["params"]: print(f"    set  {p['name']} = {p['default']!r}" + (f"  {p['choices']}" if p["choices"] and len(p["choices"]) < 12 else ""))
        return 0
    if a.cmd == "check":
        errs = E.validate(json.load(open(a.graph)))
        print("\n".join(errs) or "the graph is valid"); return 1 if errs else 0
    if a.cmd == "run":
        g = json.load(open(a.graph))
        for kv in a.set:
            k, v = kv.split("=", 1); g = E.apply_overrides(g, {k: parse_value(v)})
        sweep = {kv.split("=", 1)[0]: [parse_value(x) for x in kv.split("=", 1)[1].split(",")] for kv in a.sweep}
        runner = E.Runner()
        runs = runner.submit(g, g.get("name", os.path.basename(a.graph)), a.to, a.fresh, sweep or None)
        for run in runs:
            while run.rec["status"] in ("queued", "running"): time.sleep(0.5)
            print(f"run {run.id} {run.rec['overrides'] or ''}: {run.rec['status']} in {run.rec['seconds']} s")
            if run.rec.get("error"): print("  " + run.rec["error"].replace("\n", "\n  "))
            for nid, st in run.rec["nodes"].items():
                print(f"  {nid:10} {st['type']:28} {st['status']:9} {st['seconds'] or 0:>7} s  {json.dumps(st['outputs'], default=str)[:150] if st['outputs'] else (st['error'] or '')[:300]}")
        return 0 if all(r.rec["status"] == "ok" for r in runs) else 1
    if a.cmd == "narrate": return NR.main(a.model, a.tries, a.only)
    if a.cmd == "runs":
        for r in E.list_runs(30): print(f"{r['id']}  {r['status']:11} {r['seconds'] or '':>7}  {r['name']}  {r['overrides'] or ''}")
        return 0
    if a.cmd == "compare":
        A, B = E.load_run(a.a), E.load_run(a.b)
        pa = {n["id"]: n.get("params", {}) for n in A["graph"]["nodes"]}; pb = {n["id"]: n.get("params", {}) for n in B["graph"]["nodes"]}
        for nid in sorted(set(A["nodes"]) | set(B["nodes"])):
            sa, sb = A["nodes"].get(nid), B["nodes"].get(nid)
            same = sa and sb and sa["key"] == sb["key"]
            print(f"{nid:10} {'same result' if same else 'DIFFERENT'}")
            if not same:
                for k in sorted(set(pa.get(nid, {})) | set(pb.get(nid, {}))):
                    if pa.get(nid, {}).get(k) != pb.get(nid, {}).get(k): print(f"    {k}: {pa.get(nid, {}).get(k)!r} -> {pb.get(nid, {}).get(k)!r}")
                for side, st in (("A", sa), ("B", sb)):
                    if st: print(f"    {side}: {st['status']} {st['seconds']} s {json.dumps(st['outputs'], default=str)[:200] if st['outputs'] else ''}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
