"""Sunny with OpenAI speech recognition for full questions.

Usage:
    python sunny_stt.py --manual
    python sunny_stt.py --demo

This is a safe wrapper around your existing sunny_wave.py:
- Vosk remains the wake-word listener ("Hey" as configured in sunny_wave.py).
- After Sunny says "Yes?", OpenAI transcribes your whole next utterance.
- Face tracking, waving, spontaneous speaking, TTS, and servos are unchanged.
- If the cloud request fails, Vosk transcribes the *same recording* as a backup.
"""
import json
import os
import subprocess
import wave
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI
from vosk import KaldiRecognizer

import sunny_wave

folder = Path(__file__).resolve().parent
load_dotenv(folder / ".env")


def voskbackup(model, filepath):
    """Use existing Vosk model on the WAV already captured, without re-recording."""
    recognizer = KaldiRecognizer(model, 16000)
    parts = []
    with wave.open(str(filepath), "rb") as audio:
        if audio.getnchannels() != 1 or audio.getsampwidth() != 2 or audio.getframerate() != 16000:
            raise RuntimeError("Recorded audio should be 16 kHz mono 16-bit WAV")
        while True:
            chunk = audio.readframes(4000)
            if not chunk:
                break
            if recognizer.AcceptWaveform(chunk):
                parts.append(json.loads(recognizer.Result()).get("text", ""))
    parts.append(json.loads(recognizer.FinalResult()).get("text", ""))
    return " ".join(p for p in parts if p).strip()


def listencloud(model):
    """Capture a question with the existing microphone; transcribe via OpenAI."""
    print("Sunny is listening (OpenAI speech recognition)...", flush=True)
    filepath = Path(sunny_wave.voicefile)
    seconds = sunny_wave.recordseconds
    command = [
        "arecord", "-q", "-D", sunny_wave.micdevice,
        "-f", "S16_LE", "-r", "16000", "-c", "1",
        "-d", str(seconds), str(filepath),
    ]
    subprocess.run(command, check=True, timeout=seconds + 8)

    try:
        # Also supports keys already exported in the current Terminal session.
        load_dotenv(folder / ".env")
        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is missing; check your .env or shell environment")
        with OpenAI(timeout=35, max_retries=1) as client:
            with filepath.open("rb") as audio:
                result = client.audio.transcriptions.create(
                    model="gpt-transcribe",
                    file=audio,
                    prompt="An English conversation with Sunny, a friendly sunflower robot.",
                    extra_body={"keywords": ["Sunny"], "languages": ["en"]},
                )
        text = result.text.strip()
        print("OpenAI heard:", text or "(silence)", flush=True)
        return text
    except Exception as err:
        print("OpenAI STT error:", type(err).__name__, str(err), flush=True)
        print("Using offline Vosk backup for the same recording.", flush=True)
        text = voskbackup(model, filepath)
        print("Vosk backup heard:", text or "(silence)", flush=True)
        return text


# Important: if the user says "Hey, how are you?" all in one breath,
# the wake-word Vosk decoder may mis-transcribe the question. To guarantee
# accurate OpenAI recognition, always ask the user to repeat after "Yes?".
originalwaitforwake = sunny_wave.waitforwake


def waitforwakecloud(model):
    event, question = originalwaitforwake(model)
    if event == "wake":
        if question:
            print("Wake word detected. Please say the full question after 'Yes?'.", flush=True)
        return "wake", None
    return event, question


sunny_wave.listen = listencloud
sunny_wave.waitforwake = waitforwakecloud

if __name__ == "__main__":
    print("Sunny upgrade: Vosk wake word + OpenAI full-sentence recognition", flush=True)
    sunny_wave.main()
