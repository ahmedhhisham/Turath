
from audio.recorder import record_audio
from speech.whisper_engine import transcribe
from processing.intent_matcher import detect_intent


def main():

    print("\n=== HeritageBot Voice System ===")
    print("Supported languages: Arabic and English")
    print("Language detection: Automatic\n")

    input("Press Enter to start recording...")

    try:
        # Step 1: Record audio
        print("\n[1] Recording...")
        audio_path = record_audio()

        # Step 2: Speech-to-Text
        print("\n[2] Transcribing...")
        result = transcribe(audio_path)

        text = result["text"].strip()
        language = result["language"]

        print("\n========== RESULTS ==========")
        print("Recognized Text:", text)
        print("Detected Language:", language)

        # Step 3: Validate transcription
        if not text:
            print("\nNo speech was recognized.")
            print("Please try recording again.")
            return

        if language not in ("ar", "en"):
            print("\nLanguage not supported or not detected.")
            print("Please try again in Arabic or English.")
            return

        # Step 4: Intent Detection
        print("\n[3] Detecting Intent...")
        intent = detect_intent(text, language)

        print("Detected Intent:", intent)
        print("==============================\n")

    except Exception as error:
        print("\nERROR:", error)


if __name__ == "__main__":
    main()
