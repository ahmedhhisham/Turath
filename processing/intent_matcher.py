from processing.text_normalizer import normalize_text

INTENTS = {
    "ar": {
        "GREETING": ["السلام عليكم", "اهلا", "ازيك"],
        "INTRODUCTION": ["مين انت", "عرفني بنفسك"],
        "ARTIFACT_INFO": ["ده ايه", "ما هذا"],
        "MORE_INFO": ["احكيلي اكتر", "كمل الحكاية"]
    },
    "en": {
        "GREETING": ["hello", "hi", "good morning"],
        "INTRODUCTION": ["who are you", "introduce yourself"],
        "ARTIFACT_INFO": ["what is this", "what is this artifact"],
        "MORE_INFO": ["tell me more", "continue the story"]
    }
}

def detect_intent(text, language):

    if language not in INTENTS:
        return "UNKNOWN"

    normalized = normalize_text(text, language)

    for intent, phrases in INTENTS[language].items():
        for phrase in phrases:
            phrase = normalize_text(phrase, language)

            if normalized == phrase or phrase in normalized:
                return intent

    return "UNKNOWN"
