
import subprocess
import wave
import json
from datetime import datetime
from vosk import Model, KaldiRecognizer, SetLogLevel
SetLogLevel(-1)
print("Loading Sunny's speech model...")
model = Model("vosk-model-small-en-us-0.15")
print("Sunny is ready! Ask me a question.")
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
question = " ".join(result).lower()
print("You:", question)

if not question:
    answer = "Sorry, I did not hear you clearly."
elif "weather" in question or "forecast" in question:
    answer = "I cannot check the weather yet, but I will learn soon!"
elif "time" in question:
    now = datetime.now().strftime("%I:%M %p")
    answer = "The current time is " + now
elif "date" in question or "what day" in question or "day of the week" in question:
    today = datetime.now().strftime("%A, %B %d")
    answer = "Today is " + today
else:
    answer = "I heard your question, but my AI brain is not connected yet."

print("Sunny:", answer)
subprocess.run(["espeak-ng", "-v", "en-us", "-s", "150", "-w", "sunnyreply.wav", answer], check=True)
subprocess.run(["pw-play", "sunnyreply.wav"], check=True)
print("Sunny finished speaking!")
