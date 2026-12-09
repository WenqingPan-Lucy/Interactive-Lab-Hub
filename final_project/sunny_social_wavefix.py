"""Sunny social + more reliable hand greetings, with clear diagnostics.

Keep all previous files unchanged. Place beside sunny_social_fixed.py,
sunny_stt.py, sunny_wave.py, and gesturetest.py.

Run: SUNNY_GESTURE_DEBUG=1 python sunny_social_wavefix.py --demo

Changes ONLY the gesture worker:
- Accept an open palm even if the hand briefly obscures the face.
- Shorten open-palm hold to 0.55s and greeting cooldown to 12s (demo).
- Distinguish a camera/model failure from a gesture ignored because Sunny is busy.
- Never play audio while another Sunny audio stream is active.
- Reuse the same camera thread and existing social conversation code.
"""
import os
import queue
import time

import sunny_social_fixed as social
from gesturetest import HandGreetingDetector

sunny = social.sunny


def waveworker_fixed():
    detector = None
    debug = os.getenv("SUNNY_GESTURE_DEBUG", "1") != "0"
    lastlog = time.monotonic()
    lastlabel = ""
    try:
        detector = HandGreetingDetector(holdseconds=0.55, cooldown=12)
        print("[Gesture] Ready. Raise an open hand for ~1 second. Lower it before retrying.", flush=True)
        while not sunny.stop.is_set():
            try:
                frame = sunny.wavequeue.get(timeout=0.3)
            except queue.Empty:
                continue
            event = detector.process(frame)
            now = time.monotonic()
            label = detector.lastlabel
            voice = sunny.getstate("voice")
            presence = sunny.getstate("presence")
            if debug and ((label == "Open_Palm" and label != lastlabel) or now - lastlog >= 3):
                print("[Gesture] Vision:", label,
                      "score:", round(detector.lastscore, 2),
                      "voice:", voice, "presence:", presence, flush=True)
                lastlog = now
            lastlabel = label
            if not event:
                continue
            print("[Gesture] Detected:", event, "| voice:", voice,
                  "| presence:", presence, flush=True)
            # The hand may briefly cover the user's face. Do not require ACTIVE.
            # Speaking/listening takes precedence; do not overlap the microphone/audio.
            if voice != "IDLE":
                print("[Gesture] Not greeting: Sunny is busy. Wave again when it is idle.", flush=True)
                continue
            if sunny.waveevent.is_set():
                print("[Gesture] Greeting already queued.", flush=True)
                continue
            sunny.waveevent.set()
            sunny.personalitydelay(20)
            print("[Gesture] Greeting queued for Sunny's voice loop.", flush=True)
    except Exception as err:
        print("[Gesture] ERROR:", type(err).__name__, str(err), flush=True)
        sunny.stop.set()
    finally:
        if detector is not None:
            detector.close()


sunny.waveworker = waveworker_fixed

if __name__ == "__main__":
    print("Sunny social wave-fix enabled (original scripts unchanged).", flush=True)
    sunny.main()
