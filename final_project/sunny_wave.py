"""Sunny: one camera, two servos, AI voice, and optional hands-free wake word.

First test: python sunny_full.py --manual
Hands-free: python sunny_full.py
Both modes require the existing ai_service.py and Vosk model directory.
"""
import argparse
import queue
import random
import json
import math
import os
import re
import subprocess
import threading
import time
import wave
from datetime import datetime

import cv2
from gesturetest import HandGreetingDetector, modelfile as wavemodelfile
import pi_servo_hat
from vosk import Model, KaldiRecognizer, SetLogLevel
from ai_service import askai
from sunny_tts import say as natural_say

SetLogLevel(-1)

# Hardware settings: keep the channels from your successful separate tests.
panchannel = 0
tiltchannel = 1
micdevice = "plughw:2,0"

# Pan settings: copied from the latest values you shared.
# If you changed them after your last successful pan test, use those tested values.
centerangle = 90
minangle = 40
maxangle = 180
direction = 1
gain = 3.0
fov = 70
deadzone = 25
smooth = 0.25
panspeed = 35

# Tilt settings: 5 seconds without a face -> RESTING.
activeangle = 90
restangle = 150
waitseconds = 5
tiltstepseconds = 0.04

# Speech settings.
recordseconds = 6
modeldir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vosk-model-small-en-us-0.15")
voicefile = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sunnyvoice.wav")
replyfile = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sunnyreply.wav")

state = {"presence": "ACTIVE", "voice": "IDLE", "pan": 90, "tilt": activeangle, "tilttarget": activeangle}
statelock = threading.Lock()
motorlock = threading.Lock()
stop = threading.Event()


# Sunny personality: local lines, no new API calls for choosing what to say.
# The current say() function is reused, so your existing AI cartoon voice stays intact.
personalitylines = [
    "Psst! Sunny thought of a joke. Why did the flower bring a suitcase? It wanted to travel in style!",
    "I wonder if clouds ever get jealous of sunshine. I hope not. There's room for everyone!",
    "Hmm, being a sunflower is a full-time job. So much blooming to do!",
    "Did you know I practice my happy face even when nobody's looking?",
    "A little sunshine report: I'm feeling extra bright today!",
    "I think my superpower is making boring days a little more cheerful.",
    "If I had feet, I would probably dance every time I heard a good song.",
    "Sometimes I wonder what it's like to be a butterfly. All that flying looks so fun!",
    "I have a very important question. Do you think flowers can have favorite colors?",
    "Oh! I was just thinking about how lucky I am to live on this desk.",
    "I could tell you a flower joke, but I don't want to petal too many bad puns!",
    "Note to self: continue being adorable. I think I'm doing pretty well!"
]
personalitylock = threading.Lock()
personalitydemo = False
personalitylastface = 0.0
personalitynext = time.monotonic() + 75
personalityprevious = ""

def personalityconfigure(demo):
    global personalitydemo, personalitynext
    with personalitylock:
        personalitydemo = demo
        personalitynext = time.monotonic() + (5 if demo else 75)

def personalityface():
    # Called by the EXISTING camera thread; never open a second camera.
    global personalitylastface, personalitynext
    now = time.monotonic()
    with personalitylock:
        if now - personalitylastface > 3:
            personalitynext = max(personalitynext, now + (5 if personalitydemo else 75))
        personalitylastface = now

def personalitydelay(seconds):
    global personalitynext
    with personalitylock:
        personalitynext = max(personalitynext, time.monotonic() + seconds)

def personalityready():
    now = time.monotonic()
    with personalitylock:
        freshface = now - personalitylastface <= 1.5
        timeisup = now >= personalitynext
    return freshface and timeisup and getstate("presence") == "ACTIVE" and getstate("voice") == "IDLE"

def personalitypick():
    global personalityprevious
    choices = [line for line in personalitylines if line != personalityprevious]
    line = random.choice(choices)
    personalityprevious = line
    return line

def personalitycooldown():
    # Protect the user from repeated, distracting chatter.
    return random.uniform(45, 65) if personalitydemo else random.uniform(150, 240)

# One camera owns all frames. This queue sends a small copy to gesture processing.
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

def changestate(name, value):
    with statelock:
        changed = state[name] != value
        state[name] = value
    if changed:
        print("Sunny", name, "->", value, flush=True)


def getstate(name):
    with statelock:
        return state[name]


def movemotor(channel, angle):
    # Both threads share ONE pHAT; serialize I2C commands.
    with motorlock:
        servo.move_servo_position(channel, int(round(angle)), 180)


def visionloop(camera, detector):
    angle = float(centerangle)
    filtered = None
    lastseen = time.monotonic()
    lasttime = lastseen
    lastsend = 0
    lastprint = 0
    lastangle = centerangle
    lastwaveframe = 0.0
    seen = 0
    print("Sunny camera tracking started!", flush=True)
    try:
        while not stop.is_set():
            ok, img = camera.read()
            if not ok:
                print("Camera frame failed. Stopping Sunny.", flush=True)
                stop.set()
                break
            now = time.monotonic()
            if now - lastwaveframe >= 0.20:
                waveframe(img, now)
                lastwaveframe = now
            dt = min(max(now - lasttime, 0), 0.3)
            lasttime = now
            gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            faces = detector.detectMultiScale(gray, 1.1, 5, minSize=(50, 50))
            if len(faces) > 0:
                # Use the largest visible face, as in the original main.py.
                x, y, w, h = max(faces, key=lambda f: f[2] * f[3])
                facex = x + w / 2
                lastseen = now
                personalityface()
                seen = min(seen + 1, 3)
                if getstate("presence") == "RESTING" and seen >= 3:
                    changestate("presence", "WAKING")
                    with statelock:
                        state["tilttarget"] = activeangle
                if filtered is None:
                    filtered = float(facex)
                else:
                    filtered = filtered * 0.65 + facex * 0.35
                center = img.shape[1] / 2
                error = filtered - center
                if abs(error) <= deadzone:
                    adjusted = 0
                    position = "CENTER"
                elif error < 0:
                    adjusted = error + deadzone
                    position = "LEFT"
                else:
                    adjusted = error - deadzone
                    position = "RIGHT"
                focal = center / math.tan(math.radians(fov / 2))
                offset = math.degrees(math.atan(adjusted / focal))
                target = centerangle + direction * offset * gain
                target = max(minangle, min(maxangle, target))
                desired = angle + (target - angle) * smooth
                move = max(-panspeed * dt, min(panspeed * dt, desired - angle))
                angle += move
                newangle = round(angle)
                if now - lastsend >= 0.12 and newangle != lastangle:
                    movemotor(panchannel, newangle)
                    lastangle = newangle
                    lastsend = now
                    with statelock:
                        state["pan"] = newangle
                if now - lastprint >= 1:
                    print("Face:", round(facex), "|", position,
                          "| Pan target:", round(target, 1), "| Pan command:", lastangle,
                          flush=True)
                    lastprint = now
            else:
                seen = 0
                if now - lastseen > 2:
                    filtered = None
                # Never bow while listening, thinking, or speaking.
                if now - lastseen >= waitseconds and getstate("voice") == "IDLE":
                    if getstate("presence") != "RESTING":
                        changestate("presence", "RESTING")
                        with statelock:
                            state["tilttarget"] = restangle
            time.sleep(0.04)
    except Exception as err:
        print("Camera / pan error:", type(err).__name__, str(err), flush=True)
        stop.set()
    finally:
        camera.release()
        print("Camera released.", flush=True)


def tiltloop():
    # Keep tilt independent of frame rate so it can move while AI is working.
    angle = activeangle
    lastmove = time.monotonic()
    try:
        while not stop.is_set():
            target = getstate("tilttarget")
            now = time.monotonic()
            if angle != target and now - lastmove >= tiltstepseconds:
                angle += 1 if target > angle else -1
                movemotor(tiltchannel, angle)
                lastmove = now
                with statelock:
                    state["tilt"] = angle
                if angle == target:
                    print("Tilt reached", angle, "degrees", flush=True)
            if angle == activeangle and getstate("presence") == "WAKING":
                changestate("presence", "ACTIVE")
            time.sleep(0.01)
    except Exception as err:
        print("Tilt error:", type(err).__name__, str(err), flush=True)
        stop.set()


def clean(text):
    # eSpeak is being used for English output; remove emoji/non-ASCII symbols.
    return text.encode("ascii", "ignore").decode("ascii").replace("\n", " ").strip()


def say(text):
    text = clean(text)
    if not text:
        return
    print("Sunny is using AI cartoon voice!")
    natural_say(text)


def listen(model):
    print("Sunny is listening. Ask your question now!", flush=True)
    subprocess.run([
        "arecord", "-q", "-D", micdevice, "-f", "S16_LE", "-r", "16000",
        "-c", "1", "-d", str(recordseconds), voicefile
    ], check=True, timeout=recordseconds + 8)
    recognizer = KaldiRecognizer(model, 16000)
    words = []
    with wave.open(voicefile, "rb") as audio:
        if audio.getnchannels() != 1 or audio.getsampwidth() != 2 or audio.getframerate() != 16000:
            raise RuntimeError("Microphone did not produce 16 kHz mono 16-bit audio")
        while True:
            data = audio.readframes(4000)
            if not data:
                break
            if recognizer.AcceptWaveform(data):
                words.append(json.loads(recognizer.Result()).get("text", ""))
    words.append(json.loads(recognizer.FinalResult()).get("text", ""))
    return " ".join(words).strip()


def answer(question):
    question = question.strip().lower()
    if not question:
        return "Sorry, I did not hear you clearly. Please try again."
    if "weather" in question or "forecast" in question:
        return "I do not have live weather information connected."
    if "what time" in question or "time is it" in question:
        return "The current time is " + datetime.now().strftime("%I:%M %p")
    if "what day" in question or re.search(r"\bdate\b", question) or "day of the week" in question:
        return "Today is " + datetime.now().strftime("%A, %B %d")
    return askai(question)


def processquestion(question):
    print("You:", question, flush=True)
    changestate("voice", "THINKING")
    try:
        reply = clean(answer(question))
    except Exception as err:
        print("AI error:", type(err).__name__, str(err), flush=True)
        reply = "Sorry, my AI brain is not available right now."
    if not reply:
        reply = "Sorry, I could not generate an answer."
    print("Sunny:", reply, flush=True)
    changestate("voice", "SPEAKING")
    say(reply)
    print("Sunny finished speaking!", flush=True)


# Finalized utterances from Vosk work best if you say "Hey Sunny", pause,
# and then ask your question after Sunny answers "Yes?".
wakepattern = re.compile(r"\bhey\b", re.I)


def wakequestion(phrase):
    match = wakepattern.search(phrase)
    if not match:
        return None
    return phrase[match.end():].strip()


def waitforwake(model):
    print("Waiting for 'Hey'...", flush=True)
    command = ["arecord", "-q", "-D", micdevice, "-f", "S16_LE",
               "-r", "16000", "-c", "1", "-t", "raw"]
    recorder = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
    recognizer = KaldiRecognizer(model, 16000)
    lastpartial = time.monotonic()
    try:
        while not stop.is_set():
            data = recorder.stdout.read(4000)
            if not data:
                raise RuntimeError("Microphone stream stopped. Check arecord -l and micdevice.")
            partial = ""
            if recognizer.AcceptWaveform(data):
                phrase = json.loads(recognizer.Result()).get("text", "").strip()
                if phrase:
                    print("Microphone heard:", phrase, flush=True)
                    question = wakequestion(phrase)
                    if question is not None:
                        print("Wake word detected!", flush=True)
                        waveevent.clear()
                        return ("wake", question)
                    # Somebody is talking; do not interrupt them with a random comment.
                    personalitydelay(10)
                    lastpartial = time.monotonic()
            else:
                partial = json.loads(recognizer.PartialResult()).get("partial", "").strip()
                if partial:
                    lastpartial = time.monotonic()
            # A user wake phrase always takes priority over waving and spontaneous talking.
            if waveevent.is_set() and getstate("voice") == "IDLE":
                waveevent.clear()
                return ("wave", None)
            if not partial and time.monotonic() - lastpartial >= 2 and personalityready():
                return ("personality", None)
    finally:
        # Stop mic capture BEFORE playing any voice, preventing self-wake.
        if recorder.poll() is None:
            recorder.terminate()
        try:
            recorder.wait(timeout=2)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()
        recorder.stdout.close()
    return ("stop", None)

def manualvoice(model):
    print("Manual test mode: press Enter to ask a question, or type q to quit.", flush=True)
    while not stop.is_set():
        command = input("\nPress Enter to talk: ").strip().lower()
        if command == "q":
            break
        try:
            changestate("voice", "LISTENING")
            question = listen(model)
            processquestion(question)
        except Exception as err:
            print("Voice error:", type(err).__name__, str(err), flush=True)
        finally:
            changestate("voice", "IDLE")


def handsfreevoice(model):
    print("Hands-free mode: say 'Hey' to ask a question.", flush=True)
    print("Sunny may occasionally say a playful line when you're nearby and it's quiet.", flush=True)
    while not stop.is_set():
        event = "stop"
        try:
            event, question = waitforwake(model)
            if event == "stop":
                break
            if event == "wave":
                line = random.choice(wavegreetings)
                print("Sunny waves hello:", line, flush=True)
                changestate("voice", "SPEAKING")
                say(line)
                personalitydelay(20)
            elif event == "personality":
                # The audio input has been closed by waitforwake().
                # This reuses your existing TTS function (natural voice or eSpeak).
                line = personalitypick()
                print("Sunny spontaneous:", line, flush=True)
                changestate("voice", "SPEAKING")
                say(line)
                personalitydelay(personalitycooldown())
            elif event == "wake":
                changestate("voice", "LISTENING")
                if not question:
                    say("Yes?")
                    question = listen(model)
                processquestion(question)
                personalitydelay(5 if personalitydemo else 75)
        except Exception as err:
            print("Voice / personality error:", type(err).__name__, str(err), flush=True)
            personalitydelay(20)
            if not stop.is_set():
                time.sleep(1)
        finally:
            changestate("voice", "IDLE")

def main():
    parser = argparse.ArgumentParser(description="Sunny: camera, pan, tilt, AI voice")
    parser.add_argument("--manual", action="store_true", help="Test voice using Enter before hands-free")
    parser.add_argument("--demo", action="store_true", help="Test spontaneous talking after 5 seconds")
    args = parser.parse_args()
    personalityconfigure(args.demo)
    if not wavemodelfile.is_file():
        raise RuntimeError("Missing gesture_recognizer.task. Download the MediaPipe model before running sunny_wave.py")
    if not os.path.isdir(modeldir):
        raise RuntimeError("Vosk model folder not found: " + modeldir)
    print("Loading Sunny's speech model...", flush=True)
    model = Model(modeldir)
    camera = cv2.VideoCapture(0, cv2.CAP_V4L2)
    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    detector = cv2.CascadeClassifier("/usr/share/opencv4/haarcascades/haarcascade_frontalface_default.xml")
    if not camera.isOpened() or detector.empty():
        camera.release()
        raise RuntimeError("Camera or face detector failed")
    global servo
    servo = pi_servo_hat.PiServoHat()
    if not servo.is_connected():
        camera.release()
        raise RuntimeError("SparkFun servo board not found at I2C 0x40")
    servo.restart()
    time.sleep(0.2)
    print("Servo controller initialized!")
    # Do NOT call servo.restart(): it resets the PWM board shared by both servos.
    # These commands may cause initial movement: keep fingers and obstructions clear.
    try:
        movemotor(panchannel, centerangle)
        movemotor(tiltchannel, activeangle)
    except Exception:
        camera.release()
        raise
    vision = threading.Thread(target=visionloop, args=(camera, detector), daemon=True)
    tilt = threading.Thread(target=tiltloop, daemon=True)
    waving = threading.Thread(target=waveworker, daemon=True)
    waving.start()
    vision.start()
    tilt.start()
    print("Sunny ready! Pan=CH0, Tilt=CH1. Ctrl+C to stop.", flush=True)
    try:
        if args.manual:
            manualvoice(model)
        else:
            handsfreevoice(model)
    except (KeyboardInterrupt, EOFError):
        print("\nStopping Sunny...", flush=True)
    finally:
        stop.set()
        vision.join(timeout=3)
        tilt.join(timeout=3)
        waving.join(timeout=3)
        print("Sunny stopped. Servos retain their last commanded angles.", flush=True)


if __name__ == "__main__":
    main()
