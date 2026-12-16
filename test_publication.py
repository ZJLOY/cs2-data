import gzip
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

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
                self.assertEqual(json.loads(archive.read("manifest.json"))["revision"], "commit")
                self.assertEqual(set(archive.namelist()), set(publication.FILES) | {"manifest.json"})
