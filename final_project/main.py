
import cv2
import time
import math
import wave
import json
import threading
import subprocess
from datetime import datetime
from vosk import Model, KaldiRecognizer, SetLogLevel
from ai_service import askai
SetLogLevel(-1)
# Shared state
state = {"presence": "RESTING", "voice": "IDLE", "angle": 90.0, "target": 90.0}
lock = threading.Lock()
stop = threading.Event()
# Update Sunny's state
def changestate(kind, value):
    changed = False
    with lock:
        if state[kind] != value:
            state[kind] = value
            changed = True
    if changed:
        print("Sunny", kind, "->", value)
# Camera tracking runs in a separate thread
def tracking():
    cam = cv2.VideoCapture(0, cv2.CAP_V4L2)
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    face = cv2.CascadeClassifier("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml")
    if not cam.isOpened() or face.empty():
        print("Camera or face detector error!")
        cam.release()
        return
    angle = 90.0
    lastseen = time.monotonic()
    lasttime = time.monotonic()
    lastprint = 0
    waketime = 0
    seen = 0
    visible = False
    print("Sunny camera tracking started!")
    try:
        while not stop.is_set():
            ok, img = cam.read()
            if not ok:
                print("Camera read failed!")
                break
            now = time.monotonic()
            dt = now - lasttime
            lasttime = now
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            faces = face.detectMultiScale(gray, 1.1, 5, minSize=(50, 50))
            if len(faces) > 0:
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                facex = x + w // 2
                center = img.shape[1] // 2
                error = facex - center
                lastseen = now
                seen += 1
                if not visible:
                    print("Sunny detected a face!")
                    visible = True
                # Wake up after detecting a face several times
                if seen >= 3:
                    with lock:
                        presence = state["presence"]
                    if presence == "RESTING":
                        changestate("presence", "WAKING")
                        waketime = now
                    elif presence == "WAKING" and now - waketime >= 1:
                        changestate("presence", "ACTIVE")
                # Fixed camera: calculate absolute target angle
                fov = 70
                focal = center / math.tan(math.radians(fov / 2))
                if abs(error) <= 25:
                    offset = 0
                else:
                    adjusted = math.copysign(abs(error) - 25, error)
                    offset = math.degrees(math.atan(adjusted / focal))
                target = 90 + offset
                target = max(60, min(120, target))
                # Smooth movement and limit movement speed
                desired = angle + (target - angle) * 0.25
                maxmove = 60 * dt
                move = max(-maxmove, min(maxmove, desired - angle))
                angle = angle + move
                with lock:
                    state["angle"] = angle
                    state["target"] = target
                # Print tracking information once per second
                if now - lastprint >= 1:
                    if error < -25:
                        position = "LEFT"
                    elif error > 25:
                        position = "RIGHT"
                    else:
                        position = "CENTER"
                    print("Face:", facex, "|", position, "| Target:", round(target, 1), "| Angle:", round(angle, 1))
                    lastprint = now
            else:
                seen = 0
                if visible:
                    print("Face lost. Holding current angle.")
                    visible = False
                with lock:
                    voice = state["voice"]
                # Do not go to sleep during voice interaction
                if now - lastseen >= 15 and voice == "IDLE":
                    changestate("presence", "RESTING")
            time.sleep(0.1)
    except Exception as e:
        print("Tracking error:", type(e).__name__)
    finally:
        cam.release()
        print("Camera released.")
# Load speech recognition model once
print("Loading Sunny's speech model...")
model = Model("vosk-model-small-en-us-0.15")
# Record voice and convert it to text
def listen():
    changestate("voice", "LISTENING")
    print("Sunny is listening! Speak now.")
    subprocess.run(["arecord", "-q", "-D", "plughw:2,0", "-f", "S16_LE", "-r", "16000", "-c", "1", "-d", "5", "sunnyvoice.wav"], check=True)
    result = []
    with wave.open("sunnyvoice.wav", "rb") as audio:
        rec = KaldiRecognizer(model, audio.getframerate())
        while True:
            data = audio.readframes(4000)
            if not data:
                break
            if rec.AcceptWaveform(data):
                text = json.loads(rec.Result())["text"]
                if text:
                    result.append(text)
        text = json.loads(rec.FinalResult())["text"]
        if text:
            result.append(text)
    return " ".join(result)
# Generate Sunny's answer
def answer(question):
    question = question.lower().strip()
    if not question:
        return "Sorry, I did not hear you clearly."
    if "weather" in question or "forecast" in question:
        return "I do not have live weather information connected."
    if "what time" in question or "time is it" in question:
        return "The current time is " + datetime.now().strftime("%I:%M %p")
    if "what day" in question or "date" in question or "day of the week" in question:
        return "Today is " + datetime.now().strftime("%A, %B %d")
    return askai(question)
# Remove characters unsupported by current English voice setup
def clean(text):
    text = text.encode("ascii", "ignore").decode("ascii")
    return text.replace("\n", " ").replace("\r", " ").strip()
# Speak using the USB speaker
def speak(text):
    changestate("voice", "SPEAKING")
    subprocess.run(["espeak-ng", "-v", "en-us", "-s", "150", "-w", "sunnyreply.wav", text], check=True)
    subprocess.run(["pw-play", "sunnyreply.wav"], check=True)
# Start background camera tracking
worker = threading.Thread(target=tracking, daemon=True)
worker.start()
print("Sunny is ready!")
print("Press Enter to ask a question. Type q to quit.")
try:
    while True:
        command = input("\nPress Enter to talk: ")
        if command.strip().lower() == "q":
            break
        try:
            question = listen()
            print("You:", question)
            changestate("voice", "THINKING")
            try:
                reply = answer(question)
            except Exception as e:
                print("AI error:", type(e).__name__)
                reply = "Sorry, my AI brain is not available right now."
            reply = clean(reply)
            if not reply:
                reply = "Sorry, I could not generate an answer."
            print("Sunny:", reply)
            speak(reply)
            print("Sunny finished speaking!")
        except Exception as e:
            print("Voice error:", type(e).__name__)
        finally:
            changestate("voice", "IDLE")
except (KeyboardInterrupt, EOFError):
    print("\nStopping Sunny...")
finally:
    stop.set()
    worker.join(timeout=2)
    print("Sunny stopped.")
