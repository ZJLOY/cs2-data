
"""Publish a complete collector generation into one of three release slots."""
import gzip
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile

from pc_merge import assets

FILES = ("sales.json.gz", "cf_lots.json", "pat_db.json.gz", "day_state.json", "day_status.json")
SLOTS = tuple(f"collector-generation-{i}.zip" for i in range(3))


def select_slot(remote):
    return min(SLOTS, key=lambda name: remote.get(name, {}).get("updatedAt", ""))


def package(folder, destination, revision, run):
    manifest = {"schema": 1, "revision": revision, "run": run, "files": list(FILES)}
    with ZipFile(destination, "w", ZIP_STORED) as archive:
        for name in FILES:
            path = folder / name
            reader = gzip.open if name.endswith(".gz") else open
            with reader(path, "rt", encoding="utf-8") as file:
                record = json.load(file)
            if not isinstance(record, dict) or not record:
                raise ValueError(f"Invalid collector asset: {name}")
            archive.write(path, name)
        archive.writestr("manifest.json", json.dumps(manifest))
    with ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise ValueError("Invalid collector generation")


def main():
    import os
    remote = assets()
    with TemporaryDirectory() as work:
        folder = Path(work)
        for name in FILES:
            subprocess.run(["gh", "release", "download", "data", "-p", name, "-D", work], check=True)
        target = folder / select_slot(remote)
        package(folder, target, os.environ["GITHUB_SHA"], os.environ["GITHUB_RUN_ID"])
        subprocess.run(["gh", "release", "upload", "data", str(target), "--clobber"], check=True)


if __name__ == "__main__":
    main()
