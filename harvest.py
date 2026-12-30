"""
Сборщик истории продаж CSFloat для анализатора скинов CS2.

Каждый запуск берёт предметы, которые дольше всех не обновлялись, и скачивает их последние продажи на CSFloat
(до 40 на предмет: цена, float, номер паттерна). Продажи копятся в sales.json.gz (за keep_days дней).
Дополняет основной сбор в пределах отдельной доли доступных запросов.

Список предметов (items.json) пересобирается раз в сутки:
  • скины с редкими паттернами (каталог cs2pattern-prices.com), чья обычная копия не дороже patterns_max_usd;
  • ходовые предметы Skinport: от min_volume_30d продаж за 30 дней, цена от min_price до max_price $.
"""
import sale_audit
import day_clock
import float_rules
import gzip
from pathlib import Path
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from statistics import median
from cf_trial import has_wear

try:
    import brotli
except ImportError:
    brotli = None

sys.stdout.reconfigure(encoding="utf-8")
CFG = json.load(open("config.json", encoding="utf-8"))
KEY = os.environ.get("CSFLOAT_API_KEY", "")
MSK = timezone(timedelta(hours=3))
UA = "Mozilla/5.0 (cs2-data harvester)"
HISTORY_PAGE_SIZE = 40


class RateLimited(Exception):
    pass


def http_get(url, headers=None, timeout=60, *, attempts=3):
    h = {"User-Agent": UA, "Accept-Encoding": "br, gzip" if brotli else "gzip"}
    h.update(headers or {})
    last = None
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                raw, enc = r.read(), r.headers.get("Content-Encoding", "")
                if enc == "br":
                    raw = brotli.decompress(raw)
                elif enc == "gzip":
                    raw = gzip.decompress(raw)
                return raw, r.headers
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise RateLimited(url) from e
            last = e
            if e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
        if attempts > 1:
            time.sleep(3 * (attempt + 1))
    raise last


def get_json(url, headers=None):
    raw, h = http_get(url, headers)
    return json.loads(raw), h


# ---------- когда можно собирать ----------

def allowed(now):
    return (True, "") if CFG.get("continuous") else day_clock.night_allowed(now, CFG)


# ---------- список предметов ----------

def pattern_base(name):
    return float_rules.pattern_base(name)


def pattern_bases():
    """Скины, у которых бывают редкие паттерны (каталог cs2pattern-prices.com)."""
    raw, _ = http_get("https://cs2pattern-prices.com/weapons")
    html = raw.decode("utf-8", "replace")
    parts = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html, re.S)
    t = "".join(parts).encode("latin-1", "backslashreplace").decode("unicode_escape", errors="ignore")
    weapons, _ = json.JSONDecoder().raw_decode(t[t.find('{"weapons":['):])
    out = set()
    for w in weapons["weapons"]:
        star = "★ " if w.get("category") in ("Knives", "Gloves") and not w["name"].startswith("★") else ""
        for sk in w["skins"]:
            out.add(f"{star}{w['name']} | {sk['name']}")
    return out


def pattern_targets(bases, max_tier):
    """Редкие номера (тиры до max_tier) по скинам из bases: {скин: [номера]} — с групп cs2pattern-prices.com."""
    raw, _ = http_get("https://cs2pattern-prices.com/weapons")
    html = raw.decode("utf-8", "replace")
    parts = re.findall(r'self\.__next_f\.push\(\[1,"(.*?)"\]\)', html, re.S)
    t = "".join(parts).encode("latin-1", "backslashreplace").decode("unicode_escape", errors="ignore")
    weapons, _ = json.JSONDecoder().raw_decode(t[t.find('{"weapons":['):])
    out = {}
    for w in weapons["weapons"]:
        star = "★ " if w.get("category") in ("Knives", "Gloves") and not w["name"].startswith("★") else ""
        for sk in w["skins"]:
            name = f"{star}{w['name']} | {sk['name']}"
            if name not in bases:
                continue
            for g in sk["groups"]:
                tier = re.search(r"T(\d+)$", g["label"])
                if (int(tier.group(1)) if tier else 1) > max_tier:
                    continue
                href = f"/weapons/{w['slug']}/{sk['slug']}/{g['slug']}"
                try:
                    time.sleep(0.5)  # сайт небольшой — не торопимся
                    page, _ = http_get("https://cs2pattern-prices.com" + href)
                    seeds = {int(x) for x in re.findall(re.escape(href) + r"/(\d+)", page.decode("utf-8", "replace"))}
                    out[name] = sorted(set(out.get(name, [])) | seeds)
                except Exception as e:
                    print(f"  группа {href}: {str(e)[:60]}")
    import forky
    for name in set(bases) & forky.GUIDE_URLS.keys():
        extra = {s for _, _, tier, seeds in forky.CATALOG[name]
                 if tier is not None and tier <= max_tier for s in seeds}
        if extra:
            out[name] = sorted(set(out.get(name, [])) | extra)
    return out


def hunt(items, idx, max_requests, *, in_window=None, rotation=None, reserve=None, quota=None):
    """Охота за номерами: лоты редких номеров на всём CSFloat — один запрос на скин по всем его номерам.
    [[название, цена $, float, номер, id лота, ссылка осмотра, когда выставлен, оценка CSFloat $]]"""
    lots, done, left = [], 0, None
    cap = int(CFG["patterns_max_usd"] * 100)
    reserve = CFG["reserve"] if reserve is None else reserve
    targets = sorted((base, seeds) for base, seeds in (items.get("targets") or {}).items() if seeds)
    start = int((rotation or {}).get("hunt_cursor", 0)) % len(targets) if targets else 0
    visited = succeeded = 0
    for base, seeds in targets[start:] + targets[:start]:
        if in_window is not None and not in_window():
            break
        if (quota and quota.exhausted()) or done >= max_requests or (left is not None and left <= reserve):
            break
        visited += 1
        if base not in idx:  # номера скина ещё не знаем — узнаём по одному лоту любого износа
            name = next((n for n in items.get("patterns", []) if pattern_base(n) == base and not n.startswith(("StatTrak", "★ StatTrak", "Souvenir "))), None)
            if not name:
                continue
            done += 1
            try:
                d0, h = get_json("https://csfloat.com/api/v1/listings?" + urllib.parse.urlencode(
                    {"market_hash_name": name, "limit": 1, "type": "buy_now", "category": 1}), {"Authorization": KEY})
                if h.get("x-ratelimit-remaining") is not None:
                    left = int(h["x-ratelimit-remaining"])
                if quota:
                    quota.observe(left if h.get("x-ratelimit-remaining") is not None else None,h.get("x-ratelimit-reset"),time.time())
                it0 = ((d0.get("data") if isinstance(d0, dict) else d0) or [{}])[0].get("item") or {}
                if it0.get("def_index") is not None and it0.get("paint_index"):
                    idx[base] = [it0["def_index"], it0["paint_index"]]
            except RateLimited:
                print("Охота: CSFloat ограничил запросы на поиск номера")
                break
            except Exception as e:
                print(f"  номера скина {base}: {str(e)[:60]}")
            if base not in idx:
                continue
        # номера — пачками по hunt_chunk; если CSFloat отклонит пачку (400), делим её пополам
        chunks = [seeds[i:i + CFG["hunt_chunk"]] for i in range(0, len(seeds), CFG["hunt_chunk"])]
        limited = False
        while chunks and done < max_requests and not (quota and quota.exhausted()) and not (left is not None and left <= reserve):
            if in_window is not None and not in_window():
                break
            part = chunks.pop(0)
            done += 1
            q = urllib.parse.urlencode({"def_index": idx[base][0], "paint_index": idx[base][1], "type": "buy_now", "category": 1,
                                        "paint_seed": ",".join(map(str, part)), "sort_by": "lowest_price",
                                        "max_price": min(cap,max(items.get("limits",{}).get(base,{}).get(s,cap) for s in part)), "limit": 50})
            try:
                d, h = get_json("https://csfloat.com/api/v1/listings?" + q, {"Authorization": KEY})
            except RateLimited:
                print("Охота: CSFloat ограничил запросы")
                limited = True
                break
            except urllib.error.HTTPError as e:
                if e.code == 400 and len(part) > 1:
                    chunks[:0] = [part[:len(part) // 2], part[len(part) // 2:]]
                else:
                    print(f"  охота {base}: {str(e)[:80]}")
                continue
            except Exception as e:
                print(f"  охота {base}: {str(e)[:80]}")
                continue
            try:
                left = int(h.get("x-ratelimit-remaining"))
            except (TypeError, ValueError):
                left = None
            if quota:
                quota.observe(left,h.get("x-ratelimit-reset"),time.time())
            succeeded += 1
            for x in (d.get("data") if isinstance(d, dict) else d) or []:
                it = x.get("item") or {}
                if x.get("type","buy_now") != "buy_now" or x.get("state", "listed") != "listed" or not x.get("price"):
                    continue
                if it.get("is_stattrak") or it.get("is_souvenir") or (it.get("market_hash_name") or "").startswith(("Souvenir ", "StatTrak", "★ StatTrak")):
                    continue
                pred = (x.get("reference") or {}).get("predicted_price")
                lots.append([it.get("market_hash_name"), x["price"] / 100, it.get("float_value"), it.get("paint_seed"),
                             str(x.get("id")), it.get("inspect_link") or "", x.get("created_at"),
                             pred / 100 if pred else None])
            time.sleep(CFG["pause_s"])
        if limited:
            break
    if rotation is not None and targets:
        rotation["hunt_cursor"] = (start + visited) % len(targets)
        rotation["hunt_requests"] = done
        rotation["hunt_succeeded"] = succeeded
        rotation["hunt_remaining"] = left
    print(f"Охота за номерами: запросов {done}, лотов редких номеров найдено {len(lots)}; "
          f"осталось запросов на лоты: {left}")
    return lots


def build_items():
    import sources
    import forky
    market = sources.market_csgo()
    snapshot = sources.market_snapshot(market, load_sales().get("sales", {}))
    price = {name: row["min_price"] for name, row in snapshot.items()}
    vol = {name: (row["v30"], row["m7"]) for name, row in snapshot.items()}
    bases = pattern_bases() | set(forky.CATALOG) | set(CFG.get("extra_patterns") or [])  # + скины без цен на сайте: копим их продажи
    cheap = {}
    for n, p in price.items():
        if p and not n.startswith(("Souvenir ", "StatTrak", "★ StatTrak")):
            b = pattern_base(n)
            if b in bases:
                cheap[b] = min(cheap.get(b, p), p)
    ok = {b for b, p in cheap.items() if p <= CFG["patterns_max_usd"]}
    pat = sorted(n for n in price if pattern_base(n) in ok and not n.startswith(("Souvenir ", "StatTrak", "★ StatTrak")) and n.endswith(")"))
    f = CFG["liquid"]
    liq = sorted(n for n, (v30, m7) in vol.items() if has_wear(n) and v30 >= f["min_volume_30d"] and m7
                 and f["min_price"] <= m7 <= f["max_price"] and n not in pat)
    # Ликвидные предложения без истории включаем для первичного сбора CSFloat.
    known = set(pat) | set(liq)
    liq.extend(sorted(n for n,r in market.items() if has_wear(n) and n not in known and r.get("mcsgo") and
                      f["min_price"] <= r["mcsgo"] <= f["max_price"] and r["mcsgo_vol"] >= f["min_volume_30d"]))
    print(f"Список: скинов с паттернами {len(ok)} ({len(pat)} названий), ходовых предметов {len(liq)}")
    targets = pattern_targets(ok, CFG["hunt_max_tier"]) if CFG.get("hunt") else {}
    print(f"Охота: редких номеров (тиры до {CFG['hunt_max_tier']}) — {sum(map(len, targets.values()))} по {len(targets)} скинам")
    return {"ts": int(time.time()), "patterns": pat, "liquid": liq, "targets": targets}


# ---------- продажи CSFloat ----------

def csfloat_sales(name, api_key=None):
    url = f"https://csfloat.com/api/v1/history/{urllib.parse.quote(name, safe='')}/sales"
    if name.startswith(("Souvenir ", "StatTrak", "★ StatTrak")):return [], None, None
    auth = api_key or KEY
    if api_key:
        raw, h = http_get(url, {"Authorization": api_key}, attempts=1)
        data = json.loads(raw)
    else:
        data, h = get_json(url, {"Authorization": auth} if auth else None)
    if isinstance(data, dict):
        data = data.get("data") or data.get("sales") or []
    from sources import regular_sale
    data = [s for s in data if regular_sale(s)]
    out, di = sale_audit.Page(data), None
    for s in data:
        it0 = s.get("item") or {}
        if di is None and it0.get("def_index") is not None and it0.get("paint_index"):
            di = [it0["def_index"], it0["paint_index"]]  # номера скина — для охоты за паттернами
        price, when = s.get("price"), s.get("sold_at")
        if not price or not when:
            continue
        sold = sale_audit.seconds(when)
        if sold is None:continue
        ts = int(sold)
        item = s.get("item") or {}
        # сколько в продаже стоили наклейки — чтобы потом отсеять продажи, где цену задают наклейки
        st = sum(((x.get("reference") or {}).get("price") or 0) for x in item.get("stickers") or []) / 100
        fl = item.get("float_value")
        out.append([ts, price / 100, round(fl, 8) if fl is not None else None, item.get("paint_seed"), round(st, 2)])
    try:
        left = int(h.get("x-ratelimit-remaining"))
    except (TypeError, ValueError):
        left = None
    out.reset = h.get("x-ratelimit-reset")
    return out, left, di


def load_sales():
    with gzip.open("sales.json.gz", "rt", encoding="utf-8") as src:
        data = json.load(src)
    if not isinstance(data.get("sales"), dict) or not isinstance(data.get("fetched"), dict):
        raise ValueError("Некорректный архив продаж CSFloat")
    return data


def history_due(data, intervals, now, *, early=False):
    """Return due titles, optionally followed by titles within 25% of their next refresh."""
    fetched = data.get("fetched", {})
    windows = data.get("history_windows", {})
    sales = data.get("sales", {})
    queue = []
    for name, hours in intervals.items():
        if name.startswith(("Souvenir ", "StatTrak", "★ StatTrak")):
            continue
        span = windows.get(name)
        if span is None:
            # Пока нового ответа нет, оценим частоту по последним продажам из архива.
            rows = sales.get(name, ())
            span = max(1, rows[-1][0] - rows[-HISTORY_PAGE_SIZE][0]) if len(rows) >= HISTORY_PAGE_SIZE else 0
        interval = max(3600, min(72 * 3600, span * 0.65)) if span else hours * 3600
        due_at = fetched.get(name, 0) + interval if name in fetched else 0
        if due_at <= now or (early and due_at <= now + interval / 4):
            # Shift ordering only. Never fetch before eligibility or delay a title indefinitely.
            copies = {(r[2], r[3]) for r in sales.get(name, ()) if len(r) >= 4
                      and now - 30 * 86400 <= r[0] <= now and r[2] is not None}
            boost = 7200 if len(copies) >= 200 else 3600 if len(copies) >= 50 else 0
            queue.append((due_at - boost if due_at else 0, name))
    return [name for _, name in sorted(queue)]


def urgent_order(data, names, protected, now):
    """Apply the tested urgency ordering in blocks, keeping priority and new names in place."""
    order=list(dict.fromkeys(names))
    slots=[i for i,n in enumerate(order) if n not in protected and data["fetched"].get(n)
           and not n.startswith(("Souvenir ", "StatTrak", "★ StatTrak")) and data.get("retry_after",{}).get(n,0)<=now]
    def urgency(n):
        span=data.get("history_windows",{}).get(n) or 86400
        return (now-data["fetched"][n])/max(1,span)
    for start in range(0,len(slots),200):
        block=slots[start:start+200]
        ranked=sorted((order[i] for i in block),key=urgency,reverse=True)
        for i,n in zip(block,ranked):
            order[i]=n
    return order


def collect_sales(data, names, deadline, max_requests, *, attempted=None, use_remaining=False, in_window=None, protected=(), bonus=False, audit_order=None, liquidity=None, quota=None, api_key=None):
    """Скачивает продажи CSFloat по названиям (по порядку), пока есть время и запросы; дописывает в data.
    Возвращает (обновлено предметов, новых продаж, осталось запросов)."""
    fetched, t_now = data.setdefault("fetched", {}), int(time.time())
    done, got, left = 0, 0, None
    retry_after = data.setdefault("retry_after", {})
    windows = data.setdefault("history_windows", {})
    if not bonus:
        names=urgent_order(data,names,set(protected),t_now)
    ready = (n for n in dict.fromkeys(names) if not n.startswith(("Souvenir ", "StatTrak", "★ StatTrak")) and retry_after.get(n, 0) <= t_now)
    if liquidity is not None:
        import liquidity_queue
        ready = liquidity_queue.mix(list(ready), data["sales"], now=t_now, **liquidity)
    for attempt, n in enumerate(ready):
        if (time.time() >= deadline or (in_window is not None and not in_window())
                or (quota is not None and quota.exhausted())
                or (left is not None and left <= CFG["reserve"])
                or (attempt >= max_requests and (not use_remaining or left is None))):
            break
        if attempted is not None:
            attempted.add(n)
        if audit_order is not None:audit_order.append(n)
        prev = fetched.get(n)
        arm = ("coverage",None) if bonus else ("production",None)
        try:
            rows, left, di = csfloat_sales(n, api_key) if api_key else csfloat_sales(n)
            if quota is not None:
                quota.observe(left, getattr(rows, "reset", None), time.time())
            if di:
                data.setdefault("idx", {})[pattern_base(n)] = di
        except RateLimited:
            left = 0
            if hasattr(quota,"limited"): quota.limited(time.time())
            sale_audit.record(data,n,None,prev,0,arm,time.time())
            print("CSFloat ограничил запросы — остальное в следующий раз")
            break
        except Exception as e:
            print(f"  {n}: {str(e)[:80]}")
            sale_audit.record(data,n,None,prev,0,arm,time.time())
            retry_after[n] = t_now + 3600
            if quota is not None:
                quota.observe(None,None,time.time())
            left = None
            time.sleep(CFG["pause_s"])
            continue
        previous = data["sales"].get(n, [])
        seen = {tuple(r[:4]) for r in previous}
        new = []
        for row in rows:
            identity = tuple(row[:4])
            if identity not in seen:
                new.append(row)
                seen.add(identity)
        data["sales"][n] = sorted(previous + new, key=lambda r: r[0])
        received = getattr(rows,"received",time.time())
        sale_audit.record(data,n,rows,prev,len(new),arm,received)
        fetched[n] = received
        if len(rows) >= 2:
            timestamps = [row[0] for row in rows]
            span = max(timestamps) - min(timestamps)
            windows[n] = max(1, span * max(1, (HISTORY_PAGE_SIZE - 1) / (len(rows) - 1)))
        else:
            windows[n] = 0
        retry_after.pop(n, None)
        done, got = done + 1, got + len(new)
        time.sleep(CFG["pause_s"])
    return done, got, left


def coverage_order(data, universe, attempted, now):
    """Estimate new rows since last fetch, prioritizing saturated windows and recent gaps."""
    order=[]
    for name in set(universe)-attempted:
        if not has_wear(name) or data.get("retry_after",{}).get(name,0)>now:
            continue
        last=data["fetched"].get(name)
        age=now-last if last else 30*86400
        if age<1800:continue
        rows=data["sales"].get(name,[])
        span=data.get("history_windows",{}).get(name)
        if not span and len(rows)>=40:span=rows[-1][0]-rows[-40][0]
        if not span and not rows:continue
        # A burst of near-simultaneous sales should not starve other names.
        speed=39/max(span,3600) if span else 0
        recent=sum(r[0]>=now-7*86400 for r in rows[-700:])/(7*86400)
        expected=age*max(speed,recent)
        if expected<=0:continue
        checks=data.get("sale_journal",{}).get(name,{}).get("checks",[])
        gaps=sum(c.get("gap") is True for c in checks[-3:])
        order.append((min(40,expected)*(1+.25*gaps),age,name))
    return [n for _,_,n in sorted(order,reverse=True)]


def exact_seed_yield(catalog, before, sales, requested):
    """Measure new seed sales and their supported premium over comparable ordinary copies."""
    seeds = {base: {int(seed) for group in groups if group.get("source") != "forky"
                    for seed in group.get("seeds", ())}
             for base, groups in catalog.items()}
    requests, added, comparable, premium = 0, 0, 0, 0
    for name in requested:
        wanted = seeds.get(pattern_base(name))
        if not wanted:
            continue
        requests += 1
        old = {tuple(row[:4]) for row in before.get(name, ()) if row[3] in wanted}
        history = sales.get(name, ())
        fresh = [row for row in history if row[3] in wanted and tuple(row[:4]) not in old]
        added += len(fresh)
        width = float_rules.float_window(name)
        if not width or not fresh:
            continue
        ordinary = float_rules.plain_sale_rows(name, [
            row for row in history if row[1] > 0 and row[2] is not None
            and str(row[3]).isdigit() and (len(row) < 5 or (row[4] or 0) <= .3*row[1])], catalog)
        for row in fresh:
            if row[2] is None or (len(row) >= 5 and (row[4] or 0) > .3*row[1]):
                continue
            midnight = int(row[0]) // 86400 * 86400
            peers = [r[1] for r in ordinary if midnight-30*86400 <= r[0] < midnight
                     and abs(r[2]-row[2]) <= width]
            if len(peers) >= 3:
                comparable += 1
                premium += row[1] > 1.15 * median(peers)
    return {"requests": requests, "new_sales": added,
            "sales_per_100": round(100 * added / requests, 2) if requests else None,
            "with_benchmark": comparable, "with_premium": premium,
            "premium_sales_per_100": round(100 * premium / requests, 2) if requests else None}


def coverage(data, universe, attempted, left, deadline, in_window=None, *, patterns=(), catalog=None, quota=None):
    info=dict(requests=0,updated=0,added=0,before=left,remaining=left)
    if quota is not None and quota.exhausted():
        return info
    if (left is None and attempted) or (left is not None and left<=CFG["reserve"]):
        return info
    patterns=set(patterns)
    targets=coverage_order(data,universe,attempted,time.time())
    targets.sort(key=lambda name:name not in patterns)
    info["pattern_requests"]=0
    info["pattern_added"]=0
    if left is not None: targets=targets[:left-CFG['reserve']]
    if not targets:return info
    before={n:len(data["sales"].get(n,())) for n in targets if n in patterns}
    previous = {n: data["sales"].get(n, ()) for n in targets} if catalog else {}
    used=set()
    done,got,remain=collect_sales(data,targets,deadline,1,attempted=used,use_remaining=True,
                                  in_window=in_window,bonus=True,quota=quota)
    info["pattern_requests"]=len(used & patterns)
    info["pattern_added"]=sum(len(data["sales"].get(n,()))-before[n] for n in used & patterns)
    if catalog:
        info["exact_seed"] = exact_seed_yield(catalog, previous, data["sales"], used)
    attempted.update(used)
    info.update(requests=len(used),updated=done,added=got,remaining=remain if used else left)
    print("Extra history",info,flush=True)
    return info


def only_history(*,probe=False):
    data=load_sales()
    with gzip.open("pat_db.json.gz","rt",encoding="utf-8") as file:
        catalog=json.load(file).get("db",{})
    import pattern_targets
    caps,_=pattern_targets.select(catalog,data["sales"],time.time(),CFG)
    patterns=set(caps)
    import history_budget
    now=int(time.time())
    quota=history_budget.HistoryBudget(CFG["reserve"],data,now,probe=probe)
    eligible={n for n in data["sales"] if now-data["fetched"].get(n,0)>=6*3600}
    if probe:
        # Keep the regular cadence and per-response checks. No retries on a limit.
        names=sorted((n for n in eligible if has_wear(n) and not n.startswith(("Souvenir ", "StatTrak", "★ StatTrak"))
                      and data.get("retry_after",{}).get(n,0)<=now),
                     key=lambda n:(data["fetched"].get(n,0),n))[:50]
        attempted=set()
        updated,added,left=collect_sales(data,names,time.time()+CFG["day_time_budget_s"],50,
            attempted=attempted,protected=set(names),quota=quota)
        info=dict(requests=len(attempted),updated=updated,added=added,remaining=left)
        print("History sample",info)
    else:
        info=coverage(data,eligible,set(),None,time.time()+CFG["day_time_budget_s"],patterns=patterns,catalog=catalog,quota=quota)
    print("History probe",quota.summary(),quota.trace[-quota.used:] if quota.used else [])
    if info["updated"]:
        data["updated"]=int(time.time())
        with gzip.open("sales.json.gz","wt",encoding="utf-8") as file:
            json.dump(data,file,ensure_ascii=False,separators=(",",":"))
    else:
        sys.exit("No successful history responses")


def previous_success():
    try:
        with open("previous-status.json", encoding="utf-8") as file:
            status = json.load(file)
        if "last_success_ts" in status:
            return int(status["last_success_ts"])
        return int(datetime.strptime(status["updated"], "%Y-%m-%d %H:%M МСК").replace(tzinfo=MSK).timestamp())
    except (OSError, KeyError, TypeError, ValueError):
        return 0


def main():
    now = datetime.now(MSK)
    ok, why = allowed(now)
    if not ok and "--force" not in sys.argv and "--check-backup" not in sys.argv:
        print("Пропуск:", why)
        return
    if "--check-backup" in sys.argv:
        print("true" if ok and now.timestamp() - previous_success() >= CFG["backup_after_minutes"] * 60 else "false")
        return
    previous = {}
    if "--force" not in sys.argv and ("--plan" in sys.argv or os.path.isfile("previous-status.json")):
        with open("previous-status.json", encoding="utf-8") as f:
            previous = json.load(f)
        if not day_clock.night_due(now, CFG, previous, "--backup" in sys.argv):
            print("Пропуск: предыдущий ночной сбор ещё свежий")
            return
    if "--plan" in sys.argv:
        print("run")
        return
    try:
        items = json.load(open("items.json", encoding="utf-8"))
    except (OSError, ValueError):
        items = {}
    data = load_sales()
    catalog = {}
    if Path("pat_db.json.gz").is_file():
        with gzip.open("pat_db.json.gz", "rt", encoding="utf-8") as file:
            catalog = json.load(file).get("db", {})
    prior_sales = data["sales"].copy()
    limits = [CFG["liquid"]["max_price"], CFG["patterns_max_usd"]]
    if (not items or items.get("price_limits") != limits or time.time() - items.get("ts", 0) > CFG["list_refresh_hours"] * 3600
            or (CFG.get("hunt") and "targets" not in items)):
        try:
            items = build_items()
            items["price_limits"] = limits
            json.dump(items, open("items.json", "w", encoding="utf-8"), ensure_ascii=False)
        except Exception as e:
            print("Список не обновился:", str(e)[:150])
    if not items:
        sys.exit("Нет списка предметов")
    t_now = int(time.time())
    import pattern_targets
    caps, hunt_catalog = pattern_targets.select(catalog, data["sales"], t_now, CFG)
    items = dict(items, patterns=sorted(caps), targets={b:g[0]["seeds"] for b,g in hunt_catalog.items()},
                 limits={b:g[0]["limits"] for b,g in hunt_catalog.items()})
    intervals = dict.fromkeys((n for n in items["liquid"] if has_wear(n)), CFG["liquid_every_hours"])
    intervals.update(dict.fromkeys(items["patterns"], CFG["patterns_every_hours"]))
    due = history_due(data, intervals, t_now, early=True)
    in_window = None if "--force" in sys.argv else lambda: allowed(datetime.now(MSK))[0]
    attempted = set()
    deadline = time.time() + CFG["time_budget_s"]
    import history_budget
    history_quota = history_budget.HistoryBudget(CFG["reserve"], data, t_now, auxiliary=True)
    if CFG.get("hunt") and (in_window is None or in_window()):
        data["hunt_requests"], data["hunt_succeeded"] = 0, 0
        data["hunt_remaining"] = None
        if "hunt_cursor" in previous:
            data["hunt_cursor"] = previous["hunt_cursor"]
        # Keep quota and wall-clock time for the shared sales archive.
        hunt_deadline = min(deadline, time.time() + CFG.get("night_hunt_seconds", 240))
        def hunt_window():
            return time.time() < hunt_deadline and (in_window is None or in_window())
        reserve = CFG["reserve"] + CFG.get("night_history_reserve", 40)
        lots = hunt(items, data.setdefault("idx", {}), CFG["hunt_max_requests"],
                    in_window=hunt_window, rotation=data, reserve=reserve, quota=day_clock.Quota(reserve, auxiliary=True))
        json.dump({"ts": t_now, "lots": lots}, open("hunt.json", "w", encoding="utf-8"), ensure_ascii=False)
    due.sort(key=lambda name:data["fetched"].get(name,0))
    done, got, left = collect_sales(data, due, deadline, CFG["max_requests"],
                                    attempted=attempted, use_remaining=True, in_window=in_window, quota=history_quota,
                                    liquidity=dict(patterns={},reserved=set(items["patterns"]),checks={},labels={}))
    pending = max(0,len(due)-done)
    extra = coverage(data, intervals, attempted, left, deadline, in_window,
                     patterns=items["patterns"], catalog=catalog, quota=history_quota)
    exact_seed = exact_seed_yield(catalog, prior_sales, data["sales"], attempted)
    done,got,left = done+extra["updated"],got+extra["added"],extra["remaining"]
    keep = t_now - CFG["keep_days"] * 86400
    for journal in data.get("sale_journal",{}).values():
        journal["events"] = {k:e for k,e in journal["events"].items() if e[2]>=keep}
        journal["checks"] = [c for c in journal["checks"] if c["received"]>=t_now-30*86400]
    for n in list(data["sales"]):
        data["sales"][n] = [r for r in data["sales"][n] if r[0] >= keep]
        if not data["sales"][n]:
            del data["sales"][n]
    data["updated"] = t_now
    with gzip.open("sales.json.gz", "wt", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
    total = sum(len(v) for v in data["sales"].values())
    print(f"Обновлено предметов: {done}, новых продаж: {got}; осталось запросов CSFloat: {left}; "
          f"в очереди: {pending}; всего в базе: {total} продаж по {len(data['sales'])} предметам")
    json.dump({"updated": now.strftime("%Y-%m-%d %H:%M МСК"), "items": len(data["sales"]), "sales": total,
               "last_success_ts": int(time.time()) if done or data.get("hunt_succeeded") else previous_success(),
               "night_started": int(now.timestamp()), "history_updated": done,
               "history_requests": len(attempted), "new_sales": got, "history_remaining": left,
               "coverage":extra,"exact_seed":exact_seed,"queue": pending,
               "hunt_requests":data.get("hunt_requests"),"hunt_succeeded":data.get("hunt_succeeded"),
               "hunt_cursor":data.get("hunt_cursor",0),"hunt_remaining":data.get("hunt_remaining")}, open("status.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
