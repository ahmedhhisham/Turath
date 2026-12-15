"""نصوص تراث: الأماكن التلاتة والردود الجاهزة.

كل النصوص هنا عربي فصحى مبسّطة + إنجليزي. تعديل أي كلام بيحصل من هنا
(وبيتزرع في قاعدة البيانات أول مرة) أو من الداتابيز مباشرة بعد كده.
"""
from __future__ import annotations

from typing import Dict, List

# label = الاسم اللي في models/labels.txt (بنفس الترتيب)
PLACES: List[Dict] = [
    {
        "slug": "ai_faculty",
        "label": "ai_faculty",
        "name_ar": "كلية الذكاء الاصطناعي",
        "name_en": "Faculty of Artificial Intelligence",
        "short_ar": (
            "دي كلية الذكاء الاصطناعي بجامعة كفر الشيخ. الكلية بتدرّس علوم الحاسب "
            "وتعلّم الآلة ومعالجة البيانات، وهدفها تخريج ناس يبنوا أنظمة ذكية تخدم البلد."
        ),
        "short_en": (
            "This is the Faculty of Artificial Intelligence at Kafr El-Sheikh University. "
            "It teaches computer science, machine learning and data science."
        ),
        "more_ar": (
            "الكلية من أول الكليات المتخصصة في الذكاء الاصطناعي في الدلتا. الطالب فيها "
            "بيدرس البرمجة وقواعد البيانات والشبكات، وبعد كده تعلّم الآلة والرؤية بالحاسب "
            "ومعالجة اللغة. وفيه مشاريع تخرّج بتتحوّل لأنظمة شغالة زي روبوت تراث اللي أنا واقف قدامك بيه."
        ),
        "more_en": (
            "It is one of the first dedicated AI faculties in the Delta. Students study "
            "programming, databases and networks, then machine learning, computer vision "
            "and natural language processing."
        ),
        "lat": 31.094200,
        "lon": 30.942100,
        "sort_order": 1,
    },
    {
        "slug": "central_building",
        "label": "central_building",
        "name_ar": "المبنى المركزي للجامعة",
        "name_en": "The University Central Building",
        "short_ar": (
            "ده المبنى المركزي للجامعة، وفيه المدرجات والقاعات الكبيرة اللي بيتم فيها "
            "المحاضرات العامة والامتحانات وأغلب أنشطة الجامعة."
        ),
        "short_en": (
            "This is the university's central building, home to the main lecture halls "
            "used for public lectures, exams and most university events."
        ),
        "more_ar": (
            "المبنى ده قلب الحياة اليومية في الجامعة: المحاضرات الكبيرة، والامتحانات، "
            "ومعارض مشاريع الطلبة. وشكل المبنى نفسه معماري حديث بيعتمد على الفتحات الواسعة "
            "عشان يدخل ضوء النهار ويقلل الحرارة جوه القاعات."
        ),
        "more_en": (
            "It is the heart of daily university life: large lectures, exams and student "
            "project exhibitions. Its design uses wide openings for daylight and natural "
            "ventilation."
        ),
        "lat": 31.095100,
        "lon": 30.943400,
        "sort_order": 2,
    },
    {
        "slug": "martyrs_column",
        "label": "martyrs_column",
        "name_ar": "عمود أسماء الشهداء",
        "name_en": "The Martyrs' Memorial Column",
        "short_ar": (
            "ده عمود أسماء الشهداء، اللي بيخلّد أسماء أبناء الجامعة اللي فقدناهم. "
            "الوقوف عنده لحظة تقدير، مش مجرد مكان في الصورة."
        ),
        "short_en": (
            "This is the martyrs' column, honouring members of the university community "
            "who lost their lives. It is a place of remembrance, not just a photo stop."
        ),
        "more_ar": (
            "العمود مكتوب عليه أسماء الشهداء من طلبة وأعضاء هيئة تدريس. الجامعة بتقف عنده "
            "في المناسبات الوطنية، وبيتحط عنده ورد في ذكرى كل اسم. الرسالة اللي بيعبّر عنها "
            "إن العلم والحياة اللي بنعيشها دلوقتي مش مجانًا."
        ),
        "more_en": (
            "The column carries the names of students and staff the university has lost. "
            "The university gathers here on national occasions to remember them."
        ),
        "lat": 31.093600,
        "lon": 30.943900,
        "sort_order": 3,
    },
]

# الردود الثابتة: key -> {lang: text}
REPLIES: Dict[str, Dict[str, str]] = {
    "greeting": {
        "ar": "أهلاً بيك! أنا تراث، مرشدك في المكان. اسألني عن أي مكان واقفين عنده، أو اضغط صورة تذكارية على الشاشة.",
        "en": "Welcome! I'm Turath, your guide here. Ask me about any place we are standing at, or tap the souvenir photo button.",
    },
    "who_are_you": {
        "ar": "أنا تراث، روبوت مرشد سياحي من صناعة فريق طلبة كلية الذكاء الاصطناعي. بمشي مسار محدد، بيعرف الأماكن بالكاميرا، وبيحكي عن تاريخها بالعربي والإنجليزي.",
        "en": "I'm Turath, a tour-guide robot built by students of the Faculty of Artificial Intelligence. I follow a surveyed route, recognise places with my camera and tell their story in Arabic and English.",
    },
    "fallback": {
        "ar": "معلش، مسمعتكش كويس. جرّب تسألني: إيه المكان ده؟ أو اضغط على الشاشة.",
        "en": "Sorry, I didn't catch that. Try asking: what is this place? Or tap the screen.",
    },
    "not_sure_place": {
        "ar": "أنا مش متأكد من المكان ده. أقدر أحكيلك عن كلية الذكاء الاصطناعي، أو المبنى المركزي، أو عمود أسماء الشهداء.",
        "en": "I'm not sure about this place. I can tell you about the Faculty of AI, the central building, or the martyrs' column.",
    },
    "crowd_wait": {
        "ar": "الطريق قدامي زحم، هستنى شوية لحد ما يخف وأكمل. تحب نروح مكان تاني؟",
        "en": "The path ahead is crowded. I'll wait a moment before continuing. Would you like another route?",
    },
    "obstacle": {
        "ar": "فيه حاجة قدامي، هوقف لحد ما الطريق يفضى.",
        "en": "Something is in my way. I'll stop until the path is clear.",
    },
    "photo_intro": {
        "ar": "تمام، خد مكانك. الصورة بعد خمس ثواني.",
        "en": "Alright, get ready. Photo in five seconds.",
    },
    "photo_done": {
        "ar": "الصورة جاهزة. امسح الكود اللي على الشاشة بصوّر الموبايل عشان تنزّلها.",
        "en": "Your photo is ready. Scan the code on the screen to download it.",
    },
    "photo_failed": {
        "ar": "معلش، الكاميرا مش جاوبت. جرّب تاني بعد لحظة.",
        "en": "Sorry, the camera didn't respond. Please try again in a moment.",
    },
    "arrived": {
        "ar": "وصلنا. خليني أحكيلك عن المكان ده.",
        "en": "We've arrived. Let me tell you about this place.",
    },
    "tour_started": {
        "ar": "يلا نبدأ الجولة. امشي ورايا.",
        "en": "Let's start the tour. Follow me.",
    },
    "tour_done": {
        "ar": "خلصنا الجولة. شكراً إنك مشيت معايا، وأتمنى تكون عرفت حاجة جديدة.",
        "en": "That's the end of the tour. Thanks for walking with me.",
    },
    "stop": {
        "ar": "تمام، وقفت.",
        "en": "Alright, stopping.",
    },
    "no_gps": {
        "ar": "إشارة الـGPS ضعيفة دلوقتي، فهستنى هنا أو نكمل بالزرار.",
        "en": "The GPS signal is weak right now, so I'll wait here or we can continue with the button.",
    },
}

# مفاتيح الردود المطلوبة - لو مفتاح ناقص في الداتابيز بياخده من هنا
REPLY_KEYS = tuple(REPLIES.keys())
