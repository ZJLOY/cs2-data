"""
Круглосуточный сборщик передаёт анализатору лоты, историю и каталог паттернов.

  • cf_lots.json   — лоты CSFloat для сделок: поиск по всему рынку, охота за редкими номерами, ходовые предметы
                     и скины с паттернами по очереди (тот же поиск, что в анализаторе — общий файл cfround.py);
  • sales.json.gz  — история продаж CSFloat: приоритет наименований с активными лотами и быстро меняющейся историей;
  • pat_db.json.gz — цены редких паттернов (cs2pattern-prices.com), раз в pattern_refresh_days дней.

Настройки поиска (deal.json) — копия нужных настроек анализатора, её обновляет команда «python skins.py push».
Свои настройки — в config.json (ключи day_*). Время — по Москве.
"""
import gzip
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from collections import Counter, defaultdict
from statistics import median, median_low

import float_rules as rules
from itertools import zip_longest

import day_clock
import cfround
import cf_trial
from cf_trial import has_wear, history_lot_scores
import forky
import harvest
import sources
from harvest import CFG, KEY, MSK
from history_trial import recent_sales

EXTERNAL_HISTORY_LIMIT = 10
LISTING_RESERVE = 10


def pc_reserve(reset, now):
    """Keep up to six listing calls per ten-minute PC pass, plus the safety floor."""
    try:
        seconds = int(reset) - int(now)
    except (TypeError, ValueError):
        seconds = 3600
    if not 0 < seconds <= 3600:
        seconds = 3600
    return LISTING_RESERVE + 6 * ((seconds + 599) // 600)


def load(path, default):
    try:
        if path.endswith(".gz"):
            return json.load(gzip.open(path, "rt", encoding="utf-8"))
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save(path, obj):
    if path.endswith(".gz"):
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    else:
        json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))


def pattern_base(name):
    return rules.pattern_base(name)


def pattern_priority_scores(name, offers, groups, history, now, deal):
    """Rank one-sale seeds using the ordinary price before the sale, without confirming a deal."""
    wear = name.rsplit(" (", 1)[-1].rstrip(")")
    code = {"Factory New": "FN", "Minimal Wear": "MW", "Field-Tested": "FT",
            "Well-Worn": "WW", "Battle-Scarred": "BS"}.get(wear)
    if not code:
        return
    kind = "st" if "StatTrak™ " in name else "normal"
    window = rules.float_window(name)
    start = now - deal.get("pattern_sales_days", 365) * 86400
    by_seed = defaultdict(dict)
    counts = Counter(seed for _, _, seed in offers)
    catalog_only = {seed for group in groups if group.get("source") == "forky" for seed in group["seeds"]}
    for group in groups:
        for sale in group.get("sales", []):
            if len(sale) < 6 or sale[0] not in counts or tuple(sale[1:3]) != (code, kind) or sale[5] is None:
                continue
            stamp = int(datetime.fromisoformat(sale[4]).replace(tzinfo=timezone.utc).timestamp())
            if start <= stamp <= now:
                key = (stamp, round(sale[5], 7), round(sale[3], 2))
                identity = str(sale[6]) if len(sale) > 6 else ""
                by_seed[sale[0]].setdefault(key, set()).add(identity)
    history = [r for r in history if len(r) < 5 or (r[4] or 0) <= .3 * r[1]]
    ordinary = rules.plain_sale_rows(name, history, {rules.pattern_base(name): groups})
    exact = defaultdict(set)
    for ts, price, fl, seed, *_ in history:
        if seed in counts and seed not in catalog_only and fl is not None and start <= ts <= now:
            key = (ts // 86400 * 86400, round(fl, 7), round(price, 2))
            by_seed[seed].setdefault(key, set()).add(str(ts))
            exact[seed,key].add(ts)
    net = cf_trial.csfloat_net_factor(deal)
    for seed, events in by_seed.items():
        evidence = []
        for (day, fl, price), ids in events.items():
            copies = max(1, sum(len(i) >= 15 for i in ids), sum(len(i) == 10 for i in ids))
            times = sorted(exact[seed,(day,fl,price)]) if deal.get("_audit_exact") else []
            for cutoff in times + [day]*max(0,copies-len(times)):
                prices = [r[1] for r in ordinary if cutoff - 30 * 86400 <= r[0] < cutoff
                          and r[2] is not None and abs(r[2] - fl) <= window and r[1] > 0]
                if len(prices) >= 3:
                    evidence.append((cutoff, fl, price, price / median(prices)))
        for buy, value, number in offers:
            if number != seed:
                continue
            nearby = [e for e in evidence if abs(e[1] - value) <= window]
            if len(nearby) < 2:
                nearby = [e for e in evidence if abs(e[1] - value) <= 2 * window]
            if len(nearby) != 1:
                continue
            day, _, price, ratio = nearby[0]
            profit = price * net - buy
            if ratio > 1 + deal.get("pattern_plain_margin", .15) and profit > 0:
                yield (profit >= max(deal.get("pattern_min_profit_usd", 1),
                                     buy * deal.get("pattern_min_profit", .25)),
                       day >= now - deal.get("pattern_recent_days", 60) * 86400,
                       profit, ratio, day, counts[seed], -buy)


def priority_sales(lis_lots, cf_lots, pat_db, fetched, now, every, budget, limit=25, *,
                   mc_lots=None, history=None, deal=None, evidence=None):
    offers = defaultdict(list)
    seeds = {base: {int(seed) for group in groups for seed in group["seeds"]} for base, groups in pat_db.items()}
    for market in (lis_lots, cf_lots, mc_lots or {}):
        for name, rows in market.items():
            eligible = seeds.get(rules.pattern_base(name))
            if not eligible or name.startswith("Souvenir ") or now - fetched.get(name, 0) < min(3600,every):
                continue
            for price, fl, seed, *_ in rows:
                if fl is not None and str(seed).isdigit() and int(seed) in eligible and 0 < price <= budget:
                    caps = (deal or {}).get("_pattern_caps")
                    if caps is not None and price*100 > caps.get(name,{}).get(int(seed),0)+1e-8:
                        continue
                    offers[name].append((price, fl, int(seed)))

    def rank(name):
        scores = pattern_priority_scores(name, offers[name], pat_db[rules.pattern_base(name)],
                                         (history or {}).get(name, ()), now, deal or {})
        best = max(scores, default=())
        if evidence is not None and best:
            evidence[name]=best
        caps = (deal or {}).get("_pattern_caps", {}).get(name, {})
        upside = max((caps[s]/100-p for p,_,s in offers[name] if s in caps), default=0)
        return (bool(best), best, upside, -fetched.get(name, 0), -min(row[0] for row in offers[name]), name)

    ranked = sorted((rank(n) for n in offers),reverse=True)
    # Reserve only a few early checks for a profitable seed missing one sale.
    due = [r[-1] for r in ranked if now-fetched.get(r[-1],0)>=every]
    early = [r[-1] for r in ranked if r[0] and r[1][0] and r[1][1]
             and now-fetched.get(r[-1],0)<every][:min(5,limit)]
    return (early+due)[:limit]


def request_value(name, matches):
    """Sum up to three positive, non-overlapping checks per history response."""
    chosen=[]
    for score,row in sorted(matches,key=lambda item:item[0][3]*(1+item[0][0]),reverse=True):
        if score[3]<=0:continue
        f=row[1]
        width=rules.float_deal_window(name,f,scale=2)
        if not width or any(abs(f-x)<=width+w for x,w,_ in chosen):continue
        chosen.append((f,width,score[3]*(1+score[0])))
        if len(chosen)==3:break
    return sum(v for _,_,v in chosen)


def positive_checks(active):
    positive={n:[(score,row) for score,row in items if score[3]>0] for n,items in active.items()}
    return {n:items for n,items in positive.items() if items}


def external_history(deal, books, market, data, seeds, pattern_first, now, every, *, checks=None):
    """Select one CSFloat request per title using comparable offers from both marketplaces."""
    offers = {}
    for source, catalog in books.items():
        for name, rows in catalog.items():
            if has_wear(name) and name not in pattern_first:
                offers.setdefault(name, []).extend((*row[:5], source) for row in rows if row[4] is not None)
    rare = {name: seeds[rules.pattern_base(name)] for name in offers if rules.pattern_base(name) in seeds}
    queue_rules = {**deal, "float_confirm_min_usd": deal.get("external_float_confirm_min_usd",
                                                      deal.get("float_confirm_min_usd", 3))}
    ranked = history_lot_scores(queue_rules, offers, offers.keys(), market, data["sales"], data["fetched"],
                               now, every, near_first=True, rare_seeds=rare)
    names = sorted(ranked, key=lambda name: (request_value(name,ranked[name]),ranked[name][0][0]), reverse=True)
    if checks is not None:
        checks.update({n:ranked[n] for n in names[:EXTERNAL_HISTORY_LIMIT]})
    return {name: {"offers": [[price, fl, seed, str(lot_id), source]
                              for _, (price, fl, seed, _, lot_id, source) in ranked[name]],
                   "priority": ranked[name][0][0],
                  "before": recent_sales(data, name, now)} for name in names[:EXTERNAL_HISTORY_LIMIT]}


def rank_appraisals(active, predictions, deal):
    """Cap the profit component only, preserving evidence depth and all candidates."""
    net = cf_trial.csfloat_net_factor(deal)
    changed = 0
    for matches in active.values():
        for i, (score, row) in enumerate(matches):
            predicted = predictions.get(str(row[4])) if len(row) > 4 else None
            if predicted and predicted > 0:
                supported = predicted * net - row[0]
                if supported < score[3]:
                    matches[i] = ((*score[:3], supported, *score[4:]), row)
                    changed += 1
        matches.sort(key=lambda pair: pair[0], reverse=True)
    return changed


def reserve_external(due, external, checks, sales, catalog, now, retry, deal, limit=2, *, baseline=None):
    """Reserve the first and sixth eligible calls, retaining the old order for comparison."""
    ranked = []
    for name in external:
        if retry.get(name, 0) > now:
            continue
        offers = checks.get(name, ())
        if not offers:
            continue
        plain = rules.latest_float_copies(rules.plain_sale_rows(name, [
            r[:4] for r in sales.get(name, ()) if now-90*86400 <= r[0] < now and r[1]>0
            and r[2] is not None and str(r[3]).isdigit()
            and (len(r)<5 or (r[4] or 0)<=.3*r[1])], catalog))
        copies = {(round(f,8), int(seed)) for _,_,f,seed in plain}
        if len(copies)<cf_trial.MIN_COPIES:
            continue
        best = None
        for score,row in offers:
            if score[3]<=0 or score[-1]=="unstable" or not str(row[2]).isdigit():
                continue
            own = round(row[1],8),int(row[2])
            if len(copies)-int(own in copies)<cf_trial.MIN_COPIES:
                continue
            radius = (rules.float_deal_window(name,row[1],scale=2) or 0)/2
            weekly = {}
            for ts,price,f,seed in plain:
                if ts>=now-7*86400 and abs(f-row[1])<=radius and (round(f,8),int(seed))!=own:
                    weekly[ts] = min(price,weekly.get(ts,price))
            if len(weekly) == cf_trial.WEEK_BATCHES-1:
                margin = rules.float_deal_profit(min(weekly.values()),row[0],1-cf_trial.csfloat_net_factor(deal),deal)
                if margin is not None:
                    best = max(best or 0,margin)
        if best:
            ranked.append((-best,name))
    selected = [n for _,n in sorted(ranked)[:limit]]
    if baseline is not None:
        baseline.extend(n for n in dict.fromkeys(selected+due)
                        if not n.startswith("Souvenir ") and retry.get(n,0)<=now)
    # Fall back to the best pending external offers, respecting retry and freshness.
    fallback = []
    for name in external:
        if name in selected or retry.get(name,0)>now or name.startswith("Souvenir "): continue
        # A large estimated spread with zero analogues should not outrank a nearly
        # complete sample. Use the existing value order to break equal evidence.
        evidence = [(score[0],bool(score[1]),score[4]) for score,row in checks.get(name,())
                    if len(row)>5 and score[3]>0 and score[-1]!="unstable"]
        if evidence:
            fallback.append((max(evidence),name))
    fallback.sort(key=lambda pair:pair[0],reverse=True)
    selected.extend(name for _,name in fallback[:max(0,limit-len(selected))])
    order = [n for n in dict.fromkeys(due) if n not in selected]
    # The second offer can only consume a sixth call if the live quota allows it.
    if len(selected)==2 and len(order)>=4:
        order.insert(4,selected[1])
        return selected[:1]+order, selected
    return selected+order, selected


def insert_external_history(due, external, patterns, active=None, *, values=None):
    """Fill ordinary history slots first without moving the rare-pattern slots."""
    scores = {name: sample.get("priority", ()) for name, sample in external.items()}
    for name, matches in (active or {}).items():
        scores[name] = max(scores.get(name, ()), matches[0][0])
    candidates = sorted(scores, key=lambda n: ((values or {}).get(n,0),scores[n]), reverse=True)
    ordinary = iter(dict.fromkeys([*candidates, *(name for name in due if name not in patterns)]))
    return [name if name in patterns else next(ordinary) for name in due] + list(ordinary)


def bonus_listing_budget(info, history_left, history_pending, baseline, history_reserve, deadline, reserve=LISTING_RESERVE):
    if info["requests"] < baseline:
        return 0, "основной проход не достиг лимита"
    if not info.get("pattern_phase_complete"):
        return 0, "проверка лотов с паттернами не завершена"
    if history_pending:
        return 0, f"в очереди истории остались {history_pending} наименований"
    if history_left is None or info["left"] is None:
        return 0, "остаток квоты неизвестен"
    if time.time() >= deadline:
        return 0, "исчерпано время прохода"
    amount = min(history_left - history_reserve, info["left"] - reserve)
    if amount <= 0:
        return 0, "остаток достиг резерва"
    return amount, "есть остаток сверх обоих резервов"


def surplus(info, history_left, pending, baseline, history, listings, deadline):
    if listings.exhausted():
        return 0, "исчерпана доля текущего прохода"
    # Spend the listing share independently only with clearly distinct reset windows.
    if (history.reset and listings.reset and history_left is not None
            and min(history.reset,listings.reset)>time.time()
            and abs(history.reset-listings.reset)>60):
        if info["requests"] < baseline or not info.get("pattern_phase_complete"):
            return 0, "не завершён основной поиск"
        if info["left"] is None or time.time() >= deadline:
            return 0, "нет остатка или времени"
        return max(0,info["left"]-listings.floor), "отдельные окна лотов и истории"
    return bonus_listing_budget(info,history_left,pending,baseline,history.floor,deadline,listings.floor)


def expand_listings(key, lots, info, wanted, patterns, v30, state, budget, deadline, reserve=LISTING_RESERVE):
    """Use surplus listing requests for unscanned pattern titles only."""
    eligible = sorted((n for n in patterns - lots.keys() - info["done"]
                       if has_wear(n) and not n.startswith("Souvenir ")),
                      key=lambda name: (-(v30.get(name) or 0), name))
    names, start = cfround._turn(eligible, budget, state, "cf_pattern_bonus_rot")
    if not names:
        return 0, 0
    bonus, result = sources.csfloat_lots([(name, "lowest_price") for name in names], key,
                                         reserve=reserve, max_requests=budget,
                                         deadline=deadline, require_quota=True)
    state["cf_pattern_bonus_rot"] = (start + result["attempted"]) % len(eligible)
    lots.update(bonus)
    info.setdefault("pages_audit", []).extend(dict(page,method="bonus_pattern")
                                             for page in result.get("pages_audit", ()))
    info.setdefault("created", {}).update(result.get("created", {}))
    info["done"].update(result["done"])
    for field in ("idx", "pred", "tags", "details"):
        info[field].update(result[field])
    if result["attempted"]:
        info["left"], info["reset"] = result["left"], result["reset"] or info["reset"]
    return result["attempted"], result["requests"]


def record_window_trial(runs, info, lots, sales, patterns, deal, now):
    jobs = info.get("window_jobs", [])
    trial = info.get("trial", {})
    if len(runs) >= 30 or len(jobs) != 2 or any(trial.get(j["tag"], {}).get("requests") != 1 for j in jobs):
        return
    name = jobs[0]["market_hash_name"]
    rows = [r[:4] for r in sales.get(name, ()) if now - 14 * 86400 <= r[0] <= now
            and r[2] is not None and (len(r) < 5 or (r[4] or 0) <= .3 * r[1])]
    def sample(rows):
        plain = rules.plain_sale_rows(name, rows, patterns)
        usual = median(r[1] for r in plain) if len(plain) >= 3 else None
        return rules.latest_float_copies(rules.plain_sale_rows(name, plain, patterns, usual))

    recent = sample(rows)
    week = sample([r for r in rows if now - r[0] <= 7 * 86400])
    cfg = {**deal, "float_confirm_min_usd": deal.get("external_float_confirm_min_usd", 2)}
    fee = 1 - cf_trial.csfloat_net_factor(cfg)
    minimum = deal.get("float_deal_min_sales", 3)
    run = {"ts": now, "name": name}
    for job in jobs:
        tag = job["tag"]
        ids = set(trial[tag]["lots"])
        result = {"query": job, "lots": sorted(ids), "priced": [], "confirmed": {}}
        for price, fl, seed, _, lid, *_ in lots.get(name, ()):
            if str(lid) not in ids or fl is None:
                continue
            width = rules.float_deal_window(name, fl, scale=deal.get("float_deal_width_scale", 2))
            if not width:
                continue
            fresh = [(r[2], r[1]) for r in week if abs(r[2]-fl) <= width]
            close = [p for v, p in fresh if abs(v-fl) <= width/2]
            if not close:
                continue
            quote = rules.estimate_float_price(fresh, fl, width, minimum)
            if quote:
                sell = quote.conservative
            else:
                nearby = [(r[2], r[1]) for r in recent if abs(r[2]-fl) <= width]
                quote = rules.estimate_float_price(nearby, fl, width, minimum)
                if not quote:
                    continue
                sell = rules.float_fallback_price(quote, median_low(close))
            result["priced"].append(str(lid))
            profit = rules.float_deal_profit(sell, price, fee, cfg)
            if profit is not None:
                result["confirmed"][str(lid)] = round(profit, 2)
        run[tag] = result
    runs.append(run)
    print(f"Тест диапазонов Float: {len(runs)}/30, {name}")


def window_summary(runs):
    summary = {"rounds": len(runs)}
    for arm in ("float_target", "float_adaptive"):
        summary[arm] = {field: len({lid for run in runs for lid in run[arm][field]})
                        for field in ("lots", "priced", "confirmed")}
    return summary


def refresh_front(deal, lots, info, quota, limit, deadline, fast):
    """Revisit page one after collecting history, without redating old books."""
    if not fast or info.get("rate_limited") or info.get("left") is None or not info["requests"]:
        return
    if (quota.exhausted() or info["left"]<=quota.floor or time.time()+5>=deadline
            or info["attempted"]>=limit):
        return
    if any(e.get("status")!="retry" for e in info.get("request_errors",())):
        return
    jobs=[dict(sort_by="most_recent",tag="most_recent",min_price=int(deal.get("csfloat_scan_min_usd",1)*100),
               max_price=int((deal.get("csfloat_scan_max_usd") or deal["filters"]["max_price"])*100))]
    fresh,extra = sources.csfloat_lots(jobs,KEY,reserve=quota,require_quota=True,
                                        max_requests=1,deadline=deadline,fast=fast)
    info["attempted"]+=extra["attempted"]
    info["requests"]+=extra["requests"]
    if extra.get("rate_limited"):
        info["rate_limited"]=True
    if extra["attempted"]:
        info["left"]=extra.get("left")
        info["reset"]=extra.get("reset") or info.get("reset")
    info.setdefault("request_errors",[]).extend(extra.get("request_errors",()))
    for page in extra.get("pages_audit",()):
        page["refresh"]=True
        info.setdefault("pages_audit",[]).append(page)
        scan=info["liquid_scan"]
        scan["actual"]["most_recent"]+=1
        scan["unique_lots"]["most_recent"]=len({i for p in info["pages_audit"] if p["method"]=="most_recent" for i in p["ids"]})
    for name,offers in fresh.items():
        by_id={row[4]:row for row in lots.get(name,())}
        by_id.update({row[4]:row for row in offers})
        lots[name]=sorted(by_id.values(),key=lambda r:r[0])
    for key in ("idx","pred","details","created"):
        info.setdefault(key,{}).update(extra.get(key,{}))
    for lid,tag in extra["tags"].items():
        info["tags"].setdefault(lid,tag)


def keep_scan(state,info,lots,deal,fast):
    # One compact archive per run. Keeps cloud measurements through PC downtime.
    import base64
    now=int(time.time())
    state["discount_seen"]=fast.seen
    info["fast_scan"]=fast.summary(info)
    print("Fast scan",info["fast_scan"])
    pages=[p for p in info.get("pages_audit",()) if p["method"] in
           ("most_recent","highest_discount","float_target_price","float_target_wide","fast_verify")]
    ids={i for p in pages for i in p["ids"]}
    names={r[4]:n for n,rows in lots.items() if rules.float_window(n) and "Doppler" not in n
           and not n.startswith("Souvenir ") for r in rows if r[4] in ids and r[1] is not None
           and str(r[2]).isdigit() and rules.float_min_buy(deal)<=r[0]<=deal["filters"]["max_price"]}
    data=dict(pages=pages,names=names,errors=info.get("request_errors",()),summary=info["fast_scan"])
    blob=base64.b64encode(gzip.compress(json.dumps(data,separators=(",",":")).encode(),compresslevel=3)).decode()
    state["fast_pages"]=[row for row in state.get("fast_pages",[]) if now-row[0]<30*3600]+[[now,blob]]


def main():
    now = datetime.now(MSK)
    state = load("day_state.json", None)
    if not isinstance(state, dict):
        sys.exit("Missing or invalid day_state.json")
    if "--force" not in sys.argv and not day_clock.due(now, CFG, state):
        print("Skipped: cooldown or legacy window")
        return
    state["day_started"] = int(now.timestamp())
    if not KEY:
        sys.exit("Нет ключа CSFLOAT_API_KEY")
    deal = load("deal.json", None)
    if not deal:
        sys.exit("Нет deal.json (его отправляет «python skins.py push»)")
    pat = load("pat_db.json.gz", {})
    t0 = time.time()

    # цены площадок — чтобы выбрать предметы так же, как анализатор
    mk, _, errors = sources.csgotrader()
    for e in errors:
        print("  не удалось:", e)
    try:
        mk["marketcsgo"] = sources.market_csgo()
    except Exception as e:
        print("  Market.CSGO: не удалось:", str(e)[:100])
    data = harvest.load_sales()
    sp = sources.market_snapshot(mk.get("marketcsgo", {}), data.get("sales", {}))
    sp = {n: row for n, row in sp.items() if not n.startswith("Souvenir ")}
    lis_lots, mc_lots = {}, {}
    markets = deal.get("deal_markets") or ["Lis-Skins"]
    bases = set(pat.get("db") or {}) | set(forky.CATALOG)
    catalog = sp.keys() | data["sales"].keys() | (mk.get("csfloat") or {}).keys()
    lis_names = {name for name in catalog if pattern_base(name) in bases and not name.startswith("Souvenir ")}
    external_names = {name for name, row in sp.items() if has_wear(name) and (row.get("m7") or row.get("m30"))}
    with ThreadPoolExecutor(max_workers=2) as exports:
        lis_job = (exports.submit(sources.lisskins, lis_names | external_names, lambda _: False)
                   if "Lis-Skins" in markets else None)
        mc_job = (exports.submit(sources.mcsgo_lots, external_names | lis_names, lambda _: False,
                                 min_transfer=int(deal.get("mcsgo_min_transfer", 70)))
                  if "Market.CSGO" in markets and deal.get("mcsgo_lots", True) else None)
        try:
            if lis_job:
                result = lis_job.result()
                mk["lisskins"], lis_lots = result[:2]
                del result
        except Exception as e:
            print("  Lis-Skins: не удалось:", str(e)[:100])
        try:
            if mc_job:
                mc_lots = mc_job.result()[0]
        except Exception as e:
            print("  Market.CSGO: не удалось прочитать лоты:", str(e)[:100])
    del lis_job, mc_job
    try:
        rate = sources.cbr_usd()[0]
    except Exception:
        rate = deal.get("usd_rub_fallback", 80.0)
    rate *= 1 + deal.get("rub_markup", 0.021)
    print(f"Цены площадок: каталог {len(sp)}, " + ", ".join(f"{k} {len(v)}" for k, v in mk.items())
          + f" — за {time.time() - t0:.0f} с")

    # цены редких паттернов — раз в pattern_refresh_days дней (или когда поменялся бюджет)
    budget_key = (f"usd:{deal.get('patterns_max_usd')}|v3" if deal.get("patterns_max_usd") else f"{deal.get('patterns_max_price_rub')}|v2")
    if (not pat.get("db") or pat.get("budget") != budget_key
            or time.time() - pat.get("ts", 0) > deal.get("pattern_refresh_days", 3) * 86400):
        t = time.time()
        budget = (deal.get("patterns_max_usd") or (deal.get("patterns_max_price_rub") or 10 ** 9) / rate)
        cheap = {}
        for n, r in sp.items():
            if r.get("min_price"):
                b = cfround.pattern_base(n)
                cheap[b] = min(cheap.get(b, r["min_price"]), r["min_price"])
        try:
            db = sources.pattern_prices({b for b, p in cheap.items() if p <= budget})
            if db:
                pat = {"ts": int(time.time()), "budget": budget_key, "db": db}
                save("pat_db.json.gz", pat)
            print(f"Паттерны: предметов {len(db)}, групп {sum(map(len, db.values()))} за {time.time() - t:.0f} с")
        except Exception as e:
            print("Паттерны: не удалось:", str(e)[:150])
    pat_db = pat.get("db") or {}

    # Основной поиск лотов. Расширение возможно только после сбора истории.
    pat_db = forky.merge(pat_db, data["sales"])
    for b, di in (data.get("idx") or {}).items():  # номера скинов, которые узнал ночной сборщик, — для охоты
        state.setdefault("cf_idx", {}).setdefault(b, di)
    cbase = (lambda ch: lambda n: ch(n, "CSFloat"))(cfround.cheapest_fn(deal, sp, mk))
    wanted = cfround.wanted_names(deal, sp)
    import pattern_targets
    caps, hunt = pattern_targets.select(pat_db, data["sales"], time.time(), deal)
    pat_names = set(caps)
    deal = dict(deal, _hunt_catalog=hunt, _pattern_caps=caps)
    print("Pattern targets", len(caps), "variants", sum(map(len, caps.values())), "seeds")
    v30 = {n: r.get("v30") or 0 for n, r in sp.items()}
    base_limit = int(CFG["day_cf_requests"])
    t = time.time()
    window_runs = state.setdefault("window_trial", [])
    # Reserve six fast calls per 10 minutes and two cloud experiments (4 each).
    margin = max(0, min(30, int(state.get("listing_margin", 0))))
    listing_quota = day_clock.Quota(pc_reserve(None,t) + 8 + margin,
        reserve_fn=lambda reset, now: pc_reserve(reset, now) + 8 + margin)
    import history_budget
    history_quota = history_budget.HistoryBudget(CFG["reserve"],data,time.time(),automatic=True)
    import fast_scan
    fast=fast_scan.Scan(state.get("discount_seen",{}),int(t),checks=2) if deal.get("csfloat_liquid_search") else None
    if fast:
        fast.refresh=True
    lots, info = cfround.run(deal, KEY, wanted, pat_names, pat_db, cbase, v30,
                             rate, state, max_requests=base_limit, reserve=listing_quota,
                             history=data["sales"], asks=mk.get("csfloat"),fast=fast)
    import night_patterns, os
    night = None
    secondary = os.environ.get("CSFLOAT_PATTERN_KEY")
    if secondary == KEY:
        secondary = None
    overnight = night_patterns.enabled(now)
    if secondary and os.environ.get('GITHUB_ACTIONS')=='true':
        try:
            night = night_patterns.search(state,hunt,lots,info,
                deal.get("patterns_max_usd") or CFG["patterns_max_usd"],secondary,time.time()+75)
        except Exception as exc:
            print("::warning::Secondary listings",type(exc).__name__)
            night = dict(ts=int(time.time()),requests=0,unique_lots=0)
    lots_ts = int(time.time())
    print(f"  за {time.time() - t:.0f} с")
    # История CSFloat: активные лоты с потенциальной прибылью, редкие паттерны, затем обычная ротация.
    data.setdefault("fetched", {})
    t_now, every = int(time.time()), float(CFG.get("day_sales_hours", 6)) * 3600
    budget = (deal.get("patterns_max_usd") or (deal.get("patterns_max_price_rub") or 10 ** 9) / rate)
    long_evidence, short_evidence = {}, {}
    pattern_priority = priority_sales({name: lis_lots[name] for name in lis_names & lis_lots.keys()},
                                      lots, pat_db, data["fetched"], t_now, every, budget,
                                      mc_lots=mc_lots, history=data["sales"], deal=deal, limit=100, evidence=long_evidence)
    short_patterns = set(priority_sales({name:lis_lots[name] for name in lis_names & lis_lots.keys()},
        lots,pat_db,data["fetched"],t_now,every,budget,mc_lots=mc_lots,history=data["sales"],
        deal={**deal,"pattern_sales_days":180},limit=50,evidence=short_evidence))
    exact_order = None
    precise = {}
    try:
        exact_order = priority_sales({name:lis_lots[name] for name in lis_names & lis_lots.keys()},
            lots,pat_db,data["fetched"],t_now,every,budget,mc_lots=mc_lots,history=data["sales"],
            deal={**deal,"_audit_exact":True},limit=50,evidence=precise)
    except Exception as exc:
        print("Clock audit skipped",type(exc).__name__)
    pattern_first = set(pattern_priority)
    pattern_early = sum(t_now-data["fetched"].get(n,0)<every for n in pattern_first)
    trial = state.setdefault("history_trial", [])
    wear_wanted = {name for name in wanted if has_wear(name)}
    active_skins = {name for name in lots if has_wear(name)}
    seeds = {base: {int(seed) for group in groups for seed in group["seeds"]} for base, groups in pat_db.items()}
    checks = {}
    external = external_history({**deal,"_queue_recheck":True}, {"Lis-Skins": lis_lots, "Market.CSGO": mc_lots}, sp, data, seeds,
                               pattern_first, t_now, min(every, 3600),checks=checks)
    source_counts = {"Lis-Skins":len(lis_lots), "Market.CSGO":len(mc_lots)}
    del lis_lots, mc_lots
    rare_seeds = {name: seeds[rules.pattern_base(name)] for name in active_skins if rules.pattern_base(name) in seeds}
    float_rules = {**deal, "_queue_recheck":True, "float_confirm_min_usd": deal.get("external_float_confirm_min_usd", 2)}
    active = history_lot_scores(float_rules, lots, active_skins - pattern_first, sp, data["sales"],
                                data["fetched"], t_now, min(every, 3600), near_first=True,
                                rare_seeds=rare_seeds)
    capped = rank_appraisals(active, info.get("pred") or {}, deal)
    print(f"Прогноз CSFloat снизил приоритет по прибыли для {capped} лотов")
    positive=positive_checks(active)
    for n,items in positive.items():
        checks.setdefault(n,[]).extend(items)
    values={n:request_value(n,items) for n,items in checks.items()}
    float_priority = sorted(positive, key=lambda name:(values[name],positive[name][0][0]), reverse=True)
    unstable={n for n,items in checks.items() if any(score[-1]=="unstable" for score,_ in items)}
    print("Queue candidates",len(checks),"unstable",len(unstable),"nonpositive only",len(active)-len(positive))
    priority = [n for pair in zip_longest(float_priority[:15], pattern_priority) for n in pair if n is not None]
    priority.extend(float_priority[15:])
    intervals = dict.fromkeys(wear_wanted | pat_names, every / 3600)
    ordinary = harvest.history_due(data, intervals, t_now, early=True)
    # Override slow-market intervals for every active title once it reaches a day.
    overdue = sorted(n for n in intervals if not n.startswith("Souvenir ") and
                     t_now-data["fetched"].get(n,0)>=86400)
    due = priority + ordinary + overdue
    print(f"История CSFloat: в начале очереди редкие лоты — {len(pattern_priority)}, "
          f"лоты с потенциальной прибылью и малой выборкой — {len(float_priority)}")
    deadline = t0 + float(CFG.get("day_time_budget_s", 600))
    due = [n for n in dict.fromkeys(due) if not n.startswith(("Souvenir ", "StatTrak", "★ StatTrak"))]
    external = {n:v for n,v in external.items() if not n.startswith(("Souvenir ", "StatTrak", "★ StatTrak"))}
    due = insert_external_history(due, external, pattern_first, positive, values=values)
    baseline_order = []
    due, reserved_external = reserve_external(due, external, checks, data["sales"], pat_db,
                                               t_now, data.get("retry_after", {}), deal, baseline=baseline_order)
    ready = {name for name in due if data.get("retry_after", {}).get(name, 0) <= t_now}
    print(f"Общая очередь Lis-Skins и Market.CSGO: {len(external)} наименований")
    audit_order=[]
    prior_sales=data["sales"].copy()
    attempted = set()
    extra_targets = [n for n in external if n not in reserved_external and any(
        len(row)>5 and score[3]>0 and score[-1]!="unstable" for score,row in checks.get(n,()))]
    extra_targets.sort(key=lambda n:external[n]["priority"][:2],reverse=True)
    pinned = reserved_external + extra_targets
    offset = state.get("history_offset",0)
    paired = night_patterns.can_collect(night)
    planned,groups = history_budget.plan(due,data,t_now,pinned,sorted(pat_names),
                                          pattern_priority,offset,size=120 if paired else 60,daily=True)
    state["night_priority"]=pattern_priority[:100]
    first = []
    if night is not None and overnight:
        first=night_patterns.history_names(data,hunt,pattern_priority,t_now,set(data["sales"])-pat_names)[:3]
        planned=list(dict.fromkeys(first+list(planned)))
        night["primary_planned"]=len(first)
    if paired:
        done, got, left = night_patterns.paired_history(
            data, planned, deadline, history_quota, secondary, night, attempted, audit_order, first)
    else:
        done, got, left = harvest.collect_sales(data, planned, deadline, int(CFG.get("day_sales_max", 200)),
                                                attempted=attempted, use_remaining=True, quota=history_quota,
                                                audit_order=audit_order,protected=set(planned))
        if night is not None:
            night.update(history_stop="listing_quota", primary_requests=len(attempted),
                         primary_history_updated=done, primary_added=got,
                         history_requests=0, history_updated=0, added=0)
    if night is not None:
        if not paired:
            night["primary_updated"]=sum(data["fetched"].get(n,0)>=t_now for n in first)
        night_patterns.record_run(state, night, overnight)
        print("Night pattern coverage" if overnight else "Day secondary coverage",night)
    state["history_offset"]=(offset+len(audit_order))%len(history_budget.CYCLE)
    rotation = history_budget.report(data,t_now,audit_order,groups)
    rotation["active_pattern_names"] = len(pattern_first)
    rotation["active_pattern_fetched"] = sum(data["fetched"].get(n,0)>=t_now for n in pattern_first)
    primary_calls = night["primary_requests"] if night is not None else len(audit_order)
    rotation.update(overdue_before=len(overdue),overdue_after=sum(data["fetched"].get(n,0)<t_now for n in overdue),target=history_quota.limit,steps=history_quota.trace[-primary_calls:] if primary_calls else [])
    print("History rotation",rotation)
    for name, sample in external.items():
        sample["attempted"] = name in attempted
        sample["updated"] = data["fetched"].get(name, 0) >= t_now
        sample["after"] = recent_sales(data, name, t_now) if sample["updated"] else sample["before"]
    external_requests = sum(sample["attempted"] for sample in external.values())
    external_updated = sum(sample["updated"] for sample in external.values())
    state["external_history_latest"] = {"ts": t_now, "names": external}
    middle_names = {name for name,offers in active.items() if 5 <= offers[0][1][0] < 30}
    middle_names.update(n for n,v in external.items() if v["offers"] and 5 <= v["offers"][0][0] < 30)
    print(f"Общая очередь: запросов {external_requests}, обновлено наименований {external_updated}")
    pending = sum(data["fetched"].get(name, 0) < t_now for name in ready)
    if fast:
        try:
            refresh_front(deal,lots,info,listing_quota,base_limit,deadline,fast)
        except Exception as exc:
            print("::warning::Fresh page skipped",type(exc).__name__)
            info["left"]=None
        keep_scan(state,info,lots,deal,fast)
    pc_floor = listing_quota.base
    bonus_budget, bonus_reason = surplus(info,left,pending,base_limit,history_quota,listing_quota,deadline)
    base_listing_left = info["left"]
    bonus_attempted = bonus_succeeded = 0
    if bonus_budget:
        try:
            bonus_attempted, bonus_succeeded = expand_listings(KEY, lots, info, wanted, {n for n in pat_names if 0 < (cbase(n) or 0) <= budget}, v30, state,
                                                               bonus_budget, deadline, listing_quota)
        except Exception as e:
            bonus_reason = f"дополнительный этап прерван: {str(e)[:100]}"
    print(f"Дополнительные лоты CSFloat: бюджет {bonus_budget}, попыток {bonus_attempted}, "
          f"успешных запросов {bonus_succeeded}; {bonus_reason}")
    total_listings = info["requests"] + bonus_attempted
    audit = {"pages_audit":info.get("pages_audit",[]),"created":info.get("created",{}),
             "fast_scan":info.get("fast_scan"),"request_errors":info.get("request_errors",[])}
    if info["requests"] or (night and night["unique_lots"]):
        save("cf_lots.json", {"ts": lots_ts, "lots": lots,
                              "window_trial": window_summary(window_runs),
                              "info": {**audit,"requests": total_listings, "left": info["left"], "reset": info["reset"],
                                       "liquid_scan": info.get("liquid_scan"), "base_requests": info["requests"], "base_left": base_listing_left,
                                       "bonus_requests": bonus_attempted,
                                       "done": sorted(info["done"]), "idx": info["idx"], "pred": info["pred"],
                                       "tags": info["tags"], "details": info.get("details", {}),
                                       "trial": info.get("trial", {})}})
    promoted=(pattern_first-short_patterns)&attempted
    assigned = pattern_first & attempted
    pattern_audit=dict(requested=len(assigned),status="ok" if assigned else "no_input",
                       lots_available=bool(info["requests"]),selected365=len(pattern_first),
                       only180=sorted(short_patterns-pattern_first),
                       selected_only365=sorted(pattern_first-short_patterns),
                       requested_only365=sorted(promoted),only365=sorted(promoted),
                       evidence_only180=sorted(short_evidence.keys()-long_evidence.keys()),
                       clock_added=sorted(set(exact_order)-pattern_first) if exact_order is not None else None,
                       clock_removed=sorted(pattern_first-set(exact_order)) if exact_order is not None else None,
                       clock_new_evidence=sorted(precise.keys()-long_evidence.keys()) if exact_order is not None else None,
                       evidence_only365=sorted(assigned & (long_evidence.keys()-short_evidence.keys())),
                       evidence_changed=sorted(n for n in assigned if long_evidence.get(n)!=short_evidence.get(n)),
                       selected180=len(short_patterns),
                       outside_regular=sorted(promoted-set(ordinary)-set(external)))
    print("Pattern 365 vs 180",pattern_audit)
    try:
        import history_lab
        shared=history_lot_scores(float_rules,lots,active_skins & pattern_first,sp,prior_sales,
            {},t_now,0,near_first=True,rare_seeds=rare_seeds)
        rank_appraisals(shared,info.get("pred") or {},deal)
        lab=history_lab.audit(audit_order,attempted,active,shared,lots,pat_db,prior_sales,data,t_now,deal)
        lab["liquidity_requests"] = rotation["groups"]
        lab["live_queue"]=dict(nonpositive_removed=len(active)-len(positive),
            unstable=len(unstable),unstable_requested=len(unstable&attempted),
            first20=[dict(name=n,value=values.get(n),unstable=n in unstable) for n in audit_order[:20]])
        print("History diagnostics",lab)
    except Exception as exc:
        lab={"status":"error","error":type(exc).__name__}
    state["queue_audits"]=(state.get("queue_audits",[])+[dict(ts=t_now,patterns=pattern_audit,lab=lab)])[-500:]
    # Do not let the generic catch-up queue bypass eligibility and cooldown.
    extra=dict(requests=0,updated=0,added=0,before=left,remaining=left)
    exact_seed=harvest.exact_seed_yield(pat_db,prior_sales,data["sales"],attempted)
    done,got,left=done+extra["updated"],got+extra["added"],extra["remaining"]
    listing_status = day_clock.listing_result(info, state)
    if listing_status["listing_skip"]:
        print("::warning::No fresh CSFloat listings, retaining previous timestamp. Reason " +
              listing_status["listing_skip"])
    elif listing_status["listing_limited"]:
        print("::warning::CSFloat quota reached during the listing pass")
    import external_audit
    source_counts.update({"CSFloat listings":sum(map(len,lots.values())) if info["requests"] else 0,
                          "CSFloat history":done})
    freshness = external_audit.record(state,t_now,source_counts)
    try:
        external_audit.measure(state,t_now,external,prior_sales,data["sales"],pat_db,deal,
                               reserved_external,audit_order,pattern_first,baseline_order)
    except Exception as exc:
        print("::warning::External audit skipped",type(exc).__name__)
    save("day_state.json", state)
    data["updated"] = t_now
    save("sales.json.gz", data)
    pat["db"] = forky.merge(pat_db, data["sales"])
    save("pat_db.json.gz", pat)
    guide_groups = [g for groups in pat["db"].values() for g in groups if g.get("source") == "forky"]
    print(f"Forky: предметов {len(forky.CATALOG)}, групп {len(guide_groups)}, "
          f"групп с продажами CSFloat {sum(bool(g['sales']) for g in guide_groups)}")
    print(f"Продажи CSFloat: обновлено предметов {done}, новых продаж {got}; в очереди {pending}; "
          f"осталось запросов {left}")
    json.dump({**listing_status, "night_patterns":night if overnight else None, "day_secondary":None if overnight else night, "updated": now.strftime("%Y-%m-%d %H:%M МСК"), "lots": sum(map(len, lots.values())),
               "pattern_bonus_requests": bonus_attempted, "cf_requests": total_listings, "cf_base_requests": info["requests"],
               "fast_scan":info.get("fast_scan"),"liquid_scan":info.get("liquid_scan"),"history_lab":lab,"coverage":extra,"pattern_audit":pattern_audit,
               "quota": {"listings":listing_quota.summary(), "history":history_quota.summary()},
               "exact_seed":exact_seed,"pc_listing_reserve": pc_floor, "cf_base_remaining": base_listing_left, "cf_listing_remaining": info["left"],
               "cf_bonus_budget": bonus_budget, "cf_bonus_requests": bonus_attempted,
               "cf_bonus_succeeded": bonus_succeeded, "cf_bonus_reason": bonus_reason,
               "pattern_phase_complete": info["pattern_phase_complete"], "history_pending": pending,
               "sales_items": done, "queue": pending,
               "history_requests": len(attempted), "new_sales": got, "history_remaining": left,
               "pattern_priority_count": len(pattern_first), "pattern_priority_early": pattern_early,
               "pattern_priority_requests": len(pattern_first & attempted),
               "pattern_priority_updated": sum(data["fetched"].get(n,0)>=t_now for n in pattern_first),
               "mid_history_queued": len(middle_names), "mid_history_requests": len(middle_names & attempted),
               "mid_history_updated": sum(data["fetched"].get(n,0)>=t_now for n in middle_names),
               "float_priority": len(float_priority),
               "float_priority_done": sum(data["fetched"].get(n, 0) >= t_now for n in float_priority),
               "nonwear_excluded": len(wanted - wear_wanted - pat_names),
               "history_rotation":rotation, "source_freshness":freshness, "external_week":state.get("external_week",{}),
               "external_priority": len(external), "external_requests": external_requests,
               "external_updated": external_updated,
               "external_reserved": reserved_external,
               "external_reserved_updated": sum(external[n]["updated"] for n in reserved_external),
               "window_trial": window_summary(window_runs),
               "history_trial_rounds": len(trial), "history_trial_pairs": sum(len(r["pairs"]) for r in trial)},
              open("day_status.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"Готово за {time.time() - t0:.0f} с")


if __name__ == "__main__":
    main()
