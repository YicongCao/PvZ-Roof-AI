import copy
import csv
import http.client
import json
import statistics
import subprocess
import sys
import threading
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import experiment
import lead
import native
import policy
import replay
import serve


def load(name):
    return json.loads((ROOT / name).read_text())


def at(run, t):
    return next(f for f in run["frames"] if f["t"] == t)


def setUpModule():
    native.build()


class Telemetry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load("examples/paired.json")
        cls.pair = replay.capture(cls.spec)

    def test_reset_repeatability(self):
        first = self.pair["runs"][0]
        repeat = replay.capture(self.spec)
        self.assertEqual(replay.encode(self.pair), replay.encode(repeat))
        r1, _, r2 = replay.measure([(1, 1500, 10, first["actions"]),
                                    (2, 2743, 10, []), (1, 1500, 10, first["actions"])])
        self.assertEqual(r1, r2)

    def test_lead_model_reproduces_holdout_metrics(self):
        with tempfile.TemporaryDirectory() as folder:
            model=lead.train(ROOT/"benchmarks/lead-samples.csv", Path(folder)/"test.json")
            self.assertEqual(model,load("benchmarks/lead.json"))
            self.assertEqual((model["fit"],model["test"]),(8788,3037))
            self.assertLess(model["mae"]["model"],model["mae"]["slow_only"])
            pogo=lead.train(ROOT/"benchmarks/pogo-samples.csv", Path(folder)/"pogo.json",
                            ROOT/"benchmarks/lead.json")
            self.assertEqual(pogo, load("benchmarks/pogo.json"))
            self.assertEqual((pogo["fit"],pogo["test"]),(330,224))
            self.assertLess(pogo["mae"]["model"],pogo["mae"]["original"])

    def test_same_world_until_first_choice(self):
        a, b, hold = self.pair["runs"]
        self.assertEqual([(r["ticks"], r["result"]) for r in [a,b,hold]],
                         [(3981, "lost"), (2495, "lost"), (2495, "lost")])
        self.assertEqual(at(a, 1290), at(b, 1290))
        self.assertEqual(at(b, 1540), at(hold, 1540))
        self.assertEqual(at(a, 1300)["sun"]+150, at(b, 1300)["sun"])
        self.assertEqual(at(b, 1550)["sun"]+150, at(hold, 1550)["sun"])
        self.assertEqual([len(at(r,1650)["enemies"]) for r in (a,b,hold)], [29,25,50])
        self.assertEqual([at(r,1650)["cd"][0] for r in (a,b,hold)], [4650,4900,0])
        self.assertEqual(len(at(a, 0)["plants"]), 26)
        self.assertEqual(at(a, 0)["sun"], 150)

    def test_receipts_and_cooldown(self):
        wall, _ = replay.capture(load("examples/multistep.json"))["runs"]
        receipts = [e for e in wall["events"] if e["kind"] in ("plant","reject")]
        self.assertEqual([e["kind"] for e in receipts], ["plant","plant","reject","reject"])
        self.assertEqual([e["args"][3] for e in receipts], [1,1,0,0])
        self.assertEqual([e["args"][4] for e in receipts], [25,50,0,0])
        self.assertEqual(receipts[2]["args"][-1], 2980)
        self.assertTrue(all(any(f["t"] == e["t"] for f in wall["frames"]) for e in wall["events"]))

    def test_exact_events_stop_and_ignored(self):
        early, late = replay.measure([(0, 1329, 20, [[1313,0,2,6]]),
                                      (1, 12000, 10, [[7000,0,2,6]])])
        self.assertEqual(early["result"],"cutoff")
        self.assertEqual(early["frames"][-1]["t"],1329)
        self.assertIsNotNone(at(early,1313))
        self.assertEqual(late["ignored"],1)
        self.assertEqual(late["result"],"lost")
        self.assertFalse(any(e["kind"] in ("plant","reject") for e in late["events"]))

    def test_header_and_plan_validation(self):
        for edit in [{"seed":False},{"seed":4294967296},{"seed":-1},{"limit":12001},
                     {"stride":4},{"policies":[]},{"policies":self.spec["policies"]*2}]:
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                replay.check_plan({**self.spec, **edit})
        for invalid in [[[1,10,0,0]],[[1,0,5,2]],[[1,0,4,9]],[[0,0,-1,0]],
                        [[1,0,0,0],[1,0,0,1]],[[12000,0,0,0]],[[3.5,0,0,0]]]:
            plan=copy.deepcopy(self.spec)
            plan["policies"][0]["actions"]=invalid
            with self.subTest(actions=invalid), self.assertRaises(ValueError):
                replay.check_plan(plan)
        for raw in ["oops","1 99 10 1 5 0 2 9","1 12000 0 -2","4294967296 10 0 0"]:
            proc=subprocess.run([native.PROGRAM],input=raw,text=True,capture_output=True)
            self.assertNotEqual(proc.returncode,0)

    def test_selected_plan_and_holdout(self):
        plans=load("benchmarks/selected-plan.json")
        self.assertEqual(plans["seed"],experiment.TEST.start)
        self.assertFalse(set(experiment.FIT) & set(experiment.TEST))
        self.assertFalse((set(experiment.FIT)|set(experiment.TEST)) & (set(policy.FIT)|set(policy.TEST)))
        with (ROOT/"benchmarks/paired-results.csv").open() as file:
            rows = list(csv.DictReader(file))
        self.assertEqual(len(rows),2176)
        self.assertEqual(len({(r["seed"],r["tick"]) for r in rows}),2176)
        self.assertEqual({r["result"] for r in rows},{"lost"})
        scores=load("benchmarks/experiment.json")
        for entry in scores["test"]:
            subset=[r for r in rows if r["split"]=="test" and int(r["tick"])==entry["tick"]]
            self.assertEqual({int(r["seed"]) for r in subset},set(experiment.TEST))
            self.assertEqual(sum(r["action"]=="reject" for r in subset),entry["reject"])
            self.assertEqual(round(statistics.mean(int(r["survived"])/100 for r in subset),4),
                             entry["mean"])

    def test_tree_uses_observed_prefix_and_frozen_model(self):
        a,b,c=policy.demo(417)["runs"]
        self.assertFalse(set(policy.FIT) & set(policy.TEST))
        self.assertEqual([r["ticks"] for r in (a,b,c)],[4038,4046,3496])
        self.assertEqual(at(a,900),at(b,900))
        inputs=policy.features(at(a,900))
        self.assertNotIn("seed",inputs)
        leaf,path=policy.predict(load("benchmarks/policy-tree.json")["tree"],inputs)
        self.assertEqual(leaf,1150)
        self.assertEqual(a["actions"],[[leaf,0,2,6]])
        self.assertEqual(a["decision"],dict(t=900,path=path))
        self.assertRaises(ValueError, policy.features, at(a,910))
        with (ROOT/"benchmarks/policy-test.csv").open() as f:
            records=list(csv.DictReader(f))
        scores=load("benchmarks/policy-results.json")
        series={}
        for name in ["tree","fixed","hold"]:
            rows=[r for r in records if r["policy"]==name]
            self.assertEqual([int(r["seed"]) for r in rows],list(policy.TEST))
            series[name]=[int(r["survived"]) for r in rows]
            self.assertEqual(round(statistics.mean(series[name])/100,4),scores["seconds"][name])
        self.assertEqual(policy.paired(series["tree"],series["fixed"]),scores["treeVsFixed"])
        self.assertEqual(policy.paired(series["tree"],series["hold"]),scores["treeVsHold"])


class LocalService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http=serve.make_server()
        cls.worker=threading.Thread(target=cls.http.serve_forever,daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.worker.join()
        cls.http.server_close()

    def fetch(self,path="/api/paired",body=b'{"seed":417,"ticks":[1300,1550]}',**headers):
        host,port=self.http.server_address
        c=http.client.HTTPConnection(host,port,timeout=15)
        h={"Origin":f"http://{host}:{port}", "Content-Type":"application/json", **headers}
        try:
            c.request("GET" if body is None else "POST",path,body,h)
            r=c.getresponse()
            return r.status,r.read()
        finally:
            c.close()

    def test_serves_only_local_html(self):
        self.assertEqual(self.http.server_address[0],"127.0.0.1")
        status,doc=self.fetch("/",None)
        self.assertEqual(status,200)
        self.assertIn(b'data-local="true"',doc)
        self.assertNotIn(b'data-local="true"',serve.ENTRY.read_bytes())
        self.assertEqual(self.fetch("/.git/config",None)[0],404)
        self.assertEqual(self.fetch("/",None,Host="untrusted.invalid")[0],403)

    def test_limits(self):
        self.assertEqual(self.fetch(Origin="https://elsewhere.invalid")[0],403)
        self.assertEqual(self.fetch(**{"Content-Type":"text/plain"})[0],415)
        self.assertEqual(self.fetch(body=b" "*513)[0],413)
        for data in [b"{",b"null",b'{"seed":true,"ticks":[0,1]}',b'{"seed":42,"ticks":[0,12000]}',
                     b'{"seed":1,"ticks":[1,2],"path":"unwanted"}']:
            self.assertEqual(self.fetch(body=data)[0],400)

    def test_local_pair(self):
        code,blob=self.fetch()
        self.assertEqual(code,200)
        pack=json.loads(blob)
        self.assertEqual(pack["seed"],417)
        self.assertEqual([r["id"] for r in pack["runs"]],["at-0","at-1","hold","tree"])
        self.assertEqual(pack["runs"][-1],policy.demo(417)["runs"][0])

    def test_single_byte_ranges(self):
        self.assertEqual(serve.byte_range("bytes=0-1",340),(0,1))
        self.assertEqual(serve.byte_range("bytes=-31",340),(309,339))
        self.assertEqual(serve.byte_range("bytes=325-",340),(325,339))
        self.assertEqual(serve.byte_range("bytes=203-600",340),(203,339))
        self.assertEqual(serve.byte_range(None,340),(0,339))
        for value in ["bytes=0-1,8-12","bytes=350-","bytes=-0","bytes=9-3","bytes=-","bytes=xx"]:
            with self.assertRaises(ValueError):
                serve.byte_range(value,340)

    def test_film_only_when_configured(self):
        self.assertEqual(self.fetch("/match.mp4",None)[0],404)
        with tempfile.TemporaryDirectory() as folder:
            movie=Path(folder)/"example.mp4"
            movie.write_bytes(bytes(range(40)))
            self.http.film=movie
            try:
                self.assertEqual(self.fetch("/match.mp4",None,Range="bytes=2-4"),(206,b"\2\3\4"))
                self.assertEqual(self.fetch("/match.mp4",None,Range="bytes=60-")[0],416)
                self.assertEqual(self.fetch("/match.mp4",None,**{"Sec-Fetch-Site":"cross-site"})[0],403)
                self.assertIn(b'data-film="true"',self.fetch("/",None)[1])
            finally:
                self.http.film=None


if __name__=="__main__":
    unittest.main()
