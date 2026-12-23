# -*- coding: utf-8 -*-
"""بيانات وهمية للتجربة (mock mode) من غير أي حساب تليجرام حقيقي.

بتستخدمها صفحة /api/search لما MOCK_MODE تكون مفعّلة، وبتشغّل نفس منطق
فلترة السعر اللي بيشتغل على البيانات الحقيقية، فالواجهة والجدول والتصدير
يتجربوا بالكامل.
"""

import time

from price_parser import extract_prices, prices_in_range

MOCK_CHANNELS = [
    {
        "title": "مكتب هدوم شبابي - أسيوط",
        "username": "shababi_store_asuit",
        "subscribers": 18400,
        "about": "هدوم شبابي رجالي وحريمي، أسعار جملة وقطاعي، توصيل لكل المحافظات.",
        "messages": [
            "تيشرت قطن صيفي ٢٥٠ جنيه، ٣ قطع بـ 700 جنيه",
            "بنطلون جينز سليم فِت 450 جنيه",
            "عرض الأسبوع: طقم كامل 1200 ج.م بدل 1500 جنيه",
            "جاكيت شتوي 890 جنيه",
        ],
    },
    {
        "title": "أزياء الشباب - Style Men",
        "username": "style_men_eg",
        "subscribers": 92500,
        "about": "أحدث موديلات الشبابي، شحن لجميع المحافظات، الدفع عند الاستلام.",
        "messages": [
            "قميص كلاسيك 380 جنيه",
            "تيشرت أوفر سايز 300 ج.م",
            "كوتشي رياضي 950 جنيه",
            "طقم رياضي كامل 1300 جنيه شامل الشحن",
        ],
    },
    {
        "title": "هدوم بأسعار الجملة",
        "username": "gomla_clothes_eg",
        "subscribers": 43100,
        "about": "بضاعة جملة للمحلات، أقل كمية 12 قطعة، أسعار خاصة للتجار.",
        "messages": [
            "درزن تيشرتات 2400 جنيه (200 جنيه للقطعة)",
            "بنطلونات جملة 300 جنيه للقطعة، أقل كمية 12",
            "الشحن على المشتري، السعر نهائي 2400 ج.م للدرزن",
        ],
    },
    {
        "title": "مكتبة الحسيني للخدمات الإلكترونية",
        "username": "elhosseiny_services",
        "subscribers": 3120,
        "about": "خدمات إلكترونية وأبحاث وطباعة، أسعار مناسبة للطلبة.",
        "messages": [
            "طباعة ملونة 3 جنيه للورقة",
            "بحث جاهز 150 جنيه",
            "تصميم فيديو 600 جنيه",
        ],
    },
    {
        "title": "سوق الهدوم المستعملة - كيلو",
        "username": "kilo_clothes_market",
        "subscribers": 22750,
        "about": "هدوم مستعملة بالكيلو، بالات مستوردة، أسعار مغرية.",
        "messages": [
            "الكيلو 220 جنيه، 5 كيلو بـ 1000 جنيه",
            "بالة كاملة 30 كيلو بـ 5500 جنيه",
        ],
    },
    {
        "title": "أطفال - ملابس وأحذية",
        "username": "kids_wear_eg",
        "subscribers": 15780,
        "about": "ملابس أطفال من سن 2 لـ 12 سنة، خامات قطن.",
        "messages": [
            "طقم أطفال 260 جنيه",
            "3 أطقم بـ 700 جنيه",
            "جاكيت أطفال 420 ج.م",
        ],
    },
    {
        "title": "ترند الشباب - Trend",
        "username": "trend_youth_store",
        "subscribers": 63400,
        "about": "كل جديد في عالم الموضة الشبابية، أسعار من 400 جنيه.",
        "messages": [
            "هودي أوفر سايز 750 جنيه",
            "تيشرت مطبوع 320 جنيه",
            "بنطلون واسع 620 ج.م",
        ],
    },
    {
        "title": "مكتب هدوم شبابي - المنصورة",
        "username": "shababi_mansoura",
        "subscribers": 5410,
        "about": "محل هدوم شبابي في المنصورة، استلام من المحل أو توصيل.",
        "messages": [
            "تيشرت 180 جنيه",
            "قميص 320 جنيه",
            "بدلة رسمية 2200 جنيه",
        ],
    },
    {
        "title": "عروض وتخفيضات مصر",
        "username": "offers_masr",
        "subscribers": 128900,
        "about": "كل العروض والتخفيضات في مكان واحد.",
        "messages": [
            "خصم 50% على الملابس في مول X",
            "كوبون 100 جنيه لأول طلب",
        ],
    },
    {
        "title": "هدوم شبابي - إسكندرية",
        "username": "shababi_alex",
        "subscribers": 8730,
        "about": "أحدث الموديلات الشبابية في إسكندرية، أسعار تبدأ من 200 جنيه.",
        "messages": [
            "تيشرت 200 جنيه",
            "شورت 250 جنيه",
            "طقم صيفي 850 جنيه",
        ],
    },
    {
        "title": "أكاديمية تعليم الخياطة",
        "username": "sewing_academy",
        "subscribers": 12900,
        "about": "كورسات خياطة وتفصيل للمبتدئين، شهادات معتمدة.",
        "messages": [
            "كورس الخياطة 1500 جنيه، مدة شهر",
            "كورس التفصيل 2000 جنيه",
        ],
    },
    {
        "title": "جروب بيع وشراء أسيوط",
        "username": "asuit_buy_sell",
        "subscribers": 34600,
        "about": "جروب عام لبيع وشراء أي حاجة في أسيوط.",
        "messages": [
            "غسالة مستعملة 3000 جنيه",
            "موبايل مستعمل 4500 جنيه",
        ],
    },
]


def mock_search(keyword, min_price=None, max_price=None, max_channels=20, delay=0.0, **_):
    """يرجّع نفس شكل نتيجة البحث الحقيقي، بفلترة كلمة مفتاحية ومدى سعر."""
    keyword = (keyword or "").strip()
    channels = MOCK_CHANNELS
    if keyword:
        channels = [
            ch for ch in channels
            if keyword in ch["title"] or keyword in ch["about"]
            or any(keyword in m for m in ch["messages"])
        ]

    results = []
    for channel in channels[:max_channels]:
        if delay:
            time.sleep(min(delay, 0.4))
        prices = []
        samples = []
        for message in channel["messages"]:
            for value, snippet in extract_prices(message):
                if value not in prices:
                    prices.append(value)
                if len(samples) < 3 and snippet not in [s["text"] for s in samples]:
                    samples.append({"price": value, "text": snippet})
        prices.sort()
        matched = prices_in_range(prices, min_price, max_price)
        results.append({
            "title": channel["title"],
            "username": channel["username"],
            "link": "https://t.me/" + channel["username"],
            "subscribers": channel["subscribers"],
            "about": channel["about"],
            "prices": prices,
            "samples": samples,
            "matched_prices": matched,
            "status": "match" if matched else ("no_range" if prices else "no_price"),
            "messages_scanned": len(channel["messages"]),
        })

    order = {"match": 0, "no_range": 1, "no_price": 2}
    results.sort(key=lambda item: (order[item["status"]], -item["subscribers"]))
    return results


# نصوص إضافية شبه مكرّرة (زي البوستات المنسوخة بين القنوات) عشان تاب
# «ابحث عن نص» يبان فيه فرق واضح بين تطابق قوي وكلام مشابه.
MOCK_EXTRA_TEXTS = [
    ("ترند الشباب - Trend", "عرض الأسبوع: طقم كامل 1250 ج.م بدل 1500 جنيه - شحن مجاني"),
    ("أزياء الشباب - Style Men", "عرض الأسبوع : طقم كامل 1200 جنيه بدل 1500 جنيه"),
    ("هدوم بأسعار الجملة", "طقم كامل 1150 جنيه بدل 1450 جنيه، الكمية محدودة"),
    ("هدوم شبابي - إسكندرية", "طقم صيفي كامل 850 جنيه، مقاسات من M لـ XXL"),
]


def _mock_message_pool():
    pool = []
    for channel in MOCK_CHANNELS:
        for message in channel["messages"]:
            pool.append((channel["title"], channel, message))
    for title, text in MOCK_EXTRA_TEXTS:
        channel = next((ch for ch in MOCK_CHANNELS if ch["title"] == title), None)
        if channel:
            pool.append((title, channel, text))
    return pool


def mock_text_search(text, max_channels=30, delay=0.0, limit=100, **_):
    """نسخة تجريبية من البحث عن نص، بنفس شكل نتيجة البحث الحقيقي."""
    from text_utils import build_queries, similarity, verdict

    if delay:
        time.sleep(min(delay, 0.4))

    pool = _mock_message_pool()
    collected = {}
    for title, channel, message in pool:
        score = similarity(text, message)
        key = channel["username"]
        entry = collected.get(key)
        if entry is None:
            collected[key] = {
                "title": channel["title"],
                "username": channel["username"],
                "link": "https://t.me/" + channel["username"],
                "score": round(score, 3),
                "verdict": verdict(score),
                "matches": 1,
                "snippet": message,
                "date": "2026-12-22T18:30:00+00:00",
            }
        else:
            entry["matches"] += 1
            if score > entry["score"]:
                entry.update({
                    "score": round(score, 3),
                    "verdict": verdict(score),
                    "snippet": message,
                    "date": "2026-12-22T18:30:00+00:00",
                })

    results = sorted(collected.values(), key=lambda row: (-row["score"], -row["matches"]))
    results = [row for row in results if row["score"] >= 0.35][:int(max_channels)]
    queries = build_queries(text)
    return {"query": queries[0] if queries else text, "results": results, "messages_scanned": len(pool)}
