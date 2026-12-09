#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
HeritageBot / Turath (تراث) -- Raspberry Pi program
===================================================

STATUS: THIS FILE HAS NEVER BEEN RUN ON A RASPBERRY PI.
-------------------------------------------------------
laptop_test.py is the version that was actually tested and worked: the camera
opened, a building was recognised, the Arabic narration played, and a random
object gave "not sure". This file is the port of that script to the Pi.

The recognition logic is the same on purpose: same letterbox, same confidence
gate, same smoothing, same cooldown, same label -> audio mapping. What changed
is the machine around it:

  audio    : aplay through subprocess instead of winsound (Windows only)
  camera   : cv2.VideoCapture for a USB webcam, picamera2 for a Camera Module,
             behind one small selectable layer (CAMERA_BACKEND)
  display  : headless by default, the robot has no screen. Set SHOW_PREVIEW
             to True only when a monitor is attached.
  runtime  : tflite_runtime, then ai_edge_litert, then tensorflow.lite,
             whichever is installed. The one it used is printed at startup.
  quit     : Ctrl+C, or q/Esc when the preview window is open.

Because none of that has been tried on the team's Pi, expect to debug
something on the first run. If it misbehaves, laptop_test.py is the known
good path and this file is the thing to fix.

Files needed in the same folder as this script
----------------------------------------------
    pi_main.py          <- this file
    model.tflite        <- the same file laptop_test.py uses
    labels.txt          <- one label per line, same order as the model output
    audio/
        faculty_of_ai_ar.wav
        central_building_ar.wav
        martyrs_memorial_ar.wav
        not_sure_ar.txt     <- optional text printed when it is unsure
    label_map.csv       <- optional, looked up here and then in reports/

Run
---
    python3 pi_main.py

Packages: see requirements-pi.txt. The TFLite runtime is not one fixed
package, it depends on the Pi's Python version and architecture.
Sound: aplay, from alsa-utils.
"""

from __future__ import annotations

import csv
import importlib
import os
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

# ---------------------------------------------------------------------------
# 0. SETTINGS -- the only block you normally need to touch
# ---------------------------------------------------------------------------
# "auto"      = try a USB webcam first, then a Pi Camera Module
# "usb"       = only cv2.VideoCapture (USB webcam)
# "picamera2" = only picamera2 (Pi Camera Module)
# Nobody has told us which camera the team's robot has, so "auto" is the
# default. If auto picks the wrong one, set it by hand here.
CAMERA_BACKEND = "auto"
CAMERA_INDEX = 0            # only used by the USB webcam backend
CAMERA_SIZE = (640, 480)

SHOW_PREVIEW = False        # True only with a monitor attached to the Pi

LANG = "ar"                 # "ar" = Arabic narration, "en" = English
AUDIO_DIR = "audio"         # recordings folder, relative to this file
AUDIO_PLAYER = "aplay"      # from alsa-utils
AUDIO_DEVICE = ""           # "" = system default. Use "plughw:1,0" to force one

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

NOT_SURE_PRINT_EVERY = 5.0  # print the not_sure line at most this often
MAX_READ_FAILURES = 20      # give up after this many bad frames in a row

# Older copies of the package named the same recordings differently. When
# <label>_<lang>.wav is not there, these older names are tried.
AUDIO_ALIASES = {
    "central_building": ["conference_center", "central_library_conference_center"],
    "faculty_of_ai": ["ai_faculty", "faculty_ai"],
    "martyrs_memorial": ["memorial", "martyrs"],
}

HERE = Path(__file__).resolve().parent     # the folder this script lives in


# ---------------------------------------------------------------------------
# 1. SMALL HELPERS (same as laptop_test.py)
# ---------------------------------------------------------------------------
def setup_console():
    """Let a console show Arabic text instead of crashing on it."""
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

    aplay does not tell us when a clip is done, so this is how we know how long
    a clip blocks the speaker. 0.0 means the file is not a readable WAV.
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
# Order matters: the lightest runtime first, the heaviest last.
RUNTIME_CANDIDATES = (
    ("tflite_runtime.interpreter", "tflite_runtime"),
    ("ai_edge_litert.interpreter", "ai_edge_litert (LiteRT)"),
    ("tensorflow.lite", "tensorflow.lite"),
)


def make_interpreter(model_path: Path):
    """Create the TFLite interpreter from the first runtime that is installed.

    Returns (interpreter, runtime_name). Exits with instructions if none of the
    three runtimes can be imported, because that is a setup problem, not a
    recognition problem.
    """
    tried = []
    for module_name, label in RUNTIME_CANDIDATES:
        try:
            module = importlib.import_module(module_name)
        except Exception as exc:
            tried.append(f"{module_name}: {type(exc).__name__}")
            continue

        interpreter_cls = getattr(module, "Interpreter", None)
        if interpreter_cls is None:
            tried.append(f"{module_name}: no Interpreter class")
            continue

        try:
            try:
                return interpreter_cls(model_path=str(model_path), num_threads=2), label
            except TypeError:
                # a build that does not accept num_threads
                return interpreter_cls(model_path=str(model_path)), label
        except Exception as exc:
            print(f"[x] {module_name} is installed but could not open the model: {exc}")
            print("    Check that model.tflite is really the model file, not a .zip or a .txt.")
            sys.exit(1)

    print("")
    print("[x] No TFLite runtime found. Nothing to run the model with.")
    for line in tried:
        print(f"      tried {line}")
    print("")
    print(f"    This machine: python {sys.version.split()[0]} on {os.uname().machine if hasattr(os, 'uname') else '?'}")
    print("    Install ONE of these, matching this Python and architecture:")
    print("        python3 -m pip install ai-edge-litert     (current LiteRT package)")
    print("        or the tflite-runtime wheel for your exact Python version")
    print("        and architecture (see requirements-pi.txt)")
    print("        or the full tensorflow package (large and slow, but it works)")
    print("")
    print("    On Pi OS the system Python may refuse pip; then use a venv:")
    print("        python3 -m venv --system-site-packages ~/hbvenv")
    print("        source ~/hbvenv/bin/activate")
    sys.exit(1)


class Predictor:
    """Runs model.tflite on one frame and returns a probability per label."""

    def __init__(self, model_path: Path, labels_path: Path):
        import numpy as np

        self.np = np
        self.interp, self.runtime = make_interpreter(model_path)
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
        """frame_bgr: an OpenCV-style frame. Returns one probability per label."""
        np = self.np
        # The camera layer hands us BGR, the model was trained on RGB. Skipping
        # this flip is the classic silent accuracy killer.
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
# 3. THE CAMERA (selectable layer)
# ---------------------------------------------------------------------------
class UsbCamera:
    """A USB webcam through cv2.VideoCapture. Frames come out as BGR."""

    name = "USB webcam (cv2.VideoCapture)"

    def __init__(self, index=CAMERA_INDEX, size=CAMERA_SIZE):
        import cv2

        self.cv2 = cv2
        cap = None
        if hasattr(cv2, "CAP_V4L2"):
            cap = cv2.VideoCapture(index, cv2.CAP_V4L2)
            if not cap.isOpened():
                cap.release()
                cap = None
        if cap is None:
            cap = cv2.VideoCapture(index)
        self.cap = cap
        if self.is_open:
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])

    @property
    def is_open(self):
        return bool(self.cap is not None and self.cap.isOpened())

    def read(self):
        ok, frame = self.cap.read()
        if not ok or frame is None:
            return None
        return frame                     # already BGR

    def release(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass


class PiCamera2Camera:
    """A Pi Camera Module through picamera2. Frames come out as BGR too."""

    name = "Pi Camera Module (picamera2)"

    def __init__(self, size=CAMERA_SIZE):
        import numpy as np
        from picamera2 import Picamera2

        self.np = np
        self.picam = Picamera2()
        config = self.picam.create_preview_configuration(
            main={"size": (int(size[0]), int(size[1])), "format": "RGB888"}
        )
        self.picam.configure(config)
        self.picam.start()
        time.sleep(1.0)                  # let the sensor settle before frames

    @property
    def is_open(self):
        return True

    def read(self):
        try:
            rgb = self.picam.capture_array()
        except Exception:
            return None
        if rgb is None or rgb.ndim != 3 or rgb.shape[2] < 3:
            return None
        # RGB888 -> BGR, so Predictor gets the same thing the USB path gives it.
        return self.np.ascontiguousarray(rgb[:, :, 2::-1])

    def release(self):
        try:
            self.picam.stop()
            self.picam.close()
        except Exception:
            pass


def open_camera(backend=CAMERA_BACKEND):
    """Open the camera. Returns (camera_or_None, list_of_(backend, reason))."""
    choices = {
        "auto": ("usb", "picamera2"),
        "usb": ("usb",),
        "picamera2": ("picamera2",),
    }.get(str(backend).strip().lower())

    if choices is None:
        print(f"[x] CAMERA_BACKEND = {backend!r} is not one of 'auto', 'usb', 'picamera2'.")
        sys.exit(1)

    problems = []
    for which in choices:
        if which == "usb":
            try:
                camera = UsbCamera()
            except ImportError:
                problems.append(("usb webcam", "OpenCV (cv2) is not installed"))
                continue
            except Exception as exc:
                problems.append(("usb webcam", f"{type(exc).__name__}: {exc}"))
                continue
            if camera.is_open:
                return camera, problems
            camera.release()
            problems.append(("usb webcam", f"camera index {CAMERA_INDEX} did not open"))
        else:
            try:
                return PiCamera2Camera(), problems
            except ImportError:
                problems.append(("Pi Camera Module", "picamera2 is not installed"))
            except Exception as exc:
                problems.append(("Pi Camera Module", f"{type(exc).__name__}: {exc}"))

    return None, problems


def explain_no_camera(problems):
    """Say exactly which package to install for each backend, then stop."""
    print("")
    print("[x] No camera could be opened.")
    for which, reason in problems:
        print(f"      {which}: {reason}")
    print("")
    print("    USB webcam:")
    print("        sudo apt install -y python3-opencv")
    print("        then check it is seen:   ls /dev/video*")
    print("        if the number is not 0, set CAMERA_INDEX at the top of this file.")
    print("    Pi Camera Module:")
    print("        sudo apt install -y python3-picamera2")
    print("        then check it:           libcamera-hello --timeout 5000")
    print("        picamera2 belongs to the system Python, so a venv must be made with")
    print("        python3 -m venv --system-site-packages ~/hbvenv")
    print("        and set CAMERA_BACKEND = \"picamera2\" to force that backend.")
    print("")


# ---------------------------------------------------------------------------
# 4. THE AUDIO (aplay through subprocess)
# ---------------------------------------------------------------------------
class Narrator:
    """Plays the recording for a label, one clip at a time.

    aplay runs as a child process and we do not wait for it, so the camera loop
    keeps going while a clip plays. Each clip's length is read from its WAV
    header at startup, and that length is what stops a second clip from
    starting on top of the first one. Same rules as laptop_test.py.
    """

    def __init__(self, labels, label_map, audio_dir: Path, lang=LANG,
                 player=AUDIO_PLAYER, device=AUDIO_DEVICE, log=safe_print):
        self.lang = lang
        self.log = log
        self.audio_dir = audio_dir
        self.device = device
        self.paths = {}          # label -> Path or None
        self.status = {}         # label -> how it was found / why it is missing
        self.durations = {}      # label -> seconds, from the WAV header
        self.playable = set()    # labels with a file that can actually be played
        self.last_played = {}    # label -> time we last started it
        self.busy_until = 0.0    # do not start anything before this time
        self.warned = set()      # so a repeated audio error is printed once
        self.proc = None         # the aplay process, if one is running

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

        # ---- the sound backend: aplay, from alsa-utils ----
        self.aplay = shutil.which(player)
        if self.aplay is None:
            self.backend_label = f"none ({player} was not found, stories will be printed)"
            self.log(f"[!] {player} was not found, so there will be no sound.")
            self.log("    Install it with:  sudo apt install -y alsa-utils")
            self.log("    The stories will be printed in the console instead.")
        else:
            self.backend_label = f"{player} ({self.aplay})"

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

    def poll(self):
        """Notice a clip that ended badly, once, without blocking the loop.

        Called from the camera loop and again before every new clip.
        """
        if self.proc is None:
            return
        code = self.proc.poll()
        if code is None:
            return                        # still playing
        if code != 0:
            detail = f"exit code {code}"
            try:
                if self.proc.stderr is not None:
                    text = (self.proc.stderr.read() or b"").decode("utf-8", "replace").strip()
                    if text:
                        detail = text.splitlines()[-1]
            except Exception:
                pass
            self.warn_once(f"aplay failed ({detail})")
            self.log("    Check the sound card:  aplay -l")
        self.proc = None

    # -- public API ---------------------------------------------------------
    def say(self, label):
        """Announce a building. Returns True if a clip really started."""
        now = time.time()
        self.poll()

        if self.aplay is None:                   # no sound backend at all
            self.print_story(label, why="there is no audio player on this machine")
            return False
        if self.proc is not None and self.proc.poll() is None:
            return False                         # the previous clip is still playing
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

        command = [self.aplay, "-q"]
        if self.device:
            command += ["-D", self.device]
        command.append(str(path))

        try:
            self.proc = subprocess.Popen(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except Exception as exc:
            # No audio device, unsupported file, missing driver: say it once and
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
        """Stop a clip that is still playing, on the way out."""
        self.busy_until = 0.0
        if self.proc is not None and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=2)
            except Exception:
                pass
        self.proc = None


# ---------------------------------------------------------------------------
# 5. STARTUP SUMMARY (printed once)
# ---------------------------------------------------------------------------
def print_summary(predictor, narrator, camera, model_path: Path, audio_dir: Path):
    print("")
    print("=" * 64)
    print(" HeritageBot - Raspberry Pi")
    print("=" * 64)
    print(f" folder     : {HERE}")
    size_mb = model_path.stat().st_size / (1024 * 1024)
    print(f" model      : {model_path.name}  ({size_mb:.1f} MB)")
    print(f" runtime    : {predictor.runtime}")
    print(f" input      : {[int(v) for v in predictor.input['shape']]} {predictor.input['dtype'].__name__}")
    print(f" labels.txt : {len(predictor.labels)} labels, in this order")
    for i, label in enumerate(predictor.labels):
        print(f"      {i} = {label}")
    print(f" camera     : {camera.name}")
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
    print(f" preview    : {'on' if SHOW_PREVIEW else 'off (headless)'}")
    print("-" * 64)
    print(" press Ctrl+C to stop" + (", or q / Esc in the preview window" if SHOW_PREVIEW else ""))
    print("=" * 64)
    print("")


# ---------------------------------------------------------------------------
# 6. THE CAMERA LOOP
# ---------------------------------------------------------------------------
def draw_text(cv2, frame, lines, color, start_y=30):
    """Short on-screen text, only used when SHOW_PREVIEW is on."""
    x, y = 10, start_y
    for text in lines:
        cv2.putText(frame, text, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2, cv2.LINE_AA)
        y += 30
    return frame


def run_loop(camera, predictor, narrator):
    smoother = Smoother()
    first_frame = True
    last_not_sure_print = 0.0
    failures = 0
    cv2 = None
    window = "HeritageBot - Pi"

    if SHOW_PREVIEW:
        try:
            import cv2 as _cv2
            cv2 = _cv2
        except ImportError:
            print("[!] SHOW_PREVIEW is on but cv2 is not installed, running headless.")
            cv2 = None

    try:
        while True:
            frame = camera.read()
            if frame is None:
                failures += 1
                if failures >= MAX_READ_FAILURES:
                    print(f"[!] the camera stopped sending frames ({failures} in a row).")
                    break
                time.sleep(0.2)
                continue
            failures = 0

            started = time.time()
            probs = predictor.predict(frame)
            ms = (time.time() - started) * 1000.0
            if first_frame:
                print(f"[i] about {ms:.0f} ms per frame on this machine.")
                first_frame = False

            narrator.poll()          # surface a failed clip without blocking

            label, conf = decide(probs, predictor.labels)
            confirmed, votes = smoother.update(label)

            if confirmed is not None:
                print(f"[{conf:.2f}] {confirmed}")
                narrator.say(confirmed)
            elif label is None and (time.time() - last_not_sure_print) > NOT_SURE_PRINT_EVERY:
                # Unsure: print the not_sure line at a readable rate instead of
                # on every frame.
                narrator.print_story(None)
                last_not_sure_print = time.time()
            # A stable label that is not new does not print again, so the
            # console stays readable.

            if cv2 is not None:
                # Label names only: OpenCV cannot draw Arabic letters, they
                # would come out as empty boxes.
                shown = label if label is not None else "not sure"
                color = (0, 220, 0) if label is not None else (0, 165, 255)
                counter = f"agree {votes}/{SMOOTH_NEED}" if label is not None else ""
                draw_text(cv2, frame, [f"{shown} {conf:.2f}", counter], color)
                draw_text(cv2, frame, ["q = quit"], (200, 200, 200), start_y=frame.shape[0] - 15)
                cv2.imshow(window, frame)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), 27):        # q or Esc
                    break
    except KeyboardInterrupt:
        print("\n[i] stopped with Ctrl+C.")
    finally:
        camera.release()
        if cv2 is not None:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass
        narrator.stop()
        print("[i] camera released, sound closed. Bye.")
    return 0


# ---------------------------------------------------------------------------
# 7. MAIN
# ---------------------------------------------------------------------------
def main():
    setup_console()
    safe_print("HeritageBot / Turath - starting up on the Pi...")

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

    # label_map.csv is optional. The laptop copy expects it next to the script;
    # in the repo it lives in reports/, so both places are tried.
    label_map = load_label_map(HERE / "label_map.csv")
    if not label_map:
        label_map = load_label_map(HERE / "reports" / "label_map.csv")

    narrator = Narrator(predictor.labels, label_map, audio_dir, lang=LANG, log=safe_print)

    camera, problems = open_camera(CAMERA_BACKEND)
    if camera is None:
        explain_no_camera(problems)
        return 1

    print_summary(predictor, narrator, camera, model_path, audio_dir)
    return run_loop(camera, predictor, narrator)


if __name__ == "__main__":
    sys.exit(main())
