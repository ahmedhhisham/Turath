
import csv
from pathlib import Path

from speech.whisper_engine import transcribe
from record_test_sentences import (
    english_sentences,
    arabic_sentences
)

BASE_DIR = Path(__file__).resolve().parent
AUDIO_DIR = BASE_DIR / "tests" / "test_audio"
RESULTS_FILE = BASE_DIR / "tests" / "test_results.csv"


def normalize(text):
    return " ".join(text.lower().strip().split())


def edit_distance(reference, hypothesis):
    previous = list(range(len(hypothesis) + 1))

    for i, ref_char in enumerate(reference, start=1):
        current = [i]

        for j, hyp_char in enumerate(hypothesis, start=1):
            cost = 0 if ref_char == hyp_char else 1

            current.append(min(
                current[-1] + 1,
                previous[j] + 1,
                previous[j - 1] + cost
            ))

        previous = current

    return previous[-1]


def calculate_wer(reference, hypothesis):
    ref = normalize(reference).split()
    hyp = normalize(hypothesis).split()

    if not ref:
        return 0.0 if not hyp else 1.0

    return edit_distance(ref, hyp) / len(ref)


def calculate_cer(reference, hypothesis):
    ref = normalize(reference)
    hyp = normalize(hypothesis)

    if not ref:
        return 0.0 if not hyp else 1.0

    return edit_distance(ref, hyp) / len(ref)


def main():
    test_groups = [
        ("english", "en", english_sentences, "en"),
        ("arabic", "ar", arabic_sentences, "ar")
    ]

    rows = []
    total = 0
    correct_language = 0
    exact_matches = 0
    total_wer = 0
    total_cer = 0

    print("\nHERITAGEBOT - SPEECH RECOGNITION EVALUATION")
    print("=" * 55)

    for folder_name, expected_language, sentences, prefix in test_groups:

        for index, expected_text in enumerate(sentences, start=1):
            filename = f"{prefix}_{index:02d}.wav"
            audio_path = AUDIO_DIR / folder_name / filename

            total += 1

            print(f"\n[{total}/30] Testing {filename}")

            if not audio_path.exists():
                print("ERROR: Audio file not found.")
                continue

            try:
                result = transcribe(audio_path)

                recognized_text = result["text"]
                detected_language = result["language"]

                language_ok = (
                    detected_language == expected_language
                )

                exact_match = (
                    normalize(expected_text)
                    == normalize(recognized_text)
                )

                wer = calculate_wer(
                    expected_text, recognized_text
                )

                cer = calculate_cer(
                    expected_text, recognized_text
                )

                if language_ok:
                    correct_language += 1

                if exact_match:
                    exact_matches += 1

                total_wer += wer
                total_cer += cer

                rows.append({
                    "audio_file": filename,
                    "expected_language": expected_language,
                    "detected_language": detected_language,
                    "expected_text": expected_text,
                    "recognized_text": recognized_text,
                    "language_correct": language_ok,
                    "exact_match": exact_match,
                    "WER": round(wer, 4),
                    "CER": round(cer, 4),
                    "status": "OK"
                })

                print("Detected:", detected_language)
                print("Text:", recognized_text)
                print("Language correct:", language_ok)
                print("Exact match:", exact_match)

            except Exception as error:
                print("ERROR:", error)

                rows.append({
                    "audio_file": filename,
                    "expected_language": expected_language,
                    "detected_language": "error",
                    "expected_text": expected_text,
                    "recognized_text": "",
                    "language_correct": False,
                    "exact_match": False,
                    "WER": "",
                    "CER": "",
                    "status": str(error)
                })

    RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)

    columns = [
        "audio_file",
        "expected_language",
        "detected_language",
        "expected_text",
        "recognized_text",
        "language_correct",
        "exact_match",
        "WER",
        "CER",
        "status"
    ]

    with open(
        RESULTS_FILE,
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as file:

        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)

    successful = [
        row for row in rows if row["status"] == "OK"
    ]

    tested = len(successful)

    print("\n" + "=" * 55)
    print("FINAL EVALUATION RESULTS")
    print("=" * 55)

    if tested:
        language_accuracy = (
            sum(row["language_correct"] for row in successful)
            / tested
        ) * 100

        exact_accuracy = (
            sum(row["exact_match"] for row in successful)
            / tested
        ) * 100

        average_wer = sum(
            row["WER"] for row in successful
        ) / tested

        average_cer = sum(
            row["CER"] for row in successful
        ) / tested

        print(f"Successful tests: {tested}/30")
        print(f"Language detection accuracy: {language_accuracy:.2f}%")
        print(f"Exact transcription match: {exact_accuracy:.2f}%")
        print(f"Average WER: {average_wer:.4f}")
        print(f"Average CER: {average_cer:.4f}")

    else:
        print("No successful tests. Check Whisper configuration.")

    print(f"\nResults saved to: {RESULTS_FILE}")


if __name__ == "__main__":
    main()
