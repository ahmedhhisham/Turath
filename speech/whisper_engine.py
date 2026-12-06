
import subprocess
import re

from config import MODEL_PATH, WHISPER_CLI, THREADS


def transcribe(audio_path):

    if not MODEL_PATH.exists():
        raise FileNotFoundError(f"Model not found: {MODEL_PATH}")

    if not WHISPER_CLI.exists():
        raise FileNotFoundError(f"Whisper CLI not found: {WHISPER_CLI}")

    if not audio_path.exists():
        raise FileNotFoundError(f"Audio not found: {audio_path}")

    output_prefix = audio_path.with_suffix("")
    txt_path = audio_path.with_suffix(".txt")

    command = [
        str(WHISPER_CLI),
        "-m", str(MODEL_PATH),
        "-f", str(audio_path),
        "-l", "auto",
        "-t", str(THREADS),
        "-nt",
        "-np",
        "-otxt",
        "-of", str(output_prefix)
    ]

    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=120
    )

    logs = result.stdout + "\n" + result.stderr

    print("\n========== WHISPER DEBUG ==========")
    print("Return code:", result.returncode)

    if result.returncode != 0:
        print(logs)
        raise RuntimeError("Whisper transcription failed")

    # Read transcription first
    if txt_path.exists():
        text = txt_path.read_text(
            encoding="utf-8-sig"
        ).strip()
    else:
        text = ""

    # Detect language from Whisper logs
    detected = re.search(
        r"auto-detected language:\s*([a-z]+)",
        logs,
        re.IGNORECASE
    )

    language_code = (
        detected.group(1).lower()
        if detected else "unknown"
    )

    language_names = {
        "ar": "ar",
        "arabic": "ar",
        "en": "en",
        "english": "en"
    }

    language = language_names.get(
        language_code, "unknown"
    )

    # Fallback based on recognized text
    if language == "unknown" and text:
        if re.search(r"[\u0600-\u06FF]", text):
            language = "ar"
        elif re.search(r"[A-Za-z]", text):
            language = "en"

    print("Detected language:", language)
    print("Recognized text:", repr(text))
    print("===================================\n")

    return {
        "text": text,
        "language": language
    }
