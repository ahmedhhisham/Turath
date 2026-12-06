# HeritageBot Voice Recognition

Offline speech recognition for Arabic and English.

Model: Whisper Tiny Multilingual, Q5_0
Language detection: Automatic
Runtime: whisper.cpp

## Setup

python -m venv .venv
.venv\Scripts\Activate.ps1

python -m pip install -r requirements.txt

## Run

python main.py

## Requirements

- whisper.cpp executable
- ggml-tiny-q5_0.bin model
- Microphone

The system records audio, detects language automatically,
transcribes speech, and identifies the visitor intent.
