#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HeritageBot / Turath (تراث) -- laptop webcam test (v2, winsound audio)
======================================================================

What this does
--------------
Opens the laptop camera. When it is sure it is looking at one of the three
buildings, it plays that building's narration recording (Arabic by default).

This is the laptop version, so it uses normal TensorFlow instead of the
Pi-only tflite_runtime, and it does not touch any GPIO pins. The Pi version
can reuse the same model.tflite and labels.txt.

Sound uses winsound from the Python standard library, so there is nothing
extra to install for audio. winsound is Windows only, which is fine here.

Files needed in the same folder as this script
----------------------------------------------
    laptop_test.py      <- this file
    model.tflite        <- written by the training script
    labels.txt          <- one label per line, same order as the model
    label_map.csv       <- optional, from the package (label -> audio file)
    audio/
        faculty_of_ai_ar.wav
        central_building_ar.wav
        martyrs_memorial_ar.wav
        not_sure_ar.txt     <- optional text to print when it is unsure

Run
---
    pip install tensorflow opencv-python pillow numpy
    python laptop_test.py

Press q or Esc in the preview window to stop.

Packages used: tensorflow, opencv-python, pillow, numpy.
Sound: winsound (standard library, Windows).
"""

from __future__ import annotations

import csv
import os
import sys
import time
import wave
from pathlib import Path

# TensorFlow is very chatty on Windows, keep only real errors
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

# ---------------------------------------------------------------------------
# 0. SETTINGS -- the only block you normally need to touch
# ---------------------------------------------------------------------------
CAMERA_INDEX = 0            # 0 = the built-in webcam, try 1 for a USB camera

LANG = "ar"                 # "ar" = Arabic narration, "en" = English
AUDIO_DIR = "audio"         # recordings folder, relative to this file

IMG_SIZE = 224              # the size the model was trained on
LETTERBOX_FILL = 114        # grey padding, the same grey as the training images

# The model is only announced when it is this sure AND clearly ahead of the
# second guess. These are starting points, not proven numbers: the model never
# saw "other" photos, so it can be confident about a wrong thing.
CONF_THRESHOLD = 0.90
MARGIN = 0.20

SMOOTH_WINDOW = 5           # look at the last 5 frames
SMOOTH_NEED = 4             # 4 of them must agree before it speaks
REPEAT_COOLDOWN = 20.0      # do not repeat the same building within 20 seconds

# Older copies of the package named the same recordings differently. When
# <label>_<lang>.wav is not there, these older names are tried.
AUDIO_ALIASES = {
    "central_building": ["conference_center", "central_library_conference_center"],
    "faculty_of_ai": ["ai_faculty", "faculty_ai"],
    "martyrs_memorial": ["memorial", "martyrs"],
}

HERE = Path(__file__).resolve().parent     # the folder this script lives in


# ---------------------------------------------------------------------------
# 1. SMALL HELPERS
# ---------------------------------------------------------------------------
def setup_console():
    """Let a Windows console show Arabic text instead of crashing on it."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def safe_print(text=""):
    """print() that never crashes on a console that cannot show Arabic."""
    try:
        print(text)
    except UnicodeEncodeError:
        enc = sys.stdout.encoding or "ascii"
        print(str(text).encode(enc, "replace").decode(enc, "replace"))


def read_labels(path: Path):
    """labels.txt -> a list of labels, in the model's output order."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    return [line.strip() for line in lines if line.strip()]


def read_csv_rows(path: Path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def letterbox_rgb(rgb, size=IMG_SIZE, fill=LETTERBOX_FILL):
    """Aspect-preserving resize with grey padding.

    The training images were built as: long side -> 512, centred on a grey
    (114,114,114) square. A camera frame is not square, so we repeat that
    padding here. Without it the model sees a stretched picture and gets
    confused, which looks like a bad model but is really a preprocessing bug.
    """
    import numpy as np
    from PIL import Image

    arr = np.asarray(rgb, dtype=np.uint8)
    h, w = arr.shape[:2]
    scale = size / float(max(h, w))
    nh, nw = max(1, int(round(h * scale))), max(1, int(round(w * scale)))
    small = np.asarray(Image.fromarray(arr).resize((nw, nh), Image.LANCZOS))
    canvas = np.full((size, size, 3), fill, dtype=np.uint8)
    top, left = (size - nh) // 2, (size - nw) // 2
    canvas[top:top + nh, left:left + nw] = small
    return canvas


def load_label_map(path: Path):
    """label -> row from label_map.csv. Empty dict if the file is not there."""
    out = {}
    if path.is_file():
        for row in read_csv_rows(path):
            label = (row.get("label") or "").strip()
            if label:
                out[label] = row
    return out


def find_audio(label, row, audio_dir: Path, lang: str):
    """Return (path_or_None, how_it_was_found).

    Order: the path written in label_map.csv, then <label>_<lang>.wav, then the
    older names in AUDIO_ALIASES, then any file whose name looks like it.
    """
    declared = ((row or {}).get(f"audio_{lang}") or "").strip()
    if declared:
        for cand in (HERE / declared, audio_dir / Path(declared).name):
            if cand.is_file():
                return cand, "label_map.csv"

    stems = [label] + AUDIO_ALIASES.get(label, [])
    for stem in stems:
        cand = audio_dir / f"{stem}_{lang}.wav"
        if cand.is_file():
            return cand, ("exact name" if stem == label else f"older name {cand.name}")

    if audio_dir.is_dir():
        for stem in stems:
            hits = sorted(p for p in audio_dir.glob(f"{stem}*{lang}*.wav"))
            if hits:
                return hits[0], "similar name"
    return None, "missing"


def wav_duration(path: Path) -> float:
    """Length of a WAV file in seconds, read from its header.

    winsound gives no "is it still playing" answer, so this is how we know how
    long a clip blocks the speaker. 0.0 means the file is not a readable WAV.
    """
    try:
        with wave.open(str(path), "rb") as w:
            rate = w.getframerate() or 0
            if rate <= 0:
                return 0.0
            return w.getnframes() / float(rate)
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------
# 2. THE MODEL
# ---------------------------------------------------------------------------
def make_interpreter(model_path: Path):
    """Create the TFLite interpreter, with a clear message if TF is missing."""
    try:
        from tflite_runtime.interpreter import Interpreter   # used on the Pi later
        return Interpreter(model_path=str(model_path), num_threads=2)
    except ImportError:
        pass

    print("[i] loading TensorFlow (a few seconds the first time)...")
    try:
        from tensorflow.lite import Interpreter
    except ImportError:
        try:
            from tensorflow.lite.python.interpreter import Interpreter
        except Exception:
            print("[x] TensorFlow is not installed.")
            print("    Open cmd in this folder and run:  pip install tensorflow")
            sys.exit(1)
    return Interpreter(model_path=str(model_path), num_threads=2)


class Predictor:
    """Runs model.tflite on one frame and returns a probability per label."""

    def __init__(self, model_path: Path, labels_path: Path):
        import numpy as np

        self.np = np
        self.interp = make_interpreter(model_path)
        try:
            self.interp.allocate_tensors()
        except Exception as exc:
            print(f"[x] model.tflite could not be used: {exc}")
            print("    Check the file is really model.tflite and not a .zip or a .txt.")
            sys.exit(1)

        self.input = self.interp.get_input_details()[0]
        self.output = self.interp.get_output_details()[0]
        self.labels = read_labels(labels_path)

        shape = [int(v) for v in self.input["shape"]]
        self.size = shape[1] if len(shape) == 4 else IMG_SIZE

        n_out = int(np.prod(self.output["shape"]))
        if n_out != len(self.labels):
            print(f"[x] labels.txt has {len(self.labels)} labels but the model gives {n_out} numbers.")
            print("    They must match, in the same order. Use the labels.txt that was")
            print("    written next to this model by the training script.")
            sys.exit(1)

    def predict(self, frame_bgr):
        """frame_bgr: an OpenCV frame. Returns one probability per label."""
        np = self.np
        # OpenCV gives BGR, the model was trained on RGB. Skipping this flip is
        # the classic silent accuracy killer.
        rgb = frame_bgr[:, :, ::-1]
        square = letterbox_rgb(rgb, self.size)

        x = square.astype(np.float32) / 255.0          # 0-255 -> 0.0-1.0
        x = np.expand_dims(x, 0)

        dtype = self.input["dtype"]
        if dtype == np.uint8:
            x = (x * 255).astype(np.uint8)
        elif dtype == np.int8:
            scale, zero = self.input["quantization"]
            x = (x / (scale or 1.0) + zero).astype(np.int8)
        else:
            x = x.astype(np.float32)

        self.interp.set_tensor(self.input["index"], x)
        self.interp.invoke()
        return self.interp.get_tensor(self.output["index"])[0].astype(np.float32)


def decide(probs, labels, threshold=CONF_THRESHOLD, margin=MARGIN):
    """(label_or_None, top_probability). None means "not sure".

    There is no "other" class in the data, so this gate is the only thing
    standing between the robot and a confident wrong story.
    """
    order = sorted(range(len(probs)), key=lambda i: -probs[i])
    top = order[0]
    runner = probs[order[1]] if len(order) > 1 else 0.0
    if probs[top] < threshold or (probs[top] - runner) < margin:
        return None, float(probs[top])
    return labels[top], float(probs[top])


class Smoother:
    """One lucky frame must not start a narration: SMOOTH_NEED of the last
    SMOOTH_WINDOW frames have to agree."""

    def __init__(self, window=SMOOTH_WINDOW, need=SMOOTH_NEED):
        self.window = window
        self.need = need
        self.hist = []
        self.last_confirmed = None

    def update(self, label):
        """Returns (confirmed_label_or_None, how_many_frames_agree)."""
        self.hist.append(label)
        if len(self.hist) > self.window:
            self.hist.pop(0)

        counts = {}
        for lab in self.hist:
            if lab is not None:
                counts[lab] = counts.get(lab, 0) + 1
        if not counts:
            self.last_confirmed = None
            return None, 0

        best = max(counts, key=counts.get)
        votes = counts[best]

        if len(self.hist) < self.window:
            return None, votes
        if votes >= self.need:
            if best != self.last_confirmed:
                self.last_confirmed = best
                return best, votes
            return None, votes
        self.last_confirmed = None
        return None, votes


# ---------------------------------------------------------------------------
# 3. THE AUDIO (winsound, standard library)
# ---------------------------------------------------------------------------
class Narrator:
    """Plays the recording for a label, one clip at a time.

    winsound.PlaySound with SND_ASYNC returns immediately and cannot tell us
    when it finished, so each clip's length is read from its WAV header at
    startup and kept. That length is what stops a second clip from starting on
    top of the first one.
    """

    def __init__(self, labels, label_map, audio_dir: Path, lang=LANG, log=safe_print):
        self.lang = lang
        self.log = log
        self.audio_dir = audio_dir
        self.paths = {}          # label -> Path or None
        self.status = {}         # label -> how it was found / why it is missing
        self.durations = {}      # label -> seconds, from the WAV header
        self.playable = set()    # labels with a file that can actually be played
        self.last_played = {}    # label -> time we last started it
        self.busy_until = 0.0    # do not start anything before this time
        self.warned = set()      # so a repeated audio error is printed once

        text_path = audio_dir / f"not_sure_{lang}.txt"
        self.not_sure_text = text_path.read_text(encoding="utf-8").strip() if text_path.is_file() else None

        # ---- find the files and measure them (works even with no sound) ----
        for label in labels:
            path, how = find_audio(label, label_map.get(label), audio_dir, lang)
            self.paths[label] = path
            if path is None:
                self.status[label] = "missing"
                continue
            seconds = wav_duration(path)
            self.durations[label] = seconds
            if seconds <= 0.0:
                self.status[label] = "unreadable"
                continue
            self.status[label] = how
            self.playable.add(label)

        # ---- the sound backend: winsound exists on Windows only ----
        self.winsound = None
        try:
            import winsound
            self.winsound = winsound
            self.backend_label = "winsound (Windows system player)"
        except ImportError:
            self.backend_label = "none (winsound is Windows only, stories will be printed)"
            self.log("[!] winsound is not available here, so there will be no sound.")
            self.log("    The stories will be printed in the console instead.")

    # -- small helpers ------------------------------------------------------
    def warn_once(self, message):
        """Print an audio problem once, not on every frame."""
        if message not in self.warned:
            self.warned.add(message)
            self.log(f"[!] {message}")

    def print_story(self, label, why=None):
        """Fallback when there is nothing to play: print instead of crashing."""
        if label is None:
            if self.not_sure_text:
                self.log("    >> not sure: " + self.not_sure_text)
            else:
                self.log(f"    >> not sure (no audio/not_sure_{self.lang}.txt either)")
            return
        if why is None:
            self.log(f"    >> {label}: no recording found, nothing to play")
            self.log(f"       expected {self.audio_dir.name}/<label>_{self.lang}.wav")
        else:
            self.log(f"    >> {label}: {why}, so no audio")

    # -- public API ---------------------------------------------------------
    def say(self, label):
        """Announce a building. Returns True if a clip really started."""
        now = time.time()
        if self.winsound is None:                # no sound backend at all
            self.print_story(label, why="there is no sound backend on this machine")
            return False
        if now < self.busy_until:
            return False                         # the previous clip is still playing
        if now - self.last_played.get(label, 0.0) < REPEAT_COOLDOWN:
            return False                         # said this one a moment ago

        path = self.paths.get(label)
        if path is None:
            self.print_story(label)              # missing file: print, do not crash
            self.last_played[label] = now
            return False
        if label not in self.playable:
            self.print_story(label, why=f"{path.name} could not be read as a WAV file")
            self.last_played[label] = now
            return False

        try:
            self.winsound.PlaySound(
                str(path),
                self.winsound.SND_FILENAME | self.winsound.SND_ASYNC,
            )
        except Exception as exc:
            # No audio device, unsupported file, driver problem: say it once and
            # keep recognising, so the demo still shows the labels on screen.
            self.warn_once(f"sound did not start for {path.name} ({exc})")
            self.print_story(label, why="the sound could not be played")
            self.last_played[label] = now
            return False

        seconds = self.durations.get(label, 0.0)
        self.busy_until = now + max(0.5, seconds)
        self.last_played[label] = now
        self.log(f"    >> playing {path.name}  ({seconds:.1f} s)")
        return True

    def stop(self):
        """Stop any clip that is still playing. Best effort only: SND_PURGE is
        not supported on modern Windows, so a failure here is normal."""
        self.busy_until = 0.0
        if self.winsound is None:
            return
        try:
            self.winsound.PlaySound(None, self.winsound.SND_PURGE)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 4. STARTUP SUMMARY (printed once)
# ---------------------------------------------------------------------------
def print_summary(predictor, narrator, model_path: Path, audio_dir: Path):
    print("")
    print("=" * 64)
    print(" HeritageBot - laptop test")
    print("=" * 64)
    print(f" folder     : {HERE}")
    size_mb = model_path.stat().st_size / (1024 * 1024)
    print(f" model      : {model_path.name}  ({size_mb:.1f} MB)")
    print(f" input      : {[int(v) for v in predictor.input['shape']]} {predictor.input['dtype'].__name__}")
    print(f" labels.txt : {len(predictor.labels)} labels, in this order")
    for i, label in enumerate(predictor.labels):
        print(f"      {i} = {label}")
    print(f" sound      : {narrator.backend_label}")
    print(f" audio      : {audio_dir}   (language: {narrator.lang})")
    for label in predictor.labels:
        status = narrator.status.get(label, "missing")
        if label in narrator.playable:
            print(f"      {label:<18} OK  {narrator.paths[label].name}"
                  f"  ({narrator.durations[label]:.1f} s)   [{status}]")
        else:
            print(f"      {label:<18} {status.upper()} -> the story will be printed, no sound")
    if narrator.not_sure_text:
        print(f" not_sure   : audio/not_sure_{narrator.lang}.txt found")
    else:
        print(f" not_sure   : audio/not_sure_{narrator.lang}.txt not found (fine, it is optional)")
    print(f" gate       : conf >= {CONF_THRESHOLD:.2f}, margin >= {MARGIN:.2f}, "
          f"{SMOOTH_NEED} of last {SMOOTH_WINDOW} frames agree")
    print(f" camera     : index {CAMERA_INDEX}")
    print("-" * 64)
    print(" press q or Esc in the preview window to stop")
    print("=" * 64)
    print("")


# ---------------------------------------------------------------------------
# 5. THE CAMERA LOOP
# ---------------------------------------------------------------------------
def open_camera(cv2, index):
    """Open the camera. On Windows the DirectShow backend opens much faster."""
    if sys.platform.startswith("win") and hasattr(cv2, "CAP_DSHOW"):
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
        cap.release()
    return cv2.VideoCapture(index)


def draw_text(cv2, frame, lines, color, start_y=30):
    """Short on-screen text. Big enough to read from a step away."""
    x, y = 10, start_y
    for text in lines:
        cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)
        y += 30
    return frame


def run_camera(predictor, narrator):
    import cv2

    cap = open_camera(cv2, CAMERA_INDEX)
    if not cap.isOpened():
        print(f"[x] camera index {CAMERA_INDEX} did not open.")
        print("    Close other apps that use the camera (Teams, Zoom, the Camera app),")
        print("    or change CAMERA_INDEX at the top of this file (try 1).")
        return 1

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    smoother = Smoother()
    window = "HeritageBot - laptop test"
    first_frame = True
    last_not_sure_print = 0.0

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                print("[!] the camera stopped sending frames.")
                break

            started = time.time()
            probs = predictor.predict(frame)
            ms = (time.time() - started) * 1000.0
            if first_frame:
                print(f"[i] about {ms:.0f} ms per frame on this laptop.")
                first_frame = False

            label, conf = decide(probs, predictor.labels)
            confirmed, votes = smoother.update(label)

            if confirmed is not None:
                print(f"[{conf:.2f}] {confirmed}")
                narrator.say(confirmed)
            elif label is None and (time.time() - last_not_sure_print) > 5.0:
                # Unsure: print the not_sure line at most every 5 seconds, so
                # the console stays readable instead of scrolling.
                narrator.print_story(None)
                last_not_sure_print = time.time()
            # A stable label that is not new does not print again, the window
            # already shows it, so the console stays readable.

            # On screen we use English / label names only: OpenCV cannot draw
            # Arabic letters, they would come out as empty boxes.
            shown = label if label is not None else "not sure"
            color = (0, 220, 0) if label is not None else (0, 165, 255)
            # The vote counter only means something while a real label is being
            # seen, so it is blank when the frame is "not sure".
            counter = f"agree {votes}/{SMOOTH_NEED}" if label is not None else ""
            draw_text(cv2, frame, [f"{shown} {conf:.2f}", counter], color)
            draw_text(cv2, frame, ["q = quit"], (200, 200, 200), start_y=frame.shape[0] - 15)

            cv2.imshow(window, frame)
            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):            # q or Esc
                break
    except KeyboardInterrupt:
        print("\n[i] stopped with Ctrl+C.")
    finally:
        cap.release()
        cv2.destroyAllWindows()
        narrator.stop()
        print("[i] camera released, sound closed. Bye.")
    return 0


# ---------------------------------------------------------------------------
# 6. MAIN
# ---------------------------------------------------------------------------
def main():
    setup_console()
    safe_print("HeritageBot / Turath - starting up...")

    model_path = HERE / "model.tflite"
    labels_path = HERE / "labels.txt"
    audio_dir = HERE / AUDIO_DIR

    missing = [p for p in (model_path, labels_path) if not p.is_file()]
    if missing:
        print("")
        print("[x] Cannot start, these files are missing next to this script:")
        for p in missing:
            print(f"      {p}")
        print("")
        print(f"    The script is in: {HERE}")
        print("    Put model.tflite and labels.txt in that same folder, then run again.")
        return 1

    predictor = Predictor(model_path, labels_path)
    label_map = load_label_map(HERE / "label_map.csv")
    narrator = Narrator(predictor.labels, label_map, audio_dir, lang=LANG, log=safe_print)

    print_summary(predictor, narrator, model_path, audio_dir)
    return run_camera(predictor, narrator)


if __name__ == "__main__":
    sys.exit(main())
