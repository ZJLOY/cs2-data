"""Номера рисунков из справочника Forky; цены и сделки в справочнике отсутствуют."""
from datetime import datetime, timezone

GUIDE = "https://steamcommunity.com/sharedfiles/filedetails/?id=3613249488"

# (Название группы, якорь раздела, тир из гайда или None, номера в порядке автора).
CATALOG = {
    'Glock-18 | Grinder': [
        ('Чёрный затвор №1', '8456384', None,
         [916]),
        ('Чёрный затвор №2', '8456386', None,
         [384]),
        ('Чёрный затвор №3', '8453622', None,
         [811]),
    ],
    'Glock-18 | Red Tire': [
        ('Надпись Rush B', '8453641', None,
         [620]),
    ],
    'Glock-18 | High Beam': [
        ('Сплошная полоса', '8453655', None,
         [897]),
    ],
    'Glock-18 | Moonrise': [
        ('Звезда по центру', '8456870', None,
         [19, 109, 142, 165, 194, 237, 302, 403, 475, 487, 509, 800, 958]),
    ],
    'Glock-18 | Reactor': [
        ('Зубы', '8453700', None,
         [281]),
    ],
    'USP-S | Alpine Camo': [
        ('Синий узор №1', '8453726', None,
         [674]),
        ('Синий узор №2', '8453727', None,
         [490]),
        ('Синий узор №3', '8453728', None,
         [704]),
    ],
    'P250 | Bengal Tiger': [
        ('Максимум оранжевого', '8453741', None,
         [55, 204, 217, 227, 268, 277, 460, 654, 714, 760, 778]),
        ('Максимум белого', '8453742', None,
         [34, 159, 539, 623, 677, 715, 811]),
    ],
    'P250 | Nevermore': [
        ('Ворон по центру', '8453758', 1,
         [73, 127, 708, 923]),
    ],
    'P250 | Crimson Kimono': [
        ('Красный верх', '8453777', None,
         [20]),
    ],
    'P250 | Mint Kimono': [
        ('Зелёная рукоять', '8453780', None,
         [2, 9, 32, 37, 72, 81, 90, 97]),
        ('Зелёный кончик', '8453781', None,
         [12, 17, 60, 66, 70, 74, 76, 83, 86, 100, 104]),
        ('Чёрно-белый узор', '8453782', None,
         [24, 43, 54, 64, 65]),
    ],
    'Five-SeveN | Neon Kimono': [
        ('Максимум зелёного', '8453816', None,
         [452]),
        ('Максимум белого', '8453819', None,
         [442]),
    ],
    'Five-SeveN | Berries And Cherries': [
        ('Максимум синего', '8453851', None,
         [449, 73]),
        ('Максимум красного', '8453852', None,
         [182, 60]),
    ],
    'Tec-9 | Sandstorm': [
        ('Максимум фиолетового', '8453853', None,
         [70, 328, 862, 583, 552, 696, 705, 86, 83, 271, 654, 858, 911, 572, 487, 296,
          460]),
    ],
    'Tec-9 | Ice Cap': [
        ('Максимум синего', '8453889', 1,
         [146, 261, 760, 910, 916, 774]),
    ],
    'Sawed-Off | Brake Light': [
        ('Полностью красный (Hot Rod)', '8453930', 1,
         [22, 29]),
    ],
    'XM1014 | Elegant Vines': [
        ('Роза по центру', '8453931', None,
         [827]),
    ],
    'XM1014 | Seasons': [
        ('Spectrum Fade', '8453932', None,
         [26, 78, 115, 130, 182, 234, 286, 334, 338, 390, 442, 494, 546, 598, 605, 650,
          659, 698, 955]),
    ],
    'XM1014 | XOXO': [
        ('Максимум розового', '8453933', 1,
         [443, 372, 218, 16, 51]),
    ],
    'XM1014 | Ziggy': [
        ('Максимум фиолетового', '8453986', None,
         [703, 399]),
    ],
    'Nova | Windblown': [
        ('Птица на стволе', '8453990', None,
         [780, 887, 126]),
    ],
    'MAG-7 | Sonar': [
        ('Максимум бирюзового', '8454006', None,
         [412]),
    ],
    'MAC-10 | Last Dive': [
        ('Череп по центру', '8454032', None,
         [386]),
        ('Череп и ныряльщик', '8454033', None,
         [407]),
        ('Череп, ныряльщик и ракушка', '8454034', None,
         [509]),
        ('Дерево по центру', '8454035', None,
         [748]),
    ],
    "UMP-45 | Minotaur's Labyrinth": [
        ('Минотавр по центру', '8456251', None,
         [272, 9]),
    ],
    'UMP-45 | Moonrise': [
        ('Звезда сзади', '8456278', None,
         [11, 26, 57, 60, 63, 73, 78, 80, 110, 115, 130, 150, 156, 163, 167, 178,
          182, 192, 206, 219, 227, 230, 234, 240, 262, 267, 269, 271, 279, 282, 286, 307,
          323, 334, 336, 338, 374, 375, 377, 382, 386, 390, 430, 438, 441, 442, 449, 463,
          467, 485, 490, 494, 522, 542, 546, 548, 555, 576, 583, 594, 596, 598, 605, 613,
          646, 650, 657, 663, 664, 666, 668, 682, 698, 709, 739, 750, 761, 774, 776, 782,
          783, 785, 786, 798, 799, 802, 813, 851, 853, 865, 873, 891, 895, 903, 904, 917,
          920, 937, 945, 957, 969]),
        ('Звезда спереди', '8456279', None,
         [32, 39, 54, 76, 85, 98, 134, 162, 242, 295, 200, 326, 332, 343, 348, 359,
          364, 398, 415, 424, 450, 454, 476, 486, 488, 499, 520, 528, 566, 580, 586, 622,
          625, 655, 671, 672, 673, 742, 787, 805, 816, 894, 898, 902, 916, 992, 994]),
        ('Без луны', '8456282', None,
         [56, 61, 72, 143, 145, 152, 174, 214, 220, 309, 316, 322, 361, 371, 388, 413,
          421, 459, 465, 483, 501, 536, 556, 590, 607, 614, 637, 651, 656, 669, 695, 727,
          743, 766, 826, 835, 842, 845, 856, 879, 889, 910, 911, 914]),
    ],
    'Galil AR | Phoenix Blacklight': [
        ('Феникс по центру', '8456290', None,
         [775, 963, 619, 978, 432, 419, 289, 729]),
    ],
    'Galil AR | CAUTION!': [
        ('Падающий человек сзади', '8456292', None,
         [93, 147]),
        ('Падающий человек на рукояти', '8456322', None,
         [614]),
        ('Надпись по центру', '8456323', None,
         [58]),
    ],
    'Galil AR | Sandstorm': [
        ('Максимум фиолетового', '8456327', None,
         [761, 583]),
        ('Максимум песочного', '8456329', None,
         [555, 449]),
    ],
    'Galil AR | Crimson Tsunami': [
        ('Максимум волн', '8456330', None,
         [22]),
    ],
    'M4A4 | Daybreak': [
        ('Солнце по центру', '8456336', 1,
         [2, 18, 28, 43, 52, 68, 71, 74, 111, 129, 133, 154, 155, 157, 180, 213,
          274, 293, 297, 301, 303, 306, 328, 330, 370, 399, 408, 412, 452, 456, 461, 479,
          497, 527, 561, 571, 611, 618, 635, 686, 745, 746, 753, 760, 775, 789, 808, 821,
          852, 871, 893, 908, 943, 965, 979, 996]),
    ],
    'AWP | Electric Hive': [
        ('Максимум оранжевого', '8456361', None,
         [253]),
        ('Максимум оранжевого — следующие по рейтингу', '8456361', None,
         [54, 767, 611, 697, 42, 894, 354, 835, 117, 540, 384, 143, 96, 376]),
        ('Максимум синего', '8456365', None,
         [273]),
        ('Максимум синего — следующие по рейтингу', '8456365', None,
         [436, 902, 23, 853, 262, 185, 598, 851, 385, 138]),
    ],
    '★ Sport Gloves | Ultra Violent': [
        ('Фиолетовый узор №1', '8733281', None,
         [665]),
        ('Фиолетовый узор №2', '8733305', None,
         [503]),
        ('Фиолетовый узор №3', '8733307', None,
         [908]),
        ('Бирюзовый узор №1', '8733311', None,
         [344]),
        ('Бирюзовый узор №2', '8733322', None,
         [542]),
    ],
    '★ Stiletto Knife | Scorched': [
        ('Чёрный узор, тир 1', '8800967', 1,
         [543, 791, 980]),
        ('Чёрный узор, тир 2', '8800978', 2,
         [62, 244, 266, 284, 446, 929]),
        ('Чёрный узор, тир 3', '8800979', 3,
         [11, 109, 451, 453, 513, 746]),
    ],
}

# Противоречия в подписи иллюстрации и основном списке автора.
GUIDE_URLS = {
    "AWP | POP AWP": "https://csgoskins.gg/blog/pop-awp-guide-all-rare-seed-patterns",
    "MAC-10 | Case Hardened": "https://steamcommunity.com/sharedfiles/filedetails/?l=tchinese&id=3087121918",
}
# Keep the guide's own tier. Unranked illustrations carry no implicit premium.
CATALOG["AWP | POP AWP"] = [
    ("Max White T1", "", 1, (87, 911, 636, 651, 910,)),
    ("Max White T2", "", 2, (856, 914, 834, 205,)),
    ("Max White T3", "", 3, (925, 712, 46, 422, 824,)),
    ("упражнят T1", "", 1, (340, 48, 5, 16, 770, 972,)),
    ("упражнят T2", "", 2, (578, 728, 764, 213, 858, 281, 994, 112,)),
    ("упражнят T3", "", 3, (125, 876, 632, 766, 14, 60,)),
    ("bcя Body", "", None, (382, 191, 666, 946, 518, 703, 751, 827,)),
    ("bcя Stock", "", None, (141, 73, 798, 136, 103, 324, 478, 943,)),
    ("Hж6 Body", "", None, (807, 111, 376, 211, 597, 224, 289, 70, 901, 223,)),
    ("Hж6 Stock", "", None, (179, 955, 513, 893, 906, 257, 379, 586, 762, 145, 871, 255,)),
    ("Double Hж6", "", None, (41, 897, 961, 575, 468, 639, 936, 396,)),
    ("Checkerboard T1", "", 1, (873, 780, 493, 545, 931, 761, 412, 457, 8,)),
    ("Checkerboard T2", "", 2, (930, 909, 593, 705, 448, 958, 736, 150,)),
    ("Checkerboard T3", "", 3, (590, 337, 454, 452, 988, 966, 216,)),
    ("Circle T1", "", 1, (517, 389, 566, 993, 261, 81,)),
    ("Circle T2", "", 2, (837, 510, 862, 829,)),
    ("Circle T3", "", 3, (654, 458, 533, 878,)),
    ("Curved Rainbow T1", "", 1, (403, 602, 805, 809, 473,)),
    ("Curved Rainbow T2", "", 2, (354, 941, 656, 614, 252, 976,)),
    ("Curved Rainbow T3", "", 3, (631, 332, 465, 971, 393, 372,)),
    ("Straight Rainbow", "", None, (960, 431, 491, 904, 514,)),
    ("Picasso", "", None, (344, 126, 146, 230, 649, 607, 621,)),
    ("Vertical Art T1", "", 1, (763, 93, 326, 520, 341, 348, 292, 380,)),
    ("Vertical Art T2", "", 2, (521, 742, 714, 428, 147, 793, 832, 874, 356,)),
    ("Vertical Art T3", "", 3, (664, 494, 975, 653,)),
    ("Red Sus", "", None, (206, 826, 373, 866,)),
    ("Blue Sus", "", None, (951,)),
    ("Purple Sus", "", None, (209,)),
    ("White Sus", "", None, (747, 825, 201, 981, 266, 378, 845,)),
]
CATALOG["MAC-10 | Case Hardened"] = [
    ("Blue Gem T1", "", 1, (667, 406, 239, 503, 349,)),
    ("Blue Gem T2", "", 2, (195, 251, 400, 598, 199, 807, 475, 972, 381, 345, 292, 80, 315, 414,)),
    ("Blue Gem T3", "", 3, (182, 889, 964, 95, 546, 285, 959, 147, 311, 328, 652, 570, 885, 788, 899, 358, 629, 144, 6, 222, 587, 18, 114, 34, 831, 808, 346, 41, 295, 811, 208, 309, 644, 436, 933, 108, 464, 657, 58, 72, 705, 960, 528, 858, 376, 378, 561, 19, 119, 553, 944, 241, 801, 153, 76, 523, 501, 313, 566, 871, 458, 214, 525, 880, 699, 602, 669, 369, 138, 748, 402, 390, 434, 835, 579, 633, 720, 111, 127, 604, 473, 156, 107, 658, 457, 8, 242, 10, 190, 707, 573, 185, 716, 502, 735, 117, 453, 255, 399, 751, 881, 424, 403,)),
    ("Blue Gem T4", "", 4, (203, 839, 867, 721, 141, 679, 280, 741, 430, 220, 507, 714, 866, 979, 88, 753, 306, 283, 440, 768, 293, 704, 793, 173, 586, 372, 877, 332, 316, 923, 990, 612, 164, 159, 22, 13, 356, 837, 103, 958, 206, 128, 24, 623, 709, 314, 577, 451, 442, 617, 615, 806, 819, 533, 500, 560, 513, 804, 518, 785, 445, 425, 897, 342, 398, 61, 273, 456, 931, 32, 116, 282, 176, 59, 299, 618, 764, 838, 630, 928, 829, 191, 531, 443, 613, 256, 264, 275, 250, 367, 253, 830, 180, 792, 421, 455, 429, 466, 163, 489, 715, 373, 56, 52, 847, 919, 27, 632, 279, 904, 441, 162, 894, 499, 362, 655, 78, 859, 269, 873, 672, 569, 198, 968, 746, 67, 7, 462, 703, 506, 640, 136, 922, 143, 995, 650, 118, 926, 168, 982, 583, 747, 710, 917, 778, 749, 135, 371, 913,)),
]

# CS2 Pattern Guides List (blu), Steam 3601330547. Только T1/T2 и отдельные
# авторские примеры без тира. Отсутствие тира не означает T1.
BLU = {
    "P2000 | Oceanic": (3602198533, [("Синий", [864], []), ("Полоса", [857], [534]),
                                    ("Буква M", [343], []), ("Сердце", [875], [])]),
    "P250 | Ripple": (3601603834, [("Бирюзовый", [541], [275, 341, 362])]),
    "Five-SeveN | Forest Night": (3599435872, [
        ("Синее небо", [965], [250, 774, 323]), ("Ночной целик", [435], []),
        ("Тёмный целик", [939], [572]), ("Светло-синий", [559], []),
        ("Ночь", [542], [320, 799, 903]), ("Тёмный", [], [], [322])]),
    "MAC-10 | Oceanic": (3601296847, [("Звезда", [279], [715, 225, 261, 292])]),
    "MP9 | Cobalt Paisley": (3602777897, [("Три завитка", [], [], [508])]),
    "PP-Bizon | Cobalt Halftone": (3602304841, [
        ("Бирюзовый", [470], [62, 582]), ("Минимум бирюзового", [69], [121])]),
    "Galil AR | Cold Fusion": (3599427126, [
        ("Бирюзовый знак", [711], [25]), ("Тёмный знак", [777], [769]),
        ("Светлый знак", [766], [608]), ("Несколько знаков", [], [], [718])]),
    "M4A4 | Converter": (3598725256, [("Красный магазин", [597], [944, 108, 704])]),
    "SG 553 | Night Camo": (3602732329, [("Чистый синий", [63], [998, 853])]),
    "Negev | Terrain": (3598531656, [("Горизонтальные линии", [763], [326])]),
    "Nova | Rain Station": (3602220976, [
        ("Большой круг", [558], [703]), ("Малый круг", [970], [560]),
        ("Несколько кругов", [487], [716]), ("Квадрат", [194], [973]),
        ("Несколько квадратов", [588], [320]), ("Большие квадраты", [911], [417]),
        ("Синий", [273], [488]), ("Чёрный шар", [201], [280, 568]),
        ("Круг на спуске", [931], [739])]),
    "Sawed-Off | Runoff": (3602144976, [("Blue Gem", [297], [651])]),
    "SCAR-20 | Grotto": (3602669791, [
        ("Квадрат над магазином", [806], [779]), ("Задний квадрат", [503], [596, 886]),
        ("Квадрат в центре", [902], [555]), ("Светло-синий", [3], [162, 382])]),
}

for _base, (_id, _styles) in BLU.items():
    GUIDE_URLS[_base] = f"https://steamcommunity.com/sharedfiles/filedetails/?id={_id}"
    CATALOG[_base] = [
        (f"{label} T{rank}" if rank < 3 else label, "", rank if rank < 3 else None, tuple(numbers))
        for label, *tiers in _styles for rank, numbers in enumerate(tiers, 1) if numbers
    ]

BUBBA_URL = "https://steamcommunity.com/sharedfiles/filedetails/?id=3024847977"
BUBBA = {
    "AK-47 | Case Hardened": [661, 151, 955, 321, 387, 670, 179],
    "Five-SeveN | Case Hardened": [278, 690],
    "MAC-10 | Case Hardened": [95, 19, 251, 239, 295, 748, 890, 406, 807, 199, 831],
    "★ Hydra Gloves | Case Hardened": [310, 829, 221, 71, 941, 632, 399, 392, 900, 773, 505],
    "AWP | PAW": [41, 350, 420],
    "Five-SeveN | Kami": [590, 909, 348, 662, 376, 411],
    "Galil AR | Sandstorm": [583, 761, 555, 449],
    "Glock-18 | Moonrise": [19, 31, 38, 58, 59, 66, 90, 95, 102, 109, 121, 137, 142, 165, 194, 224, 237, 268, 281, 302, 355, 385, 403, 448, 475, 484, 487, 509, 601, 617, 628, 630, 667, 694, 706, 737, 744, 769, 800, 837, 864, 913, 958, 986],
}



# Дополнения Bubba к другим источникам, без повторного присвоения тира.
BUBBA_EXTRA = {
    "MAC-10 | Case Hardened": ("Blue Gem T1", 1, (890,)),
    "Five-SeveN | Kami": ("Kami", None, (348,)),
    "Glock-18 | Moonrise": ("Звезда", None, (31, 38, 58, 59, 66, 90, 95, 102, 121,
        137, 224, 268, 281, 355, 385, 448, 484, 601, 617, 628, 630, 667, 694, 706,
        737, 744, 769, 837, 864, 913, 986)),
}
for _base, (_label, _tier, _seeds) in BUBBA_EXTRA.items():
    CATALOG.setdefault(_base, []).append(("Bubba · " + _label, "bubba", _tier, _seeds))


def linked(db, archive):
    if (all(any(g.get("url") == url for g in db.get(base, ())) for base, url in GUIDE_URLS.items())
            and all(any(g.get("url") == BUBBA_URL for g in db.get(base, ())) for base in BUBBA_EXTRA)):
        return db
    sales = (archive or {}).get("sales", {}).get("sales", {})
    return merge(db, sales, only=GUIDE_URLS.keys() | BUBBA_EXTRA.keys())


GUIDE_NOTES = {
    ("Galil AR | Phoenix Blacklight", 775): "В списке 775, под иллюстрацией 755.",
    ("★ Sport Gloves | Ultra Violent", 665): "В списке и заголовке 665, в подписи 655.",
    ("P250 | Nevermore", 923): "Два ворона.",
}

WEARS = {"Factory New": "FN", "Minimal Wear": "MW", "Field-Tested": "FT",
         "Well-Worn": "WW", "Battle-Scarred": "BS"}


def variant(name):
    """Разбирает market_hash_name, в том числе ★ StatTrak™ Stiletto Knife."""
    prefix, sep, exterior = name.rpartition(" (")
    if not sep or not exterior.endswith(")"):
        return None
    wear = WEARS.get(exterior[:-1])
    if not wear:
        return None
    kind = "normal"
    if prefix.startswith("Souvenir "):
        kind, prefix = "souvenir", prefix.removeprefix("Souvenir ")
    elif prefix.startswith(("StatTrak™ ", "★ StatTrak™ ")):
        kind, prefix = "st", prefix.replace("StatTrak™ ", "", 1)
    if prefix in CATALOG:
        return prefix, wear, kind
    return None


def merge(db, sales_by_name, *, only=None):
    """Добавляет справочник и реальные сделки CSFloat к базе, сохраняя другие источники.

    Строка sales: [seed, wear, kind, USD, дата UTC, float, timestamp UTC].
    Для оценки паттерна подходят строки архива с известными float, seed и стоимостью
    наклеек <5% цены. Дата без времени из старых агрегатов не идентифицирует сделку.
    """
    merged = dict(db or {})
    by_base = {}
    for name, rows in (sales_by_name or {}).items():
        v = variant(name)
        if v:
            base, wear, kind = v
            by_base.setdefault(base, []).append((wear, kind, rows))
    for base, definitions in CATALOG.items():
        if only and base not in only:
            continue
        existing = merged.get(base, [])
        old = {g["label"]: g for g in existing if g.get("source") == "forky"}
        groups = []
        lookup = {}
        for label, section, tier, seeds in definitions:
            group = {"label": label, "tier": tier if tier is not None else 3,
                     "guide_tier": tier, "source": "forky", "url": GUIDE_URLS.get(base, GUIDE + "#" + section),
                     "publisher": ("CSGOSKINS.GG" if base.startswith("AWP | POP AWP") else "Steam" if base in GUIDE_URLS else "Forky"),
                     "seeds": list(seeds), "sales": []}
            if section == "bubba":
                group.update(url=BUBBA_URL, publisher="Steam · Bubba")
            notes = {str(s): GUIDE_NOTES[base, s] for s in seeds if (base, s) in GUIDE_NOTES}
            if notes:
                group["notes"] = notes
            # Только собственные строки с точным временем. Другие форматы остаются
            # в исходных группах, разные продажи одного экземпляра сохраняются.
            evidence = {tuple(row) for row in old.get(label, {}).get("sales", [])
                        if len(row) == 7 and row[0] in seeds}
            groups.append((group, evidence))
            for seed in seeds:
                lookup.setdefault(seed, []).append(evidence)
        for wear, kind, rows in by_base.get(base, []):
            for row in rows:
                if len(row) < 5:
                    continue
                ts, price, fl, seed, sticker_value = row[:5]
                matches = lookup.get(seed)
                if (not matches or not ts or not price or price <= 0 or fl is None
                        or sticker_value is None or sticker_value >= price * 0.05):
                    continue
                day = datetime.fromtimestamp(ts, timezone.utc).date().isoformat()
                sale = (seed, wear, kind, price, day, fl, ts)
                for evidence in matches:
                    evidence.add(sale)
        for group, evidence in groups:
            group["sales"] = [list(row) for row in sorted(evidence, key=lambda row: (row[6], row))]
        merged[base] = [group for group, _ in groups] + [g for g in existing if g.get("source") != "forky"]
    for base, numbers in BUBBA.items():
        if base not in merged:
            continue
        selected = set(numbers)
        merged[base] = [dict(g, bubba=sorted(selected.intersection(g["seeds"])),
                             bubba_url=BUBBA_URL) if selected.intersection(g["seeds"]) else g
                        for g in merged[base]]
    return merged
