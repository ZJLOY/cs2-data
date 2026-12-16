
"""Publish a complete collector generation into one of three release slots."""
import argparse
import gzip
import hashlib
import json
import os
import shutil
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
    manifest = {"schema": 1, "revision": revision, "run": run, "files": list(FILES),
                "components": {}}
    for config in ("config.json", "deal.json"):
        if (Path.cwd() / config).is_file():
            manifest.setdefault("config_sha256", {})[config] = digest(Path.cwd() / config)
    with ZipFile(destination, "w", ZIP_STORED) as archive:
        for name in FILES:
            path = folder / name
            reader = gzip.open if name.endswith(".gz") else open
            with reader(path, "rt", encoding="utf-8") as file:
                record = json.load(file)
            if not isinstance(record, dict) or not record:
                raise ValueError(f"Invalid collector asset: {name}")
            stamp_key = {"sales.json.gz": "updated", "cf_lots.json": "ts", "pat_db.json.gz": "ts",
                         "day_state.json": "day_started", "day_status.json": "updated"}[name]
            manifest["components"][name] = {"sha256": digest(path), "as_of": record.get(stamp_key)}
            archive.write(path, name)
        archive.writestr("manifest.json", json.dumps(manifest))
    with ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise ValueError("Invalid collector generation")


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def baseline(folder, requested=FILES, remote=None):
    """Restore unchanged parts from a single previously published generation."""
    remote = assets() if remote is None else remote
    available = [name for name in SLOTS if name in remote]
    with TemporaryDirectory() as work:
        work = Path(work)
        if available:
            latest = max(available, key=lambda name: remote[name]["updatedAt"])
            subprocess.run(["gh", "release", "download", "data", "-p", latest, "-D", str(work)], check=True)
            with ZipFile(work / latest) as archive:
                manifest = json.loads(archive.read("manifest.json"))
                if manifest.get("schema") != 1 or not set(FILES).issubset(manifest.get("files", ())):
                    raise ValueError("Invalid previous collector manifest")
                if archive.testzip() is not None:
                    raise ValueError("Invalid previous collector ZIP")
                for name in requested:
                    with archive.open(name) as src, (work / name).open("wb") as target:
                        shutil.copyfileobj(src, target)
                    expected = manifest.get("components", {}).get(name, {}).get("sha256")
                    if expected and digest(work / name) != expected:
                        raise ValueError(f"Invalid previous collector asset: {name}")
        else:
            for name in requested:
                subprocess.run(["gh", "release", "download", "data", "-p", name, "-D", str(work)], check=True)
        for name in requested:
            shutil.copyfile(work / name, folder / name)


def publish_generation(updated):
    remote = assets()
    with TemporaryDirectory() as work:
        folder = Path(work)
        missing = [name for name in FILES if name not in updated]
        if missing:
            baseline(folder, missing, remote)
        for name, path in updated.items():
            shutil.copyfile(path, folder / name)
        target = folder / select_slot(remote)
        package(folder, target, os.environ["GITHUB_SHA"], os.environ["GITHUB_RUN_ID"])
        subprocess.run(["gh", "release", "upload", "data", str(target), "--clobber"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "publish"))
    parser.add_argument("files", nargs="+", choices=FILES)
    args = parser.parse_args()
    if args.action == "prepare":
        baseline(Path.cwd(), args.files)
    else:
        updated = {name: Path(name) for name in args.files if Path(name).exists()}
        if not updated:
            raise ValueError("No current collector files")
        publish_generation(updated)


if __name__ == "__main__":
    main()
