"""Moscow daytime window and shared cooldown for cloud and local dispatches."""
from datetime import datetime, timedelta, timezone
import json
import sys
from pathlib import Path

MSK = timezone(timedelta(hours=3))
MIN_INTERVAL = 25 * 60


def daytime(now, cfg):
    day = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[now.weekday()]
    start, stop = cfg["free_hours"][day]
    return start <= now.hour < stop


def due(now, cfg, state):
    return daytime(now, cfg) and now.timestamp() - state.get("day_started", 0) >= MIN_INTERVAL


def night_allowed(now, cfg):
    """Не в свободные часы владельца и не ближе guard_minutes к началу основного сбора (у него тот же лимит CSFloat)."""
    day = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][now.weekday()]
    a, b = cfg["free_hours"][day]
    if a <= now.hour < b:
        return False, f"свободные часы ({day} {a}–{b} МСК)"
    for t in cfg["main_runs"].get(day, []):
        h, m = map(int, t.split(":"))
        start = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if timedelta(0) <= start - now < timedelta(minutes=cfg["guard_minutes"]):
            return False, f"скоро основной сбор ({t} МСК)"
    return True, ""


def night_due(now, cfg, previous, backup=False):
    if not night_allowed(now, cfg)[0]:
        return False
    started = previous.get("night_started")
    if started is None:
        started = datetime.strptime(previous["updated"], "%Y-%m-%d %H:%M МСК").replace(tzinfo=MSK).timestamp()
    # Do not retry a quota-limited pass every half hour.
    if now.timestamp() - started < 55 * 60:
        return False
    return not backup or now.timestamp() - previous.get("last_success_ts", started) >= cfg["backup_after_minutes"] * 60


def route(now, cfg):
    if daytime(now, cfg):
        return "day"
    return "harvest" if night_allowed(now, cfg)[0] else "skip"


if __name__ == "__main__":
    cfg = json.loads(Path("config.json").read_text(encoding="utf-8"))
    now = datetime.now(MSK)
    if "--status" in sys.argv:
        previous = json.loads(Path("previous-status.json").read_text(encoding="utf-8"))
        print("run" if night_due(now, cfg, previous) else "skip")
    else:
        print(route(now, cfg))
