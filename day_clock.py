"""Cloud cadence, paced API budgets and legacy local backup windows."""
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
    return (cfg.get("continuous") or daytime(now, cfg)) and now.timestamp() - state.get("day_started", 0) >= MIN_INTERVAL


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
    if not cfg.get("continuous") and not night_allowed(now, cfg)[0]:
        return False
    started = previous.get("night_started")
    if started is None:
        started = datetime.strptime(previous["updated"], "%Y-%m-%d %H:%M МСК").replace(tzinfo=MSK).timestamp()
    # Do not retry a quota-limited pass every half hour.
    if now.timestamp() - started < 55 * 60:
        return False
    return not backup or now.timestamp() - previous.get("last_success_ts", started) >= cfg["backup_after_minutes"] * 60


def route(now, cfg):
    if cfg.get("continuous") or daytime(now, cfg):
        return "day"
    return "harvest" if night_allowed(now, cfg)[0] else "skip"


def listing_result(info, state):
    limited = bool(info.get("rate_limited"))
    skip = "" if info.get("requests") else ("rate_limit" if limited else "no_response")
    # Keep a wider margin after contention, release gradually on clean passes.
    margin = max(0, min(30, int(state.get("listing_margin", 0))))
    if limited:
        margin = min(30, margin + 10)
    elif not skip:
        margin = max(0, margin - 2)
    state["listing_margin"] = margin
    return dict(listing_limited=limited, listing_skip=skip, listing_margin=margin)


class Quota:
    """Hold back the next pass's share until reset. Anchor to the first response,
    not to each declining balance. Later responses may only tighten this pass.
    """
    def __init__(self, floor, *, auxiliary=False, reserve_fn=None):
        self.reserve_fn = reserve_fn
        self.base = floor
        self.auxiliary = auxiliary
        self.floor = floor
        self.first = self.reset = self.limit = None
        self.used = 0

    def observe(self, remaining, reset, now):
        self.used += 1
        if remaining is None:
            self.limit = self.used
            return
        if self.first is None:
            self.first = remaining
        try:
            self.reset = int(reset)
        except (TypeError, ValueError):
            self.reset = 0
        seconds = self.reset - int(now)
        # Re-evaluate the horizon when the server reports a different reset.
        periods = (seconds + 1799)//1800 if 0 < seconds <= 86400 else 2
        self.divisor = max(periods, 4 if self.auxiliary else 1)
        if self.reserve_fn:
            self.base = self.reserve_fn(self.reset, now)
        # Reconstruct the balance excluding other clients' consumption.
        # A concurrent drop reduces our share, without treating it as our own calls.
        total = remaining + self.used
        allowance = max(1, (total - self.base) // self.divisor)
        self.limit = max(self.used, min(self.limit or allowance, allowance))
        self.floor = max(self.base, total - self.limit)

    def __call__(self, reset, now):
        return self.floor

    def exhausted(self):
        return self.limit is not None and self.used >= self.limit

    def summary(self):
        return dict(first=self.first, reset=self.reset, floor=self.floor,
                    limit=self.limit, requests=self.used)


if __name__ == "__main__":
    cfg = json.loads(Path("config.json").read_text(encoding="utf-8"))
    now = datetime.now(MSK)
    if "--status" in sys.argv:
        previous = json.loads(Path("previous-status.json").read_text(encoding="utf-8"))
        print("run" if night_due(now, cfg, previous) else "skip")
    else:
        print(route(now, cfg))
