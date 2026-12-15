"""تحويل كلام الزائر (اللي خرج من Whisper) لنيّة معروفة.

زي ما اتفقنا: مجموعة جمل ثابتة، مطابقة بالكلمات المفتاحية، من غير أي موديل زيادة.
العربي المصري والإنجليزي الاتنين مدعومين.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Tuple

# النيّات اللي التطبيق بيعرف يرد عليها
INTENTS = (
    "greeting",
    "who_are_you",
    "what_is_this",
    "more",
    "photo",
    "next",
    "tour",
    "stop",
    "help",
    "unknown",
)

_KEYWORDS: Dict[str, List[str]] = {
    "greeting": [
        "ازيك", "ازاي حالك", "السلام عليكم", "سلام عليكم", "اهلا", "اهلين", "مرحبا",
        "صباح الخير", "مساء الخير", "هاي", "hello", "hi", "hey", "good morning", "good evening",
    ],
    "who_are_you": [
        "مين انت", "انت مين", "اسمك", "اسمك ايه", "عرف نفسك", "عرفني بنفسك", "مين تراث",
        "انت ايه", "who are you", "what is your name", "your name", "introduce yourself",
    ],
    "what_is_this": [
        "ايه ده", "ايه دا", "ايه المكان", "ايه المكان ده", "عرفني بالمكان", "عرفني علي",
        "عرفني على", "ايه الحكايه", "حكايه المكان", "المكان ده ايه", "what is this",
        "what is this place", "tell me about this", "tell me about the place", "what place",
    ],
    "more": [
        "كمل", "المزيد", "عايز اعرف اكتر", "عايز اعرف اكثر", "احكيلي اكتر", "احكيلي اكثر",
        "تفاصيل", "وبعدين", "معلومات اكتر", "more", "continue", "tell me more", "more details",
    ],
    "photo": [
        "صوره", "صورني", "عايز صوره", "خد صوره", "التقط", "صوره تذكاريه", "كاميرا",
        "photo", "picture", "take a photo", "selfie", "camera",
    ],
    "next": [
        "التالي", "المكان اللي بعده", "بعد كده", "وديني", "يلا بينا", "next", "next place",
        "move on",
    ],
    "tour": [
        "ابدا الجوله", "ابدا", "اتحرك", "امشي", "يلا", "start", "start tour", "go", "let us go",
    ],
    "stop": [
        "قف", "استنى", "اسكت", "خلاص", "بلاش", "بطل", "stop", "wait", "quiet", "silence",
    ],
    "help": ["مساعده", "ساعدني", "help", "what can you do"],
}

_ARABIC_DIACRITICS = re.compile(r"[\u0617-\u061A\u064B-\u0652\u0670\u06D6-\u06ED]")


def normalize(text: str) -> str:
    """توحيد النص: شيل التشكيل، ووحّد الألف/الياء/التاء المربوطة، وحوّل للحروف الصغيرة."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)
    text = _ARABIC_DIACRITICS.sub("", text)
    text = text.replace("\u0640", "")
    for source, target in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه"), ("ؤ", "و"), ("ئ", "ي")):
        text = text.replace(source, target)
    text = re.sub(r"[^\w\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def match(text: str) -> Tuple[str, float]:
    """بيرجع (النيّة، درجة الثقة 0..1)."""
    clean = normalize(text)
    if not clean:
        return "unknown", 0.0

    best_intent = "unknown"
    best_score = 0.0
    for intent, phrases in _KEYWORDS.items():
        score = 0.0
        for phrase in phrases:
            key = normalize(phrase)
            if not key:
                continue
            if key in clean:
                # الجملة الطويلة أقوى من الكلمة الواحدة
                score = max(score, 1.0 if " " in key else 0.6)
        if score > best_score:
            best_intent, best_score = intent, score

    return best_intent, best_score


def wants_photo(text: str) -> bool:
    return match(text)[0] == "photo"
