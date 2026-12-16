import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
from shutil import copyfile

import publication


class PublicationTest(unittest.TestCase):
    def test_selects_missing_slot_before_replacing_oldest(self):
        a,b,c = publication.SLOTS
        remote = {a: {"updatedAt": "2026-12-16T10:00:00Z"}, c: {"updatedAt": "2026-12-16T11:00:00Z"}}
        self.assertEqual(b, publication.select_slot(remote))
        remote[b] = {"updatedAt": "2026-12-16T12:00:00Z"}
        self.assertEqual(a, publication.select_slot(remote))

    def test_package_each_expected_file(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            for name in publication.FILES:
                writer = gzip.open if name.endswith(".gz") else open
                with writer(folder/name, "wt", encoding="utf-8") as file:
                    json.dump({"marker": name}, file)
            bundle = folder / publication.SLOTS[0]
            publication.package(folder, bundle, "commit", "run")
            with ZipFile(bundle) as archive:
                self.assertIsNone(archive.testzip())
                manifest = json.loads(archive.read("manifest.json"))
                self.assertEqual(manifest["revision"], "commit")
                self.assertEqual(set(archive.namelist()), set(publication.FILES) | {"manifest.json"})
                self.assertEqual(manifest["components"]["sales.json.gz"]["sha256"],
                                 publication.digest(folder / "sales.json.gz"))

    def test_partial_run_uses_only_the_previous_generation_for_other_assets(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            for name in publication.FILES:
                writer = gzip.open if name.endswith(".gz") else open
                with writer(root / name, "wt", encoding="utf-8") as file:
                    json.dump({"updated": 100, "ts": 100}, file)
            slot = publication.SLOTS[0]
            publication.package(root, root / slot, "previous", "1")
            with gzip.open(root / "sales.json.gz", "wt", encoding="utf-8") as file:
                json.dump({"updated": 200}, file)
            (root / "cf_lots.json").write_text('{"ts":999}', encoding="utf-8")
            def gh(command, **_):
                if command[2] == "download":
                    self.assertEqual(command[5], slot)
                    copyfile(root / slot, Path(command[7]) / slot)
                else:
                    with ZipFile(command[4]) as archive:
                        manifest = json.loads(archive.read("manifest.json"))
                        self.assertEqual(manifest["components"]["sales.json.gz"]["as_of"], 200)
                        self.assertEqual(manifest["components"]["cf_lots.json"]["as_of"], 100)
                        self.assertEqual(json.loads(archive.read("cf_lots.json"))["ts"], 100)
            remote = {slot: {"updatedAt": "2026-12-16T10:00:00Z"}}
            with patch.object(publication, "assets", return_value=remote), \
                 patch.object(publication.subprocess, "run", side_effect=gh) as calls, \
                 patch.dict(publication.os.environ, GITHUB_SHA="current", GITHUB_RUN_ID="2"):
                publication.publish_generation({"sales.json.gz": root / "sales.json.gz"})
            self.assertEqual(calls.call_count, 2)
