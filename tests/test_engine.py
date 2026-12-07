"""The tests of the engine: the check of a graph, the order, the cache, a failure, a sweep. Run: python3 -m unittest"""
import json, os, sys, tempfile, time, unittest

os.environ["PLAYGROUND_DATA"] = tempfile.mkdtemp(prefix="playground-test-")
os.environ["PLAYGROUND_MODELS_LOCAL"] = os.path.join(os.environ["PLAYGROUND_DATA"], "models.local.json")   # not the file of the person
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from playground import engine as E, models as M, node as N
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
        # the nodes after a fresh node run again: they must see the new result (a new voice take), not the old one
        run(G); r = run(G, fresh=["x"])
        self.assertEqual(r["nodes"]["x"]["status"], "ok"); self.assertEqual(r["nodes"]["s"]["status"], "ok")
        self.assertEqual(r["nodes"]["y"]["status"], "cached")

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


class UsesModel(Node):
    outputs = {"id": "TEXT"}
    params = {"model": Param("model", "v1", role="voice"), "voice": Param("text", "", needs="named_voices")}
    def run(self, ctx, model, voice): return {"id": model["id"] + ":" + model["model"]}


class Models(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp(); self.saved = (M.TEAM, M.LOCAL)
        M.TEAM, M.LOCAL = os.path.join(d, "models.json"), os.path.join(d, "models.local.json")
        json.dump({"models": [{"id": "v1", "role": "voice", "adapter": "macos-say", "model": "say", "label": "One"},
                              {"id": "w1", "role": "writer", "adapter": "claude-cli", "model": "claude-x"}]}, open(M.TEAM, "w"))
        N.register(UsesModel, "t")

    def tearDown(self): M.TEAM, M.LOCAL = self.saved

    def test_list_and_spec(self):
        self.assertEqual([e["id"] for e in M.of_role("voice")], ["v1"])
        sp = UsesModel.spec()["params"]
        self.assertEqual(sp[0]["choices"][0]["label"], "One"); self.assertEqual(sp[1]["needs"], "named_voices")

    def test_local_override_and_off(self):
        M.set_enabled("v1", False)
        self.assertEqual(M.of_role("voice"), []); self.assertEqual(M.get("v1")["source"], "team, changed here")
        g = graph([("a", "t.UsesModel", {"model": "v1"})], [])
        self.assertTrue(any("turned off" in e for e in E.validate(g)))
        M.set_enabled("v1", True); self.assertEqual(json.load(open(M.LOCAL))["models"], [])   # nothing left in the local file

    def test_wrong_role_and_unknown(self):
        errs = "\n".join(E.validate(graph([("a", "t.UsesModel", {"model": "w1"}), ("b", "t.UsesModel", {"model": "nope"})], [])))
        self.assertIn("is a writer, not a voice", errs); self.assertIn("no model 'nope'", errs)

    def test_entry_in_key(self):
        g = graph([("a", "t.UsesModel", {"model": "v1"})], [])
        r1 = run(g); self.assertEqual(r1["nodes"]["a"]["outputs"]["id"], "v1:say")
        self.assertEqual(run(g)["nodes"]["a"]["status"], "cached")
        M.save({"id": "v1", "role": "voice", "adapter": "macos-say", "model": "say", "label": "One", "settings": {"rate": 200}})
        self.assertEqual(run(g)["nodes"]["a"]["status"], "ok")      # a change to the entry runs the node again

    def test_save_checks(self):
        with self.assertRaises(ValueError): M.save({"id": "Bad Id", "role": "voice", "adapter": "claude-cli", "model": ""})
        M.save({"id": "mine", "role": "accent", "adapter": "hf-audio-classifier", "model": "x/y"}, "local")
        self.assertEqual(M.get("mine")["source"], "local"); M.remove("mine", "local"); self.assertIsNone(M.get("mine"))


class Packs(unittest.TestCase):
    def test_packs_load(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        reg = N.load_packs([os.path.join(root, "nodes")])
        self.assertEqual(N.LOAD_ERRORS, [])
        self.assertIn("academy.Workspace", reg); self.assertNotIn("academy.Step", reg)
        for g in os.listdir(os.path.join(root, "graphs")):
            errs = [e for e in E.validate(json.load(open(os.path.join(root, "graphs", g)))) if not e.endswith("has no link")]
            self.assertEqual(errs, [], g)   # a saved graph can be a draft: the page marks a missing link
        # the UI explains each node: a stage that it knows, and a text for each output
        for t, cls in reg.items():
            sp = cls.spec()
            self.assertIn(sp["stage"], ("start", "step", "check", "result", "note"), t)
            for o in sp["outputs"]: self.assertTrue(o["doc"], f"{t}.{o['name']} has no text in output_docs")


class Narration(unittest.TestCase):
    def test_captions_and_key(self):
        from playground import narrate as NR
        texts = NR.captions()
        self.assertGreater(len(texts), 50)
        self.assertEqual(len(texts), len(set(NR.key(t) for t in texts)))   # no 2 captions share a clip
        self.assertEqual(NR.key("abc"), "1a47e90b")                          # the same key as clipKey() in ui/learn.js
        self.assertIn("Qwen 3 TTS", NR.spoken("Qwen3-TTS can copy a voice clip."))

    def test_numbers_are_words(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nodes"))
        import voice
        self.assertEqual(voice.wer("It takes 13 minutes and 1 try", "it takes thirteen minutes and one try"), 0)


GOOD = '''from playground.node import Input, Node, Param


class Shout(Node):
    category = "core"
    title = "Shout"
    doc = "The text in capital letters."
    inputs = {"text": Input("TEXT")}
    outputs = {"text": "TEXT"}
    stage = "step"
    output_docs = {"text": "the text in capital letters"}

    def run(self, ctx, text):
        return {"text": text.upper()}
'''


class Builder(unittest.TestCase):
    def setUp(self):
        from playground import builder as B
        self.B, self.tmp = B, tempfile.mkdtemp()
        self.nodes, self.builds = os.path.join(self.tmp, "nodes"), os.path.join(self.tmp, "builds")
        os.makedirs(self.nodes); open(os.path.join(self.nodes, "old.py"), "w").write(GOOD.replace("Shout", "Old"))
        self._n, self._b, B.NODES, B.BUILDS = B.NODES, B.BUILDS, self.nodes, self.builds

    def tearDown(self):
        self.B.NODES, self.B.BUILDS = self._n, self._b
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        N.load_packs([os.path.join(root, "nodes")])

    def draft(self, code, file="shout.py", target=None):
        bid = "t-" + file[:-3]; os.makedirs(os.path.join(self.builds, bid))
        checks, nodes = self.B.static_check(file, code, target)
        b = {"id": bid, "status": "ready", "file": file, "target": target, "code": code, "checks": checks, "nodes": nodes, "kept": False}
        self.B._save(b); return b

    def test_parse_and_checks(self):
        s, f, c = self.B.parse("SUMMARY: It shouts.\nFILE: shout.py\n```python\n" + GOOD + "```")
        self.assertEqual((s, f), ("It shouts.", "shout.py")); self.assertEqual(c, GOOD)
        self.assertEqual(self.B.static_check("shout.py", GOOD), ([], [{"class": "Shout", "title": "Shout", "doc": "The text in capital letters.", "category": "core", "stage": "step", "outputs": {"text": "TEXT"}}]))
        errs, _ = self.B.static_check("Bad Name.py", GOOD.replace('    output_docs = {"text": "the text in capital letters"}\n', ""))
        self.assertTrue(any("file name" in e for e in errs)); self.assertTrue(any("output_docs" in e for e in errs))
        self.assertTrue(any("exists" in e for e in self.B.static_check("old.py", GOOD)[0]))   # a new node does not take a used name
        self.assertTrue(any("syntax" in e for e in self.B.static_check("x.py", "def (:")[0]))

    def test_keep_and_undo(self):
        b = self.draft(GOOD)
        k = self.B.keep(b["id"], [self.nodes])
        self.assertTrue(k["kept"]); self.assertEqual(k["types"], ["shout.Shout"]); self.assertIn("shout.Shout", N.REGISTRY)
        self.B.undo(b["id"], [self.nodes])
        self.assertFalse(os.path.exists(os.path.join(self.nodes, "shout.py"))); self.assertNotIn("shout.Shout", N.REGISTRY)

    def test_change_and_undo_puts_back(self):
        before = open(os.path.join(self.nodes, "old.py")).read()
        b = self.draft(before.replace("text.upper()", "text.upper() + '!'"), "old.py", target="old.py")
        self.assertTrue(self.B.keep(b["id"], [self.nodes])["kept"])
        self.B.undo(b["id"], [self.nodes])
        self.assertEqual(open(os.path.join(self.nodes, "old.py")).read(), before)

    def test_a_file_that_does_not_load_is_not_kept(self):
        b = self.draft(GOOD.replace("return {", "import no_such_module_x\n        return {").replace("from playground", "import no_such_module_y\nfrom playground"))
        k = self.B.keep(b["id"], [self.nodes])
        self.assertFalse(k["kept"]); self.assertTrue(k["load_errors"]); self.assertFalse(os.path.exists(os.path.join(self.nodes, "shout.py")))


class GifSearch(unittest.TestCase):
    def test_queries(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        g = N.load_packs([os.path.join(root, "nodes")]).get("gif_overlay.GifOverlay")
        mod = sys.modules[g.__module__] if g else None
        if not mod: self.skipTest("the pack gif_overlay is not here")
        self.assertEqual(mod.queries("anything", "  cats  "), ["cats"])
        q = mod.queries("The rocket launch sends the model into orbit.", "")
        self.assertEqual(q[0], "launch rocket model"); self.assertEqual(len(q), len(set(q)))


if __name__ == "__main__":
    unittest.main()
