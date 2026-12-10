"""Pair priority and ordinary history requests within the existing request budget."""

TRIAL_ROUNDS = 30
PAIRS_PER_ROUND = 8
HISTORY_SECONDS = 14 * 86400


def recent_sales(data, name, now):
    return [row for row in data["sales"].get(name, ()) if now - HISTORY_SECONDS <= row[0] <= now]


def prepare_history_trial(trial, patterns, priority, queue, lots, data, now):
    if len(trial) >= TRIAL_ROUNDS:
        return [], {}
    retry = data.get("retry_after", {})
    excluded = set(patterns) | set(priority)
    control = [name for name in queue if name not in excluded and retry.get(name, 0) <= now]
    target = [name for name in priority if retry.get(name, 0) <= now]
    pairs = list(zip(target[:PAIRS_PER_ROUND], control[:PAIRS_PER_ROUND]))
    before = {name: recent_sales(data, name, now) for pair in pairs for name in pair if name in lots}
    return pairs, before


def record_history_trial(trial, pairs, before, lots, data, attempted, now):
    def snapshot(name):
        candidates = [list(row[:3]) + [str(row[4])] for row in lots.get(name, ())
                      if row[1] is not None]
        updated = data["fetched"].get(name, 0) >= now
        after = recent_sales(data, name, now) if candidates and updated else before.get(name, [])
        return {"name": name, "lots": candidates, "before": before.get(name, []), "after": after,
                "updated": updated}

    completed = [[snapshot(priority), snapshot(control)] for priority, control in pairs
                 if priority in attempted and control in attempted]
    if completed:
        trial.append({"ts": now, "control_filter": "wear", "pairs": completed})
        print(f"Тест очереди истории: {len(completed)} пар запросов, {len(trial)} из {TRIAL_ROUNDS} проходов")
