import copy
import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import pc_merge as pc
import publication


def sample():
    return dict(zip(pc.FILES, [
        {"sales":{"X":[[10,5,.1,1,0]]},"fetched":{"X":100},"updated":100},
        {"db":{}}, {"ts":100,"lots":{"X":[[8]]}}, {"updated":"cloud"},
        {"day_started":100,"history_trial":[{"ts":15,"pairs":[]}],"window_trial":[], "cf_rot":9}]))


def batch():
    return {"version":1,"state":{"day_started":50,"cf_rot":2},
            "fetched":{"X":80},"sales":{"X":[[10,5,.1,1,0.5],[11,5,.1,1,0],[11,5,.1,1,0]]},
            "windows":{"X":42},"history_trial":[{"ts":15,"pairs":[]},{"ts":70,"pairs":[]}],
            "window_trial":[],"status":{"updated":"local"},"lots":{"ts":60,"lots":{}}}


class MergeTest(unittest.TestCase):
    def test_night_pack_merge_and_replay(self):
        files=sample()
        files.update({"items.json":{"ts":90}, "hunt.json":{"ts":110,"lots":[1]},
                      "status.json":{"night_started":90,"last_success_ts":95}})
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/"config.json").write_text('{"api_key":"do not send"}')
            (root/"status.json").write_text('{"night_started":100,"last_success_ts":103}')
            (root/"items.json").write_text('{"ts":101,"liquid":["X"]}')
            (root/"hunt.json").write_text('{"ts":102,"lots":[2]}')
            sales={"sales":{"X":[[10,5,.1,1,0],[11,6,.1,1,0]],"Y":[[5,3,.2,2,0]]},
                   "fetched":{"X":101,"Y":60}}
            (root/"sales.json.gz").write_bytes(gzip.compress(pc.encode(sales)))
            path=root/pc.pack(root,root)
            data=pc.read(path)
            self.assertNotIn(b"do not send",pc.encode(data))
            self.assertEqual(list(data["sales"]),["X"])
            self.assertEqual(pc.merge(files,data,120)[1],1)
            once=copy.deepcopy(files)
            self.assertEqual(pc.merge(files,data,125)[1],0)
            self.assertEqual(once,files)
            self.assertEqual(files["day_state.json"],sample()["day_state.json"])
            self.assertEqual(files["day_status.json"],sample()["day_status.json"])
            self.assertEqual(files["status.json"]["source"],"pc")
            self.assertEqual(files["items.json"]["ts"],101)
            self.assertEqual(files["hunt.json"]["lots"],[1])
            self.assertEqual(files["status.json"]["sales"],2)

    def test_overlap_and_repeat(self):
        files=sample()
        self.assertEqual(pc.merge(files,batch(),110)[1],1)
        once=copy.deepcopy(files)
        self.assertEqual(pc.merge(files,batch(),111)[1],0)
        self.assertEqual(once,files)
        self.assertEqual(files["sales.json.gz"]["fetched"]["X"],100)
        self.assertEqual(files["day_state.json"]["cf_rot"],9)
        self.assertEqual(len(files["day_state.json"]["history_trial"]),2)
        self.assertEqual(files["cf_lots.json"]["ts"],100)
        self.assertEqual(files["day_status.json"]["updated"],"cloud")

    def test_one_year_with_benchmark_history(self):
        files = sample()
        pc.merge(files, batch(), 396*86400)
        self.assertEqual(len(files["sales.json.gz"]["sales"]["X"]), 2)

    def test_newer_and_expiry(self):
        files=sample()
        data=batch()
        data["state"]["day_started"]=200
        data["lots"]["ts"]=230
        data["fetched"]["X"]=235
        pc.merge(files,data,398*86400)
        self.assertEqual(files["sales.json.gz"]["fetched"]["X"],235)
        self.assertEqual(len(files["sales.json.gz"]["sales"]["X"]),1)
        self.assertEqual(files["day_state.json"]["cf_rot"],2)
        self.assertEqual(files["cf_lots.json"]["ts"],230)

    def test_overflow(self):
        state={"history_trial":[{"ts":t} for t in range(1,31)]}
        for _ in range(2):
            pc.merge_rounds(state,"history_trial",[{"ts":0},{"ts":30}])
        self.assertEqual(len(state["history_trial"]),30)
        self.assertEqual(state["history_trial_extra"],[{"ts":30}])

    def test_pack_and_interrupted_sync(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            cloud=sample()
            offline=sample()
            offline["sales.json.gz"]["sales"]["X"].append([105,10,.5,2,0])
            offline["day_state.json"]["private"]="never send"
            for name,obj in offline.items():
                b=pc.encode(obj)
                (root/name).write_bytes(gzip.compress(b) if name.endswith('.gz') else b)
            name=pc.pack(root,root)
            self.assertNotIn(b"never send",gzip.decompress((root/name).read_bytes()))
            self.assertEqual(pc.read(root/name)["history_trial"],[])
            remote={k:None for k in [name,*pc.FILES]}
            def download(*args):
                k=args[3]
                if k!=name:
                    b=pc.encode(cloud[k])
                    (root/k).write_bytes(gzip.compress(b) if k.endswith(".gz") else b)
            def publish(path,old):
                cloud[path.name]=pc.read(path)
            def prepare(folder, files, remote):
                for k in files:
                    b=pc.encode(cloud[k])
                    (folder/k).write_bytes(gzip.compress(b) if k.endswith(".gz") else b)
            def publish_generation(updates):
                if fail:
                    raise OSError("network")
            with patch.object(pc,"assets",return_value=remote), patch.object(pc,"gh",side_effect=download), \
                 patch.object(publication,"baseline",side_effect=prepare), \
                 patch.object(publication,"publish_generation",side_effect=publish_generation), \
                 patch.object(pc,"publish",side_effect=publish) as upload, patch.object(pc.time,"time",return_value=120):
                fail=True
                with self.assertRaises(OSError):
                    pc.sync(root)
                self.assertNotIn("pc_imports",cloud["day_state.json"])
                fail=False
                pc.sync(root)
                self.assertEqual(len(cloud["sales.json.gz"]["sales"]["X"]),2)
                self.assertEqual(len(cloud["day_state.json"]["pc_imports"]),1)
                upload.reset_mock()
                pc.sync(root)
                upload.assert_not_called()
