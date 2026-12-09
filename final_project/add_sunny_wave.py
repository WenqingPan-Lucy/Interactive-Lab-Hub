"""Add Wave Greeting to existing sunny_personality.py, without replacing it.

Needs gesturetest.py and gesture_recognizer.task alongside this script.
Creates sunny_wave.py preserving your existing servo, TTS and wake-word logic.
Also changes Demo Mode spontaneous onset from 15 seconds to 5 seconds.

    python add_sunny_wave.py
    python sunny_wave.py --demo
"""
from pathlib import Path
import ast

folder = Path(__file__).resolve().parent
source = folder / "sunny_personality.py"
target = folder / "sunny_wave.py"

wavecode = '''# One camera owns all frames. This queue sends a small copy to gesture processing.
wavequeue = queue.Queue(maxsize=1)
waveevent = threading.Event()
wavegreetings = [
    "Hiii! You noticed me! What a lovely surprise!",
    "Oh, hello, sunshine! I see that little wave!",
    "Heeey! Are we having a waving contest?",
    "Hi there! Sending you a big sunflower smile!",
    "Aww, a wave just for me? You made my day!"
]

def waveworker():
    detector = None
    try:
        detector = HandGreetingDetector()
        print("Sunny gesture detector ready!", flush=True)
        while not stop.is_set():
            try:
                frame = wavequeue.get(timeout=0.3)
            except queue.Empty:
                continue
            event = detector.process(frame)
            if event and getstate("presence") == "ACTIVE" and getstate("voice") == "IDLE":
                if not waveevent.is_set():
                    print("Wave gesture detected:", event, flush=True)
                    waveevent.set()
                    personalitydelay(20)
    except Exception as err:
        print("Gesture error:", type(err).__name__, str(err), flush=True)
        stop.set()
    finally:
        if detector is not None:
            detector.close()

def waveframe(img, now):
    # Called inside the existing camera thread every ~0.2 sec, without opening a second camera.
    if not wavequeue.full():
        wavequeue.put_nowait(cv2.resize(img, (320, 240)))

'''

def once(data, old, new):
    count = data.count(old)
    if count != 1:
        raise ValueError("Expected one code location for " + repr(old[:70]) + ", found " + str(count))
    return data.replace(old, new, 1)


def build(data):
    if "def waveworker():" in data:
        raise ValueError("Wave code is already installed")
    if "def personalityready():" not in data:
        raise ValueError("This is not a Sunny Personality program")
    # Patch the original first-demo wait, but retain existing 5 second edits if present.
    data = data.replace("(15 if demo else 75)", "(5 if demo else 75)")
    data = data.replace("(15 if personalitydemo else 75)", "(5 if personalitydemo else 75)")
    data = data.replace("after 15 seconds", "after 5 seconds")
    data = once(data, "import argparse\n", "import argparse\nimport queue\n")
    data = once(data, "import cv2\n", "import cv2\nfrom gesturetest import HandGreetingDetector, modelfile as wavemodelfile\n")
    data = once(data, "def changestate(name, value):\n", wavecode + "def changestate(name, value):\n")
    data = once(data, "    lastangle = centerangle\n", "    lastangle = centerangle\n    lastwaveframe = 0.0\n")
    data = once(data, "            now = time.monotonic()\n            dt =", "            now = time.monotonic()\n            if now - lastwaveframe >= 0.20:\n                waveframe(img, now)\n                lastwaveframe = now\n            dt =")
    data = once(data, "            # A user wake phrase always takes priority over spontaneous talking.\n", "            # A user wake phrase always takes priority over waving and spontaneous talking.\n            if waveevent.is_set() and getstate(\"voice\") == \"IDLE\":\n                waveevent.clear()\n                return (\"wave\", None)\n")
    data = once(data, '                        return ("wake", question)\n',
        '                        waveevent.clear()\n                        return ("wake", question)\n')
    data = once(data, "            if event == \"personality\":\n", "            if event == \"wave\":\n                line = random.choice(wavegreetings)\n                print(\"Sunny waves hello:\", line, flush=True)\n                changestate(\"voice\", \"SPEAKING\")\n                say(line)\n                personalitydelay(20)\n            elif event == \"personality\":\n")
    data = once(data, "    personalityconfigure(args.demo)\n", "    personalityconfigure(args.demo)\n    if not wavemodelfile.is_file():\n        raise RuntimeError(\"Missing gesture_recognizer.task. Download the MediaPipe model before running sunny_wave.py\")\n")
    data = once(data, "    tilt = threading.Thread(target=tiltloop, daemon=True)\n", "    tilt = threading.Thread(target=tiltloop, daemon=True)\n    waving = threading.Thread(target=waveworker, daemon=True)\n")
    data = once(data, "    vision.start()\n    tilt.start()\n", "    waving.start()\n    vision.start()\n    tilt.start()\n")
    data = once(data, "        tilt.join(timeout=3)\n", "        tilt.join(timeout=3)\n        waving.join(timeout=3)\n")
    ast.parse(data)
    return data


def main():
    if not source.exists():
        raise SystemExit("Missing sunny_personality.py; put this installer beside it.")
    if target.exists():
        raise SystemExit("sunny_wave.py already exists. Not overwriting your existing Sunny.")
    if not (folder / "gesturetest.py").exists():
        raise SystemExit("Missing gesturetest.py; place it in this folder first.")
    try:
        data = build(source.read_text(encoding="utf-8"))
    except (ValueError, SyntaxError) as err:
        raise SystemExit("SAFE STOP: no files changed. " + str(err))
    target.write_text(data, encoding="utf-8")
    print("Created:", target)
    print("Original sunny_full.py and sunny_personality.py were NOT changed.")
    print("Demo (5s spontaneous + waving): python sunny_wave.py --demo")
    print("Normal (75s spontaneous + waving): python sunny_wave.py")

if __name__ == "__main__":
    main()
