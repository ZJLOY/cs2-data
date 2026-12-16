"""Merge immutable PC batches under the same Actions lock as day and harvest."""
import gzip
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

FILES = ("sales.json.gz", "pat_db.json.gz", "cf_lots.json", "day_status.json", "day_state.json")
NIGHT = ("items.json", "hunt.json", "status.json")
BATCH = re.compile(r"pc-([0-9a-f]{64})\.json\.gz")
TRIALS = ("history_trial", "window_trial")
CURSORS = ("cf_hunt", "cf_rot", "cf_prot", "cf_target_rot", "cf_bonus_rot", "cf_pattern_bonus_rot", "day_started",
           "external_history_latest")


def read(path):
    with (gzip.open if path.suffix == ".gz" else open)(path, "rt", encoding="utf8") as f:
        return json.load(f)


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


def pack(folder, outbox):
    """Only collector output, never PC config, API keys, portfolio or logs."""
    night = (folder / "status.json").exists() and not (folder / "day_state.json").exists()
    status = read(folder / ("status.json" if night else "day_status.json"))
    state = {} if night else read(folder / "day_state.json")
    started = status["night_started"] if night else state["day_started"]
    archive = read(folder / "sales.json.gz")
    touched = {n: ts for n, ts in archive["fetched"].items() if ts >= started}
    payload = {"version": 1, "state": {k: state[k] for k in CURSORS if k in state},
               "status": status,
               "fetched": touched, "sales": {n: archive["sales"].get(n, []) for n in touched},
               "windows": {n: archive.get("history_windows", {}).get(n, 0) for n in touched},
               "idx": archive.get("idx", {}), "cf_idx": state.get("cf_idx", {})}
    payload["sale_journal"] = {}
    for n,j in archive.get("sale_journal",{}).items():
        checks = [c for c in j["checks"] if c["received"]>=started]
        if checks:
            payload["sale_journal"][n] = dict(checks=checks,events={k:v for k,v in j["events"].items() if v[2]>=started})
    if night:
        payload["night"] = {name: read(folder / name) for name in NIGHT[:-1] if (folder / name).exists()}
    for key in TRIALS:
        payload[key] = [r for r in state.get(key, []) if r["ts"] >= started]
    if (folder / "cf_lots.json").exists():
        payload["lots"] = read(folder / "cf_lots.json")
    if (folder / "pat_db.json.gz").exists():
        patterns = read(folder / "pat_db.json.gz")
        if patterns.get("ts", 0) >= started:
            payload["patterns"] = patterns
    raw = encode(payload)
    name = "pc-" + hashlib.sha256(raw).hexdigest() + ".json.gz"
    outbox.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=outbox, delete=False) as f:
        f.write(gzip.compress(raw, compresslevel=4, mtime=0))
    Path(f.name).replace(outbox / name)
    return name


def merge_rounds(state, key, incoming):
    # A matched round is indivisible. A replay has the same timestamp and observations.
    all_rows = state.get(key, []) + state.get(key+"_extra", []) + incoming
    unique = {encode(r): r for r in all_rows}
    ordered = sorted(unique.values(), key=lambda r: (r["ts"], encode(r)))
    state[key] = ordered[:30]
    if len(ordered) > 30:
        state[key+"_extra"] = ordered[30:]


def merge(files, data, now, keep_days=397):
    from day import window_summary
    import forky
    if data["version"] != 1:
        raise ValueError("Unsupported PC batch")
    archive, patterns, lots, status, state = (files[name] for name in FILES)
    incoming = data["state"]
    newer = "night" not in data and incoming["day_started"] > state.get("day_started", 0)
    changed = set()
    added = 0
    for n,j in data.get("sale_journal",{}).items():
        target = archive.setdefault("sale_journal",{}).setdefault(n,dict(checks=[],events={}))
        for key,row in j["events"].items():
            old = target["events"].get(key)
            if not old or (bool(row[1]),-row[2])>(bool(old[1]),-old[2]):
                target["events"][key]=row
                changed.add(FILES[0])
        known = {encode(c) for c in target["checks"]}
        for check in j["checks"]:
            if encode(check) not in known:
                target["checks"].append(check)
                changed.add(FILES[0])
    for name, ts in data["fetched"].items():
        existing = archive["sales"].get(name, [])
        seen = {tuple(r[:4]) for r in existing}
        rows = []
        for row in data["sales"][name]:
            identity = tuple(row[:4])
            if row[0] >= now - keep_days * 86400 and identity not in seen:
                rows.append(row)
                seen.add(identity)
        if rows:
            archive["sales"][name] = sorted(existing + rows, key=lambda r:r[0])
            added += len(rows)
            changed.add(FILES[0])
        if ts > archive["fetched"].get(name, 0):
            archive["fetched"][name] = ts
            archive.setdefault("history_windows", {})[name] = data["windows"][name]
            if archive.get("retry_after", {}).get(name, 0) <= ts:
                archive.get("retry_after", {}).pop(name, None)
            changed.add(FILES[0])
    for dest, key, field in ((archive, "idx", FILES[0]), (state, "cf_idx", FILES[-1])):
        for name, value in data.get(key, {}).items():
            if name not in dest.setdefault(key, {}):
                dest[key][name] = value
                changed.add(field)
    if FILES[0] in changed:
        archive["updated"] = max(now, archive.get("updated", 0)+1)
    if data.get("patterns", {}).get("ts", 0) > patterns.get("ts", 0):
        patterns = files[FILES[1]] = data["patterns"]
        changed.add(FILES[1])
    merged = forky.merge(patterns.get("db", {}), archive["sales"])
    if merged != patterns.get("db"):
        patterns["db"] = merged
        changed.add(FILES[1])
    if "night" in data:
        for name, value in data["night"].items():
            if name in NIGHT[:-1] and value["ts"] > files.get(name, {}).get("ts", 0):
                files[name] = value
                changed.add(name)
        previous = files["status.json"]
        from datetime import datetime
        from day_clock import MSK
        old = previous.get("night_started") or datetime.strptime(
            previous["updated"], "%Y-%m-%d %H:%M МСК").replace(tzinfo=MSK).timestamp()
        if data["status"]["night_started"] > old:
            files["status.json"] = dict(data["status"], source="pc",
                last_success_ts=max(previous.get("last_success_ts", 0), data["status"]["last_success_ts"]),
                items=len(archive["sales"]), sales=sum(map(len, archive["sales"].values())))
            changed.add("status.json")
        return changed, added
    if newer:
        state.update({k: incoming[k] for k in CURSORS if k in incoming})
        status = files[FILES[3]] = data["status"]
        changed.update(FILES[3:])
    for key in TRIALS:
        if data.get(key):
            merge_rounds(state, key, data[key])
            changed.add(FILES[-1])
    if data.get("lots", {}).get("ts", 0) > lots["ts"]:
        lots = files[FILES[2]] = data["lots"]
        changed.add(FILES[2])
    if any(data.get(k) for k in TRIALS) or newer or FILES[2] in changed:
        summary = window_summary(state.get("window_trial", []))
        history = state.get("history_trial", [])
        if lots.get("window_trial") != summary:
            lots["window_trial"] = summary
            changed.add(FILES[2])
        counts = dict(window_trial=summary, history_trial_rounds=len(history),
                      history_trial_pairs=sum(len(r["pairs"]) for r in history))
        if any(status.get(k) != v for k,v in counts.items()):
            status.update(counts)
            changed.add(FILES[3])
    return changed, added


def gh(*args):
    return subprocess.check_output(["gh", "release", *args], text=True)


def assets():
    return {a["name"]: a for a in json.loads(gh("view","data","--json","assets"))["assets"]}


def rename(asset, name):
    subprocess.run(["gh","api","-X","PATCH",asset["apiUrl"],"-f","name="+name],
                   check=True, stdout=subprocess.DEVNULL)


def publish(path, old):
    name = path.name
    stage = path.with_name("pending-" + name)
    import shutil
    shutil.copyfile(path, stage)
    gh("upload","data",str(stage),"--clobber")
    remote = assets()
    staged = remote[stage.name]
    if (remote[name]["id"] != old["id"] or staged["size"] != stage.stat().st_size
            or staged["state"].lower() != "uploaded"):
        raise ValueError("Asset changed or incomplete upload")
    if staged.get("digest") and staged["digest"] != "sha256:"+hashlib.sha256(stage.read_bytes()).hexdigest():
        raise ValueError("Upload checksum mismatch")
    backup = "previous-" + name
    if backup in remote:
        gh("delete-asset","data",backup,"--yes")
    rename(old, backup)
    try:
        rename(staged, name)
    except Exception:
        if name not in assets():
            rename(old, name)
        raise


def recover(files):
    names = assets()
    for name in files:
        if name not in names and "previous-"+name in names:
            rename(names["previous-"+name], name)
            names = assets()
    return names


def sync(root):
    from publication import baseline, publish_generation
    names = recover(FILES + NIGHT)
    batches = sorted(n for n in names if BATCH.fullmatch(n))
    if not batches:
        return
    def fetch(name):
        gh("download","data","-p",name,"-D",str(root))
        return read(root / name)
    baseline(root, (FILES[-1],), names)
    state = read(root / FILES[-1])
    receipts = state.setdefault("pc_imports", {})
    pending = [n for n in batches if BATCH.fullmatch(n)[1] not in receipts]
    if not pending:
        return
    baseline(root, FILES[:-1], names)
    files = {name: read(root / name) for name in FILES[:-1]}
    files[FILES[-1]] = state
    changed = {FILES[-1]}
    now = int(time.time())
    for name in pending:
        digest = BATCH.fullmatch(name)[1]
        data = fetch(name)
        if hashlib.sha256(encode(data)).hexdigest() != digest:
            raise ValueError("PC batch checksum mismatch")
        if "night" in data and "status.json" not in files:
            files.update({k:fetch(k) for k in NIGHT if k in names})
        touched, added = merge(files, data, now, read(Path("config.json"))["keep_days"])
        changed.update(touched)
        started = data["status"]["night_started"] if "night" in data else data["state"]["day_started"]
        receipts[digest] = {"ts": now, "sales": added, "started": started,
                            "collector": "night" if "night" in data else "day"}
        print(f"{name}: +{added} sales, history={len(state['history_trial'])}, windows={len(state['window_trial'])}")
    if "status.json" in changed:
        files["status.json"].update(items=len(files["sales.json.gz"]["sales"]),
                                    sales=sum(map(len, files["sales.json.gz"]["sales"].values())))
    ordered = [name for name in FILES[:-1] + NIGHT + FILES[-1:] if name in changed]
    for name in ordered:
        path = root / name
        raw = json.dumps(files[name], ensure_ascii=False, separators=(",", ":")).encode()
        path.write_bytes(gzip.compress(raw, compresslevel=4) if name.endswith(".gz") else raw)
    publish_generation({name: root / name for name in FILES if name in changed})
    for name in ordered:
        path = root / name
        if name in names:
            publish(path, names[name])
        else:
            gh("upload","data",str(path))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        sync(Path(tmp))
