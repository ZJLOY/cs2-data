"""
Один проход по лотам CSFloat для сделок: поиск по всему рынку, охота за редкими номерами и лоты ходовых предметов
и скинов с паттернами по очереди.

Общий файл: его запускает и закрытый анализатор (если свежих лотов от сборщика нет), и открытый дневной сборщик
ZJLOY/cs2-data (копия этого файла и sources.py; обновляется командой «python skins.py push»).
"""
import time

import sources
from float_rules import float_min_buy
from cf_trial import paired_targets, target_jobs

DEAL_ALL = {"Skinport", "Buff163", "CSFloat", "Market.CSGO", "Waxpeer", "DMarket", "CS.Money", "Lis-Skins"}


def pattern_base(name):
    """«StatTrak™ AWP | PAW (Field-Tested)» → «AWP | PAW»."""
    for pre in ("StatTrak™ ", "Souvenir "):
        if name.startswith(pre):
            name = name[len(pre):]
    return name.rsplit(" (", 1)[0] if name.endswith(")") else name


def cheapest_fn(cfg, sp_raw, mk_raw):
    """cheapest(название, кроме_площадки) — самая дешёвая копия на площадках из deal_markets (как в проверке сделок)."""
    off = DEAL_ALL - set(cfg.get("deal_markets") or DEAL_ALL)
    approx = set(cfg.get("approx_markets", ["CS.Money"]))
    g = lambda src, n, col: ((mk_raw.get(src) or {}).get(n) or {}).get(col)

    def cheapest(n, skip=None):
        c = [("Skinport", (sp_raw.get(n) or {}).get("min_price")), ("Buff163", g("buff163", n, "buff_ask")),
             ("CSFloat", g("csfloat", n, "float_ask")), ("Market.CSGO", g("marketcsgo", n, "mcsgo")),
             ("Waxpeer", g("waxpeer", n, "wax_min")), ("DMarket", g("dmarket", n, "dm_ask")),
             ("CS.Money", g("csmoney", n, "csmoney")), ("Lis-Skins", g("lisskins", n, "lis_min"))]
        c = [x for m, x in c if x and m not in off and m not in approx and m != skip]
        return min(c) if c else None
    return cheapest


def wanted_names(cfg, sp_raw):
    """Ходовые предметы по фильтрам (для сравнения по float и лотов CSFloat)."""
    flt = cfg["filters"]
    out = set()
    for n, r in sp_raw.items():
        if n.startswith("Souvenir "):
            continue
        p = r.get("m7") or r.get("min_price")
        if (r.get("v30") or 0) >= flt["min_volume_30d"] and p and float_min_buy(cfg) <= p <= flt["max_price"]:
            out.add(n)
    return out


def _turn(items, size, state, key):
    """Следующие size предметов по кругу, начиная с сохранённого места."""
    if not items or size <= 0:
        return [], 0
    start = int(state.get(key) or 0) % len(items)
    return (items[start:] + items[:start])[:size], start


def discount_pages(cfg, jobs, *, rapid_index=None, turn=0):
    """Reuse recent slots only. Keep page one, target rotation and pattern budgets."""
    limit = min(2, int((cfg.get("csfloat_scan") or {}).get("highest_discount", 0) or 0))
    if limit <= 0:
        return jobs
    # Give half the previous HD allocation back to the recent feed.
    if rapid_index is not None and rapid_index % 2:
        return jobs
    categories = (1 + ((rapid_index // 2 if rapid_index is not None else turn) % 2),)
    result = list(jobs)
    recent = [i for i, job in enumerate(jobs) if isinstance(job, dict)
              and job.get("sort_by") == "most_recent" and job.get("pages", 1) == 1]
    for i, category in zip(recent[1:], categories):
        result[i] = dict(jobs[i], sort_by="highest_discount", tag="highest_discount",
                         category=category, max_float=.99999999, resume=True)
    return result


def run(cfg, key, wanted, pat_names, pat_db, cbase, v30, rate, state, log=print, max_requests=None, reserve=10,
        *, history=None, asks=None, fast=None):
    """
    Проход по лотам CSFloat. state — словарь с местами в очередях (cf_rot, cf_prot, cf_hunt) и номерами скинов
    (cf_idx: {скин: [def_index, paint_index]}); функция его обновляет.
    Возвращает (лоты {название: [(цена, float, номер, наклейки, id, ссылка)]}, info как у sources.csfloat_lots).
    """
    n_cf = int(cfg.get("csfloat_lots_items", 70) or 0)
    wanted = {n for n in wanted if not n.startswith("Souvenir ")}
    pat_names = {n for n in pat_names if not n.startswith("Souvenir ")}
    by_vol = lambda n: -(v30.get(n) or 0)
    ranked = sorted((n for n in wanted if cbase(n)), key=by_vol)
    n_core = min(n_cf, int(cfg.get("csfloat_lots_core", 20)))
    core, rest = ranked[:n_core], ranked[n_core:]
    chunk, c_start = _turn(rest, n_cf - n_core, state, "cf_rot")
    liq = [] if cfg.get("csfloat_liquid_search") else core + chunk
    p_budget = (cfg.get("patterns_max_usd") or (cfg.get("patterns_max_price_rub") or 10 ** 9) / rate)
    p_all = sorted((n for n in pat_names if n not in liq and cbase(n) and cbase(n) <= p_budget), key=by_vol)
    pn, p_start = _turn(p_all, int(cfg.get("csfloat_lots_pattern_items", 30)), state, "cf_prot")
    # Поиск минимального float выключен вместе с экспериментом.
    both = ("lowest_price", "lowest_float") if cfg.get("csfloat_rot_low_float") else ("lowest_price",)
    rot_sorts = both if cfg.get("csfloat_rot_low_float", False) else ("lowest_price",)
    # при нехватке лимита последние в очереди не успевают: скины с паттернами идут раньше обычных по очереди
    item_jobs = ([(n, s) for n in core for s in both] + [(n, "lowest_price") for n in pn]
                 + [(n, s) for n in chunk for s in rot_sorts])
    # поиск по всему рынку: свежие лоты, «лучшие сделки» и «наибольшие скидки» по оценке CSFloat, самый низкий float
    lo_c = int(float(cfg.get("csfloat_scan_min_usd", 1)) * 100)
    hi_c = int(float(cfg.get("csfloat_scan_max_usd") or cfg["filters"].get("max_price", 60)) * 100)
    scan = dict(cfg.get("csfloat_scan", {"most_recent": 2, "best_deal": 3, "highest_discount": 2, "lowest_float": 2}))
    liquid = cfg.get("csfloat_liquid_search", False)
    count = 0 if liquid else min(max(0, int(cfg.get("csfloat_target_pages", 0))), max(0, scan.get("best_deal", 0) - 1))
    offset = int(state.get("cf_target_rot") or 0)
    runs = state.get("window_trial")
    paired = runs is not None and len(runs) < 30 and count == 2
    if paired:
        targets = paired_targets(cfg, wanted, pat_db, history or {}, asks or {}, int(time.time()), len(runs))
    else:
        targets = target_jobs(cfg, wanted, pat_db, history or {}, asks or {}, int(time.time()), count, offset) if count else []
    scan["best_deal"] = scan.get("best_deal", 0) - len(targets)
    scan_jobs = [{"sort_by": s, "min_price": lo_c, "max_price": hi_c, "pages": n, "tag": s} for s, n in scan.items() if n]
    # охота за номерами: один запрос на скин сразу по его редким номерам (пачками по csfloat_hunt_chunk)
    cf_idx = state.setdefault("cf_idx", {})
    max_tier = int(cfg.get("csfloat_hunt_max_tier", 2))
    hunt = cfg.get("_hunt_catalog", pat_db)
    hunt_bases = [b for b in hunt if b in cf_idx]
    hb, h_start = _turn(hunt_bases, int(cfg.get("csfloat_hunt_skins", 15)), state, "cf_hunt")
    hunt_jobs, ch = [], int(cfg.get("csfloat_hunt_chunk", 40))
    for b in hb:
        seeds = sorted({s for g in hunt[b] if int(g.get("tier") or 1) <= max_tier for s in g["seeds"]})
        limits = hunt[b][0].get("limits", {})
        seeds.sort(key=lambda seed: -limits.get(seed, 0))
        for i in range(0, len(seeds), ch):
            hunt_jobs.append({"def_index": cf_idx[b][0], "paint_index": cf_idx[b][1],
                              "paint_seed": ",".join(map(str, seeds[i:i + ch])),
                              "sort_by": "lowest_price", "max_price": min(int(p_budget * 100), max(limits.get(s, int(p_budget * 100)) for s in seeds[i:i+ch])), "tag": "hunt"})
    # Старый порядок сохранён для конфигураций без целевого поиска.
    first = [j for j in scan_jobs if j["sort_by"] == "most_recent"]
    control = [j for j in scan_jobs if j["sort_by"] == "best_deal"]
    if liquid:
        from cf_trial import liquid_plan
        # The first 13 ordinary slots precede the reserved pattern searches.
        budget = max_requests if max_requests is not None else 86
        hunt_at = min(13,budget)
        size = max(hunt_at,budget-len(hunt_jobs)-len(pn))
        phase = int(state.get("cf_scan_phase") or 0)
        plan = liquid_plan(cfg,wanted,pat_db,history or {},asks or {},int(time.time()),size,offset,phase,fast=fast)
        turn = int(state.get("discount_turn",0))
        plan = discount_pages(cfg, plan, turn=turn)
        state["discount_turn"] = turn+1
        targets = [job for job in plan if job["tag"] in ("float_target_price","float_target_wide")]
        jobs = plan[:hunt_at]+hunt_jobs+[(n,"lowest_price") for n in pn]+plan[hunt_at:]
        core,chunk = [],[]
        log(f"CSFloat: целевых {len(targets)} из {size}, охота {len(hunt_jobs)}, паттерны {len(pn)}")
    else:
        hunt_at = len(targets) + sum(j["pages"] for j in first+control)
        jobs = (targets + control if paired else targets[:1] + control + targets[1:]) + first + hunt_jobs
        jobs += [j for j in scan_jobs if j not in first and j not in control] + item_jobs
        log(f"CSFloat: поиск по рынку ({sum(j['pages'] for j in scan_jobs)} стр.), охота за номерами — {len(hunt_jobs)} запросов "
            f"(скины с {h_start + 1}-го из {len(hunt_bases)}), лоты по {len(core)} самым ходовым, {len(chunk)} ходовым по очереди "
            f"(с {c_start + 1}-го из {len(rest)}) и {len(pn)} с паттернами (с {p_start + 1}-го из {len(p_all)})...")
    if fast and liquid:
        # Start with a fresh page even if the target rotation starts at T.
        first_index = next((i for i,j in enumerate(jobs)
                      if isinstance(j,dict) and j.get("tag")=="most_recent"),0)
        if first_index:
            jobs.insert(0,jobs.pop(first_index))
        import fast_scan
        slot=fast_scan.recent_slot(jobs)
        if getattr(fast,"refresh",False) and slot is not None and slot>=hunt_at:
            jobs.pop(slot)
    c_all, info = sources.csfloat_lots(jobs, key, reserve=reserve, log=log, max_requests=max_requests, **({"fast":fast} if fast else {}))
    if liquid:
        methods = ("float_target_price","most_recent")
        if fast:
            methods += ("float_target_wide",)
            info["fast_scan"] = fast.summary(info)
        if any(j["tag"] == "highest_discount" for j in plan):
            methods += ("highest_discount",)
        actual = {m:sum(p["method"]==m for p in info.get("pages_audit",())) for m in methods}
        state["cf_scan_phase"] = (phase+sum(actual.values()))%20
        found = {m:len({lid for p in info.get("pages_audit",()) if p["method"]==m for lid in p["ids"]})
                 for m in methods}
        info["liquid_scan"] = dict(unique_lots=found, planned={m:sum(j["tag"]==m for j in plan) for m in methods},
                                   actual=actual)
        log(f"CSFloat liquid scan {info['liquid_scan']}")
    if paired and targets:
        info["window_jobs"] = targets
    if targets:
        trial = info.get("trial", {})
        state["cf_target_rot"] = offset + (actual["float_target_price"]+actual.get("float_target_wide",0) if liquid else trial.get("float_target", {}).get("requests", 0))
        log("Целевой поиск / Best Deal: " + ", ".join(
            f"{arm}: {value['requests']} запросов, {len(value['lots'])} лотов" for arm, value in trial.items()))
    done = info.get("done") or set()
    # Именные запросы идут после охоты. Достигнутый последний этап
    # и выполненные запросы по паттернам разрешают дневное расширение.
    info["pattern_phase_complete"] = (bool(core or pn) and all(n in done for n in core + pn)
                                      and not info.get("pattern_hunt_failed", False))
    for n, di in (info.get("idx") or {}).items():
        cf_idx[pattern_base(n)] = list(di)
    if hunt_bases and info["requests"] >= hunt_at + len(hunt_jobs):
        state["cf_hunt"] = (h_start + len(hb)) % len(hunt_bases)
    # очередь сдвигаем на столько предметов, сколько успели проверить (при нехватке лимита — продолжим с них же)
    if rest and not liquid:
        state["cf_rot"] = (c_start + sum(n in done for n in chunk)) % len(rest)
    if p_all:
        state["cf_prot"] = (p_start + sum(n in done for n in pn)) % len(p_all)
    tags = info.get("tags") or {}
    log(f"  лотов: {sum(len(v) for v in c_all.values())} ({info['requests']} запросов, осталось {info['left']}); "
        f"поиск по рынку {sum(1 for t in tags.values() if t != 'hunt')}, охота {sum(1 for t in tags.values() if t == 'hunt')}; "
        f"проверено предметов {len(done)}")
    return c_all, info
