import sounddevice as sd
from scipy.io.wavfile import write
from config import SAMPLE_RATE, CHANNELS, MAX_RECORDING_SECONDS, RECORDINGS_DIR

def record_audio():

    RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)

    print("Recording started. Speak now...")

    audio = sd.rec(
        int(MAX_RECORDING_SECONDS * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=CHANNELS,
        dtype="int16"
    )

    sd.wait()

    path = RECORDINGS_DIR / "question.wav"
    write(str(path), SAMPLE_RATE, audio)

    print("Recording saved:", path)

    return path
