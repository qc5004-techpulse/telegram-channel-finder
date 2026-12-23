# -*- coding: utf-8 -*-
"""استخراج الأسعار من نص رسائل تليجرام (جنيه / ج.م / EGP).

الفكرة: نلقط الأرقام اللي جنبها عملة مصرية، وندعم الأرقام العربية (٠-٩)
والفواصل (1,250) والمدى (من 800 ل 1200).
"""

import re

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# جنيه / ج.م / ج م / EGP / L.E / LE
CURRENCY = r"(?:جنيه(?:اً|ا|ات)?|ج\.?\s?م\.?|EGP|L\.?E)"

NUM = r"\d{1,3}(?:[,\u066c\u060c]\d{3})+|\d+(?:[.,]\d+)?"

# رقم بعده العملة: "1250 جنيه" / "1250 ج.م" / "1200 EGP"
PRICE_AFTER = re.compile(r"(?<!\d)(" + NUM + r")\s*" + CURRENCY, re.IGNORECASE)
# العملة قبل الرقم: "جنيه 1250" / "السعر: ج.م 900"
PRICE_BEFORE = re.compile(CURRENCY + r"\s*:?\s*(" + NUM + r")(?!\d)", re.IGNORECASE)

MIN_PRICE = 5
MAX_PRICE = 5_000_000


def _to_number(raw):
    cleaned = raw.translate(ARABIC_DIGITS).replace(",", "").replace("\u066c", "").replace("\u060c", "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if value.is_integer():
        return int(value)
    return round(value, 2)


def extract_prices(text):
    """يرجع قائمة [(السعر, جزء من النص حواليه)] مرتبة وبلا تكرار."""
    if not text:
        return []
    text = str(text)
    found = {}

    for match in PRICE_AFTER.finditer(text):
        value = _to_number(match.group(1))
        if value is None:
            continue
        if MIN_PRICE <= value <= MAX_PRICE:
            found.setdefault(value, _snippet(text, match.start(), match.end()))

    for match in PRICE_BEFORE.finditer(text):
        value = _to_number(match.group(1))
        if value is None:
            continue
        if MIN_PRICE <= value <= MAX_PRICE and value not in found:
            found[value] = _snippet(text, match.start(), match.end())

    return sorted(found.items(), key=lambda item: item[0])


def _snippet(text, start, end, pad=28):
    left = max(0, start - pad)
    right = min(len(text), end + pad)
    piece = re.sub(r"\s+", " ", text[left:right]).strip()
    if left > 0:
        piece = "…" + piece
    if right < len(text):
        piece = piece + "…"
    return piece


def prices_in_range(prices, min_price=None, max_price=None):
    """يرجع الأسعار اللي جوه المدى (المدى مفتوح لو القيمة None)."""
    inside = []
    for value in prices:
        if min_price is not None and value < min_price:
            continue
        if max_price is not None and value > max_price:
            continue
        inside.append(value)
    return inside


if __name__ == "__main__":  # تجربة سريعة: python price_parser.py
    samples = [
        "تيشرت رجالي قطن ٢٥٠ جنيه والمقاسات من M ل XXL",
        "طقم صيفي كامل بـ1200 ج.م بدل 1500 جنيه",
        "من 800 ل 1200 جنيه حسب المقاس، الشحن 60 جنيه",
        "Price: 450 EGP only, call 01012345678",
        "عرض الشهر: ج.م 900 للقطعة",
    ]
    for sample in samples:
        print(sample, "->", extract_prices(sample))
