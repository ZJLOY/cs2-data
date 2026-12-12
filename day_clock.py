"""Moscow daytime window and shared cooldown for cloud and local dispatches."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

MSK = timezone(timedelta(hours=3))
MIN_INTERVAL = 25 * 60


def daytime(now, cfg):
    day = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")[now.weekday()]
    start, stop = cfg["free_hours"][day]
    return start <= now.hour < stop


def due(now, cfg, state):
    return daytime(now, cfg) and now.timestamp() - state.get("day_started", 0) >= MIN_INTERVAL


if __name__ == "__main__":
    cfg = json.loads(Path("config.json").read_text(encoding="utf-8"))
    print("true" if daytime(datetime.now(MSK), cfg) else "false")
