"""Правила оценки Float для парсера и очередей истории."""
import json
import statistics
from dataclasses import dataclass
from functools import cache
from pathlib import Path

PATTERN_WORDS = ("Case Hardened", "Fade", "Doppler", "Crimson Web", "Gamma Doppler", "Heat Treated", "Slaughter")

# Номера из гайдов korenevskiy, отсутствующие в каталоге цен.
ADDITIONAL_PATTERN_SEEDS = {
    # Top Pink Line, все тиры: https://steamcommunity.com/sharedfiles/filedetails/?id=3651356503
    "AK-47 | Aphrodite": frozenset({
        820, 158, 441, 953, 673, 900, 611, 433, 386, 856, 120, 288, 643, 168, 591, 365, 946, 344, 114, 846,
        7, 53, 202, 251, 260, 266, 280, 316, 346, 407, 465, 483, 489, 510, 514, 521, 525, 557, 607, 689, 701, 797, 976, 999,
        61, 123, 225, 239, 332, 348, 375, 478, 539, 562, 571, 592, 639, 648, 680, 696, 721, 725, 730, 752,
        826, 840, 860, 925, 942, 951, 967, 970, 987, 998,
    }),
    # Варианты рисунка Party Animal: https://steamcommunity.com/sharedfiles/filedetails/?id=3654838611
    "M4A1-S | Party Animal": frozenset({
        0, 1, 3, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 19, 22, 23, 28,
        30, 32, 34, 37, 38, 39, 42, 54, 55, 58, 59, 60, 63, 66, 69, 74, 76, 77, 78,
        81, 83, 84, 85, 86, 87, 89, 90, 91, 92, 94, 100, 101, 103, 104, 106, 107, 108, 109,
        110, 111, 112, 113, 114, 116, 127, 134, 135, 136, 139, 142, 146, 147, 148, 150, 151, 152, 153,
        154, 156, 158, 159, 161, 162, 163, 164, 166, 167, 169, 174, 177, 178, 180, 181, 182, 183, 187,
        189, 191, 194, 195, 199, 200, 201, 202, 203, 204, 216, 217, 219, 220, 221, 222, 232, 234, 235,
        236, 237, 238, 241, 242, 246, 248, 249, 250, 251, 255, 256, 261, 262, 265, 266, 269, 271, 272,
        274, 275, 277, 279, 280, 282, 283, 284, 285, 290, 292, 293, 296, 299, 301, 302, 303, 307, 309,
        311, 312, 313, 316, 318, 321, 322, 323, 324, 328, 329, 333, 334, 336, 338, 340, 341, 343, 344,
        346, 347, 349, 350, 351, 352, 355, 356, 357, 359, 360, 361, 362, 363, 364, 365, 366, 367, 369,
        370, 371, 372, 373, 374, 376, 377, 383, 389, 390, 391, 392, 393, 395, 396, 398, 405, 406, 409,
        410, 412, 413, 416, 417, 418, 422, 425, 426, 429, 431, 433, 436, 438, 439, 441, 442, 450, 451,
        454, 460, 463, 466, 468, 469, 471, 472, 474, 478, 480, 486, 490, 491, 492, 493, 494, 501, 503,
        504, 507, 508, 511, 516, 518, 520, 521, 527, 528, 530, 531, 535, 542, 553, 555, 556, 561, 574,
        576, 578, 580, 584, 595, 609, 610, 611, 615, 620, 625, 628, 629, 632, 637, 639, 641, 649, 658,
        662, 663, 666, 667, 668, 669, 678, 680, 687, 692, 694, 700, 706, 709, 713, 719, 726, 737, 739,
        743, 745, 748, 753, 757, 766, 769, 781, 784, 803, 805, 807, 811, 814, 815, 824, 846, 850, 859,
        865, 866, 880, 887, 892, 895, 899, 900, 907, 923, 929, 931, 933, 955, 956, 961, 964, 965, 974,
        975, 984, 986, 989, 993, 996, 999,
    }),
}


WEAR_WIDTH = {"Factory New": 0.07, "Minimal Wear": 0.08, "Field-Tested": 0.23, "Well-Worn": 0.07, "Battle-Scarred": 0.55}


FLOAT_WEEK_DAYS = 7
FLOAT_DEAL_DAYS = 14
FLOAT_FN_MAX_DELTA = 0.003
FLOAT_BS_MAX_DELTA = 0.022
FLOAT_DEAL_CAPS = {wear: max(0.002, 0.08 * width) for wear, width in WEAR_WIDTH.items()}
FLOAT_DEAL_CAPS.update({"Factory New": FLOAT_FN_MAX_DELTA, "Battle-Scarred": FLOAT_BS_MAX_DELTA})
FLOAT_DEAL_WIDTH_SCALE = 2


def float_window(name):
    """Окно сравнения для портфеля и паттернов."""
    wear = name.rsplit("(", 1)[-1].rstrip(")") if name.endswith(")") else None
    return max(0.002, 0.08 * WEAR_WIDTH[wear]) if wear in WEAR_WIDTH else None


@cache
def skin_float_bounds():
    # min_float/max_float из ByMykel/CSGO-API, public/api/en/skins.json.
    return json.loads(Path(__file__).with_name("skin_float_bounds.json").read_text(encoding="utf-8"))


def float_deal_window(name, fl, *, scale=1):
    """Сужает окно у фактических границ float этого скина."""
    bounds = skin_float_bounds()
    base = pattern_base(name)
    lo, hi = bounds.get(base) or bounds.get(base.rsplit(" (", 1)[0]) or (0, 1)
    wear = name.rsplit(" (", 1)[-1].removesuffix(")") if name.endswith(")") else None
    width = FLOAT_DEAL_CAPS.get(wear)
    if width is None:
        return None
    distance = min(fl - lo, hi - fl)
    return min(width * scale, distance / 2) if distance > 0 else None


@dataclass(frozen=True)
class FloatEstimate:
    price: float
    conservative: float
    method: str


def _weighted_quantile(values, fraction):
    target = sum(weight for _, weight in values) * fraction
    total = 0.0
    for value, weight in sorted(values):
        total += weight
        if total >= target:
            return value


def estimate_float_price(samples, fl, width, min_sales):
    """Локальная интерполяция между взвешенными медианами с обеих сторон float."""
    close = [(value, price) for value, price in samples if abs(value - fl) <= width / 2]
    if len(close) < min_sales:
        return None

    weighted = [(value, price, (1 - abs(value - fl) / width) ** 2)
                for value, price in samples if width and abs(value - fl) < width]
    left = [(value, price, weight) for value, price, weight in weighted if value < fl]
    right = [(value, price, weight) for value, price, weight in weighted if value > fl]
    if len(weighted) >= 8 and min(len(left), len(right)) >= 2:
        left_float = _weighted_quantile([(value, weight) for value, _, weight in left], 0.5)
        right_float = _weighted_quantile([(value, weight) for value, _, weight in right], 0.5)
        left_price = _weighted_quantile([(price, weight) for _, price, weight in left], 0.5)
        right_price = _weighted_quantile([(price, weight) for _, price, weight in right], 0.5)
        price = left_price + (right_price - left_price) * (fl - left_float) / (right_float - left_float)
        # Дорогая группа с одной стороны может завысить интерполяцию.
        price = min(price, statistics.median_low(price for _, price in samples))
        conservative = _weighted_quantile([(price, weight) for _, price, weight in weighted], 1 / 3)
        return FloatEstimate(price, min(price, conservative), "local")

    prices = sorted(price for _, price in close)
    price = statistics.median_low(prices)
    return FloatEstimate(price, prices[(len(prices) - 1) // 3], "median")


PRICE_TIERS = ((.50, .50, .15), (5, 1, .10), (15, 2, .10), (30, 3, .10), (60, 3, .12))


def float_min_buy(cfg):
    if cfg.get("float_price_tiers"):
        return PRICE_TIERS[0][0]
    return cfg.get("float_buy_floor", cfg.get("filters", {}).get("min_price", 1))


def float_thresholds(price, cfg):
    if cfg.get("float_price_tiers"):
        for lower, usd, roi in reversed(PRICE_TIERS):
            if price >= lower:
                return usd, roi
    return cfg.get("float_confirm_min_usd", 3), cfg.get("float_confirm_min_roi", .10)


def float_deal_profit(sell, price, fee, cfg, *, confirmed=True):
    """Прибыль после комиссии и вывода с учётом порогов вкладки Float."""
    if sell is None:
        return None
    profit = sell * (1 - fee) - price
    if (cfg.get("float_price_tiers") or "float_buy_floor" in cfg) and not float_min_buy(cfg) <= price <= cfg.get("filters", {}).get("max_price", 100):
        return None
    usd, min_roi = float_thresholds(price, cfg)
    if not confirmed:
        min_roi = 0
    if round(profit, 2) > usd and profit + 1e-9 >= price * min_roi:
        return profit
    return None


def float_fallback_price(estimate, fresh_median):
    """Ограничивает цену по длинному окну нижней медианой близких продаж за неделю."""
    return min(estimate.conservative, fresh_median) if fresh_median is not None else estimate.conservative


def pattern_base(name):
    """«StatTrak™ AWP | PAW (Field-Tested)» → «AWP | PAW»: паттерн не зависит от износа и StatTrak."""
    name = name.replace("★ StatTrak™ ", "★ ", 1)
    for pre in ("StatTrak™ ", "Souvenir "):
        if name.startswith(pre):
            name = name[len(pre):]
    return name.rsplit(" (", 1)[0] if name.endswith(")") else name


def plain_sale_rows(name, rows, db, usual=None):
    """Продажи обычных номеров с исходной датой, ценой, float и seed."""
    base = pattern_base(name)
    extra = ADDITIONAL_PATTERN_SEEDS.get(base)
    if base not in db and not extra and not any(w in name for w in PATTERN_WORDS):
        return list(rows)
    rare = {x for g in db.get(base) or [] if "variants" not in g or name in g["variants"] for x in g["seeds"]}
    if extra:
        rare.update(extra)
    return [r for r in rows if r[3] is not None and int(r[3]) not in rare
            and not (usual and r[1] > 3 * usual)]


def latest_float_copies(rows):
    """Одна продажа на сочетание float и номера паттерна за выбранный период."""
    latest = {}
    for row in rows:
        ts, price, fl, seed = row
        if fl is None:
            continue
        key = (fl, seed)
        old = latest.get(key)
        if old is None or (ts, -price) > (old[0], -old[1]):
            latest[key] = row
    return list(latest.values())
