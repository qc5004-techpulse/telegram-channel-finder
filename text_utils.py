# -*- coding: utf-8 -*-
"""تجهيز النص العربي: تنظيف + تشابه + اختيار جملة البحث.

بنستخدمها في تاب «ابحث عن نص» عشان نعرف النص ده جاي من أنهي قناة،
أو أقرب قناة كلامها شبهه.
"""

import re
from difflib import SequenceMatcher

ARABIC_DIACRITICS = re.compile(r"[\u0610-\u061A\u064B-\u065F\u0670\u06D6-\u06ED]")
TATWEEL = "\u0640"
URL_RE = re.compile(r"(https?://\S+|www\.\S+|t\.me/\S+)", re.IGNORECASE)
MENTION_RE = re.compile(r"@\w+")
NON_WORD = re.compile(r"[^\w\s\u0600-\u06FF]")
SPACES = re.compile(r"\s+")
SENTENCE_SPLIT = re.compile(r"[\n!?\u061f\u061b,\u060c]+|\.\s+")
# كلمات عملة أو حشو مش مفيدة في البحث
NOISE_TOKENS = {"ج", "م", "جم", "جنيه", "جنيها", "egp", "le", "سعر", "السعر", "فقط", "بدل"}


def normalize(text):
    """توحيد النص: نشيل التشكيل والرموز ونوحّد الحروف المتشابهة."""
    if not text:
        return ""
    value = str(text)
    value = URL_RE.sub(" ", value)
    value = MENTION_RE.sub(" ", value)
    value = value.replace(TATWEEL, "")
    value = ARABIC_DIACRITICS.sub("", value)
    value = value.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    value = value.replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    value = value.replace("ة", "ه")
    value = NON_WORD.sub(" ", value)
    value = SPACES.sub(" ", value)
    return value.strip().lower()


def similarity(text_a, text_b):
    """نسبة تشابه من 0 لـ 1 (1 = نفس النص)."""
    a = normalize(text_a)
    b = normalize(text_b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) > 15 and a in b:
        return 0.99
    if len(b) > 15 and b in a:
        return 0.97
    return SequenceMatcher(None, a, b).ratio()


def build_queries(text, lengths=(8, 5, 3)):
    """يرجع استعلامات جاهزة للبحث، من الأطول للأقصر، من غير كلمات العملة والحشو."""
    clean = normalize(text)
    if not clean:
        return []

    sentences = [s for s in SENTENCE_SPLIT.split(str(text)) if len(normalize(s).split()) >= 2]
    source = max(sentences, key=lambda s: len(normalize(s).split())) if sentences else text

    tokens = [tok for tok in normalize(source).split() if tok not in NOISE_TOKENS]
    if not tokens:
        tokens = clean.split()

    queries = []
    for length in lengths:
        candidate = " ".join(tokens[:length])
        if candidate and candidate not in queries and len(candidate.split()) >= 2:
            queries.append(candidate)
    return queries[:3]


def verdict(score):
    """تقييم عربي لنسبة التشابه."""
    if score >= 0.97:
        return "exact"
    if score >= 0.85:
        return "strong"
    if score >= 0.6:
        return "similar"
    return "far"


VERDICT_LABELS = {
    "exact": "النص نفسه",
    "strong": "مطابقة قوية",
    "similar": "كلام مشابه",
    "far": "بعيد",
}


if __name__ == "__main__":  # python text_utils.py
    sample = "عرض الأسبوع: طقم كامل 1200 ج.م بدل 1500 جنيه"
    print(build_queries(sample))
    print(similarity(sample, "عرض الاسبوع طقم كامل 1200 جنيه بدل 1500 جنيه"))
    print(similarity(sample, "تيشرت قطن صيفي 250 جنيه"))
