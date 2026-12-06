
import sounddevice as sd
from scipy.io.wavfile import write
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
TEST_DIR = BASE_DIR / "tests" / "test_audio"

SAMPLE_RATE = 16000
DURATION = 8

english_sentences = [
    "Hello, how are you?",
    "Tell me about this museum.",
    "What is the history of this place?",
    "Can you explain this ancient statue?",
    "Who built this monument?",
    "How old is this artifact?",
    "What was this object used for?",
    "Can you tell me more about ancient Egypt?",
    "Where can I find the entrance?",
    "Where is the nearest restroom?",
    "Please repeat that information.",
    "I want to know more about this artifact.",
    "Can you take a picture for me?",
    "Thank you for your help.",
    "Goodbye, see you again."
]

arabic_sentences = [
    "أهلاً، إزيك؟",
    "ممكن تعرفني على المتحف؟",
    "إيه تاريخ المكان ده؟",
    "ممكن تشرحلي التمثال ده؟",
    "مين اللي بنى الأثر ده؟",
    "الأثر ده عمره كام سنة؟",
    "إيه استخدام القطعة الأثرية دي؟",
    "احكيلي عن الحضارة المصرية القديمة.",
    "فين مدخل المتحف؟",
    "فين أقرب دورة مياه؟",
    "ممكن تعيد المعلومة تاني؟",
    "عايز أعرف تفاصيل أكتر عن القطعة دي.",
    "ممكن تاخدلي صورة؟",
    "شكراً على مساعدتك.",
    "مع السلامة، أشوفك تاني."
]


def record_group(language, sentences, prefix):
    folder = TEST_DIR / language
    folder.mkdir(parents=True, exist_ok=True)

    print(f"\n===== {language.upper()} =====")

    for i, sentence in enumerate(sentences, 1):
        filename = folder / f"{prefix}_{i:02d}.wav"

        if filename.exists():
            answer = input(
                f"{filename.name} exists. Record again? (y/n): "
            ).strip().lower()

            if answer != "y":
                continue

        print(f"\nSentence {i}/15:")
        print(sentence)

        input("Press Enter when ready...")

        print("Recording... Speak now!")

        audio = sd.rec(
            int(DURATION * SAMPLE_RATE),
            samplerate=SAMPLE_RATE,
            channels=1,
            dtype="int16"
        )

        sd.wait()
        write(str(filename), SAMPLE_RATE, audio)

        print(f"Saved: {filename}")


def main():
    print("HeritageBot Audio Test Recorder")
    print("Each recording lasts 8 seconds.")

    record_group("english", english_sentences, "en")
    record_group("arabic", arabic_sentences, "ar")

    print("\nAll recordings completed!")


if __name__ == "__main__":
    main()
