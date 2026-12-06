from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

MODEL_PATH = BASE_DIR / "models" / "ggml-tiny-q5_0.bin"
WHISPER_CLI = BASE_DIR / "whisper.cpp" / "build" / "bin" / "Release" / "whisper-cli.exe"

RECORDINGS_DIR = BASE_DIR / "audio" / "recordings"

SAMPLE_RATE = 16000
CHANNELS = 1
MAX_RECORDING_SECONDS = 8
THREADS = 2
