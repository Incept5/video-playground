"""The tests of the engine: the check of a graph, the order, the cache, a failure, a sweep. Run: python3 -m unittest"""
import json, os, sys, tempfile, time, unittest

os.environ["PLAYGROUND_DATA"] = tempfile.mkdtemp(prefix="playground-test-")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playground import engine as E, node as N
from playground.node import Input, Node, Param

CALLS = []


class Num(Node):
    outputs = {"n": "NUMBER"}
    params = {"n": Param("number", 1)}
    def run(self, ctx, n): CALLS.append(("Num", n)); return {"n": n}


class Add(Node):
    inputs = {"a": Input("NUMBER"), "b": Input("NUMBER", optional=True)}
    outputs = {"n": "NUMBER", "file": "FILE"}
    def run(self, ctx, a, b=None):
        CALLS.append(("Add", a, b)); p = ctx.path("sum.txt"); open(p, "w").write(str(a + (b or 0)))
        return {"n": a + (b or 0), "file": p}


class Fail(Node):
    inputs = {"a": Input("NUMBER")}
    outputs = {"n": "NUMBER"}
    def run(self, ctx, a): ctx.sh(["sh", "-c", "echo before; exit 3"]); return {"n": a}


class Say(Node):
    inputs = {"t": Input("TEXT")}
    outputs = {}
    def run(self, ctx, t): return {}


for c in (Num, Add, Fail, Say): N.register(c, "t")


def graph(nodes, links):
    return {"name": "g", "nodes": [{"id": i, "type": t, "params": p, "pos": [0, 0]} for i, t, p in nodes],
            "links": [{"from": a.split("."), "to": b.split(".")} for a, b in links]}


def run(g, **kw):
    r = E.Run(g, **kw); r.execute(); return r.rec


G = graph([("x", "t.Num", {"n": 2}), ("y", "t.Num", {"n": 3}), ("s", "t.Add", {})], [("x.n", "s.a"), ("y.n", "s.b")])


class T(unittest.TestCase):
    def setUp(self):
        CALLS.clear()
        for c in (Num, Add, Fail, Say): N.register(c, "t")   # the test of the packs clears the registry

    def test_valid(self):
        self.assertEqual(E.validate(G), [])

    def test_errors(self):
        bad = graph([("x", "t.Num", {}), ("s", "t.Add", {}), ("z", "t.Say", {}), ("q", "t.Nope", {})], [("x.n", "z.t")])
        errs = "\n".join(E.validate(bad))
        self.assertIn("cannot feed", errs)          # NUMBER to TEXT
        self.assertIn("the input a has no link", errs)
        self.assertIn("no node type t.Nope", errs)

    def test_loop(self):
        g = graph([("a", "t.Add", {}), ("b", "t.Add", {})], [("a.n", "b.a"), ("b.n", "a.a")])
        self.assertTrue(any("loop" in e for e in E.validate(g)))

    def test_order_and_targets(self):
        self.assertEqual(E.order(G)[-1], "s")
        g = graph([("x", "t.Num", {}), ("y", "t.Num", {}), ("s", "t.Add", {})], [("x.n", "s.a")])
        self.assertEqual(set(E.order(g, ["s"])), {"x", "s"})   # y is not needed

    def test_cache(self):
        r1 = run(G); self.assertEqual(r1["status"], "ok"); self.assertEqual(r1["nodes"]["s"]["outputs"]["n"], 5)
        self.assertEqual(open(r1["nodes"]["s"]["outputs"]["file"]).read(), "5.0")
        n = len(CALLS); r2 = run(G)
        self.assertEqual(len(CALLS), n)                          # nothing ran again
        self.assertEqual({s["status"] for s in r2["nodes"].values()}, {"cached"})
        r3 = run(E.apply_overrides(G, {"y.n": 4}))               # 1 change: y and s run, x comes from the cache
        st = {k: v["status"] for k, v in r3["nodes"].items()}
        self.assertEqual(st, {"x": "cached", "y": "ok", "s": "ok"}); self.assertEqual(r3["nodes"]["s"]["outputs"]["n"], 6)

    def test_fresh(self):
        run(G); r = run(G, fresh=["s"])
        self.assertEqual(r["nodes"]["s"]["status"], "ok"); self.assertEqual(r["nodes"]["x"]["status"], "cached")

    def test_failure(self):
        g = graph([("x", "t.Num", {"n": 7}), ("f", "t.Fail", {}), ("s", "t.Add", {})], [("x.n", "f.a"), ("f.n", "s.a")])
        r = run(g)
        self.assertEqual(r["status"], "failed"); self.assertEqual(r["nodes"]["f"]["status"], "failed")
        self.assertIn("code 3", r["nodes"]["f"]["error"]); self.assertEqual(r["nodes"]["s"]["status"], "skipped")
        log = open(os.path.join(E.DATA, r["nodes"]["f"]["log"])).read(); self.assertIn("before", log)
        self.assertFalse(os.path.exists(os.path.join(E.CACHE, r["nodes"]["f"]["key"], "outputs.json")))  # a failure is not cached

    def test_sweep(self):
        combos = E.expand_sweep({"x.n": [1, 2], "y.n": [10, 20, 30]})
        self.assertEqual(len(combos), 6)
        runner = E.Runner(); runs = runner.submit(G, sweep={"y.n": [10, 20]})
        while any(r.rec["status"] in ("queued", "running") for r in runs): time.sleep(0.05)
        self.assertEqual([r.rec["nodes"]["s"]["outputs"]["n"] for r in runs], [12, 22])
        self.assertEqual(runs[0].rec["group"], runs[1].rec["group"])

    def test_record(self):
        r = run(G); saved = E.load_run(r["id"])
        self.assertEqual(saved["graph"]["nodes"][0]["id"], "x"); self.assertIn("playground", saved["provenance"])
        self.assertTrue(any(x["id"] == r["id"] for x in E.list_runs()))

    def test_code_change_changes_key(self):
        k1 = E.node_key(Num, {"n": 1}, {})
        old = Num.source_hash; Num.source_hash = "different"
        try: self.assertNotEqual(k1, E.node_key(Num, {"n": 1}, {}))
        finally: Num.source_hash = old

    def test_compatible(self):
        self.assertTrue(N.compatible("AUDIO", "FILE")); self.assertTrue(N.compatible("ANY", "TEXT"))
        self.assertFalse(N.compatible("WORKSPACE", "FILE")); self.assertFalse(N.compatible("TEXT", "NUMBER"))


class Packs(unittest.TestCase):
    def test_packs_load(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        reg = N.load_packs([os.path.join(root, "nodes")])
        self.assertEqual(N.LOAD_ERRORS, [])
        self.assertIn("academy.Workspace", reg); self.assertNotIn("academy.Step", reg)
        for g in os.listdir(os.path.join(root, "graphs")):
            self.assertEqual(E.validate(json.load(open(os.path.join(root, "graphs", g)))), [], g)


if __name__ == "__main__":
    unittest.main()
