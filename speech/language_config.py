SUPPORTED_LANGUAGES = ["ar", "en"]

def validate_language(language):
    if language not in SUPPORTED_LANGUAGES:
        return "unknown"
    return language
