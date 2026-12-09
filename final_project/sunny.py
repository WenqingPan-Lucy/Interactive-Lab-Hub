
import subprocess
import wave
import json
from datetime import datetime
from vosk import Model, KaldiRecognizer, SetLogLevel
from ai_service import askai
SetLogLevel(-1)
print("Loading Sunny's speech model...")
model = Model("vosk-model-small-en-us-0.15")
def listen():
    print("Sunny is listening! Speak now.")
    subprocess.run(["arecord", "-q", "-D", "plughw:2,0", "-f", "S16_LE", "-r", "16000", "-c", "1", "-d", "5", "sunnyvoice.wav"], check=True)
    audio = wave.open("sunnyvoice.wav", "rb")
    rec = KaldiRecognizer(model, audio.getframerate())
    result = []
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
    audio.close()
    return " ".join(result)
def answer(question):
    question = question.lower().strip()
    if not question:
        return "Sorry, I did not hear you clearly."
    if "weather" in question or "forecast" in question:
        return "I cannot check live weather yet, but I can answer other questions."
    if "what time" in question or "time is it" in question:
        now = datetime.now().strftime("%I:%M %p")
        return "The current time is " + now
    if "what day" in question or "date" in question or "day of the week" in question:
        today = datetime.now().strftime("%A, %B %d")
        return "Today is " + today
    return askai(question)
def speak(text):
    subprocess.run(["espeak-ng", "-v", "en-us", "-s", "150", "-w", "sunnyreply.wav", text], check=True)
    subprocess.run(["pw-play", "sunnyreply.wav"], check=True)
print("Sunny is ready!")
print("Press Enter to talk. Type q to quit.")
try:
    while True:
        command = input("\nPress Enter to talk: ")
        if command.lower().strip() == "q":
            break
        question = listen()
        print("You:", question)
        try:
            reply = answer(question)
        except Exception as e:
            print("AI error:", type(e).__name__)
            reply = "Sorry, I cannot connect to my AI brain right now."
        reply = reply.encode("ascii", "ignore").decode("ascii")
        print("Sunny:", reply)
        speak(reply)
        print("Sunny finished speaking!")
except KeyboardInterrupt:
    print("\nSunny stopped.")
