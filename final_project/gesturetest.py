"""Sunny Step 2: detect open palms and waves from ONE USB camera.

On Raspberry Pi 5 (64-bit OS), install MediaPipe and download its model:
    python -m pip install mediapipe
    curl -fL -o gesture_recognizer.task \
      https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task

Then run, with Sunny stopped (only one process may own the camera):
    python gesturetest.py
    python gesturetest.py --speak
    python gesturetest.py --preview      # Only if local graphical desktop
"""
import argparse
import random
import time
from pathlib import Path

import cv2
import mediapipe as mp

folder = Path(__file__).resolve().parent
modelfile = folder / "gesture_recognizer.task"

greetings = [
    "Hiii! You noticed me! What a lovely surprise!",
    "Oh, hello, sunshine! I see that little wave!",
    "Heeey! Are we having a waving contest?",
    "Hi there! Sending you a big sunflower smile!",
    "Aww, a wave just for me? You made my day!"
]


class HandGreetingDetector:
    """Return 'open palm' or 'wave' once per greeting, until the hand leaves.

    MediaPipe recognizes static Open_Palm. The optional wave heuristic detects
    horizontal motion reversals from the wrist/palm position over recent frames.
    """
    def __init__(self, modelpath=None, holdseconds=0.85, cooldown=20):
        modelpath = Path(modelpath) if modelpath else modelfile
        if not modelpath.is_file():
            raise FileNotFoundError("Missing MediaPipe model: " + str(modelpath))
        options = mp.tasks.vision.GestureRecognizerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(modelpath)),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=1,
            min_hand_detection_confidence=0.5,
            min_hand_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self.recognizer = mp.tasks.vision.GestureRecognizer.create_from_options(options)
        self.holdseconds = holdseconds
        self.cooldown = cooldown
        self.lastgreeting = -1e9
        self.palmsince = None
        self.lastpalm = None
        self.palmx = None
        self.anchorx = None
        self.direction = 0
        self.turns = 0
        self.armed = True
        self.lastlabel = "No hand"
        self.lastscore = 0.0
        self.lasttime = -1

    def reset(self):
        self.palmsince = None
        self.palmx = None
        self.anchorx = None
        self.direction = 0
        self.turns = 0

    def process(self, frame):
        # frame is an OpenCV BGR numpy image; downscale externally for Pi CPU.
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        timestamp = int(time.monotonic() * 1000)
        timestamp = max(timestamp, self.lasttime + 1)
        self.lasttime = timestamp
        result = self.recognizer.recognize_for_video(image, timestamp)
        now = time.monotonic()
        label = "No hand"
        score = 0.0
        if result.gestures and result.gestures[0]:
            category = result.gestures[0][0]
            label = category.category_name
            score = category.score
        self.lastlabel = label
        self.lastscore = score
        openpalm = label == "Open_Palm" and score >= 0.50 and bool(result.hand_landmarks)
        if not openpalm:
            if self.lastpalm is None or now - self.lastpalm > 0.55:
                self.reset()
                self.armed = True
            return None
        x = result.hand_landmarks[0][0].x
        if self.palmsince is None:
            self.palmsince = now
            self.anchorx = x
        if self.lastpalm is not None and now - self.lastpalm > 0.55:
            self.reset()
            self.palmsince = now
            self.anchorx = x
        self.lastpalm = now
        self.palmx = x
        # Count sustained left/right changes (normalized frame coordinate).
        dx = x - self.anchorx
        if abs(dx) >= 0.075:
            direction = 1 if dx > 0 else -1
            if self.direction and direction != self.direction:
                self.turns += 1
            self.direction = direction
            self.anchorx = x
        if not self.armed or now - self.lastgreeting < self.cooldown:
            return None
        waved = self.turns >= 2 and now - self.palmsince < 3.0
        held = now - self.palmsince >= self.holdseconds
        if waved or held:
            self.lastgreeting = now
            self.armed = False
            name = "wave" if waved else "open palm"
            self.reset()
            return name
        return None

    def close(self):
        self.recognizer.close()


def main():
    parser = argparse.ArgumentParser(description="Sunny gesture test; no servos or voice input")
    parser.add_argument("--preview", action="store_true", help="Show a camera window; requires desktop display")
    parser.add_argument("--speak", action="store_true", help="Say a Sunny greeting when a hand is detected")
    args = parser.parse_args()
    if not modelfile.is_file():
        raise SystemExit("Missing gesture_recognizer.task. Download it into the final_project folder first.")
    camera = cv2.VideoCapture(0, cv2.CAP_V4L2)
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    if not camera.isOpened():
        raise SystemExit("Cannot open camera 0. Stop any Sunny program using the webcam first.")
    detector = None
    try:
        detector = HandGreetingDetector()
        lastcheck = 0
        lastprint = 0
        print("Sunny gesture test ready! Raise an open hand for ~1 second, or wave it left/right.", flush=True)
        print("A recognized greeting has a 20-second cooldown; lower your hand between greetings.", flush=True)
        print("Press Ctrl+C to exit.", flush=True)
        while True:
            ok, frame = camera.read()
            if not ok:
                print("Camera read failed", flush=True)
                break
            now = time.monotonic()
            if now - lastcheck >= 0.18:
                lastcheck = now
                small = cv2.resize(frame, (320, 240))
                event = detector.process(small)
                if now - lastprint >= 1:
                    label = detector.lastlabel
                    if label == "Open_Palm":
                        print("Hand detected: Open_Palm (" + str(round(detector.lastscore, 2)) + ")", flush=True)
                    lastprint = now
                if event:
                    line = random.choice(greetings)
                    print("SUNNY GREETING (" + event + "): " + line, flush=True)
                    if args.speak:
                        from sunny_tts import say
                        say(line)
            if args.preview:
                cv2.putText(frame, detector.lastlabel, (15, 30), cv2.FONT_HERSHEY_SIMPLEX,
                            0.8, (0, 255, 0), 2)
                cv2.imshow("Sunny Gesture Test", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    except KeyboardInterrupt:
        print("\nStopping gesture test.", flush=True)
    finally:
        camera.release()
        if detector is not None:
            detector.close()
        if args.preview:
            cv2.destroyAllWindows()

if __name__ == "__main__":
    main()
