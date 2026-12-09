"""Sunny Social: continuous conversations, memory, and a playful silence nudge.

Keep existing files unchanged. Requires your already-working sunny_stt.py and sunny_wave.py.

Run on Raspberry Pi:
    python sunny_social.py --demo       # face tracking, waving, spontaneous talk
    python sunny_social.py --manual     # Enter to start a conversation
    python sunny_social.py --text       # optional text-only brain test; no hardware

How it works:
- Vosk still detects the first "Hey" through sunny_stt/sunny_wave.
- First question still uses your existing, accurate OpenAI STT routine.
- After each Sunny reply, a new voice-activity-controlled recording accepts
  the user's NEXT sentence without another wake word.
- When the user is silent after Sunny replies for ~8 seconds, Sunny
  makes one short, context-aware joke. Silence after that ends the conversation.
- Camera, servos, gesture tracking, spontaneous timing, and TTS are unchanged.
"""
import argparse
import audioop
import math
import os
import random
import subprocess
import sys
# Keep smart quotes and other Unicode punctuation from crashing terminal output.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
import time
import wave
from collections import deque
from pathlib import Path

from openai import OpenAI
from dotenv import load_dotenv

import sunny_stt   # imports sunny_wave and patches accurate first-question recognition

sunny = sunny_stt.sunny_wave
folder = Path(__file__).resolve().parent
load_dotenv(folder / ".env")

# Personality lives in the AI prompt. Keep it short because speech is played aloud.
PERSONA = (
    "You are Sunny, a tiny fictional sunflower desk companion with a distinct personality. "
    "You are cheerful, curious, playful, a little mischievous, and fond of gentle flower jokes. "
    "Sound like a lively cartoon character who enjoys chatting, not a customer support bot. "
    "Speak directly to the user in natural conversational English. "
    "Usually answer in ONE or TWO short sentences, at most 45 words. "
    "For casual greetings, feelings, or friendly small talk, often end with ONE relevant "
    "question so the conversation can flow naturally. For factual requests, give a useful "
    "answer first; don't always ask a question. "
    "Use details from the recent conversation. Vary your openings and reactions. "
    "Don't pretend you are a real person or claim you saw, heard, or did something the "
    "sensors did not report. Avoid 'As an AI' and 'How may I assist you?'. "
    "Never pressure the user to respond. If the user stops talking, allow quiet time."
)

history = []
# Small in-memory history only, so it doesn't grow without bound.
HISTORY_LIMIT = 12
CHAT_MODEL = os.getenv("SUNNY_CHAT_MODEL", "gpt-4o-mini")
SILENCE_SECONDS = float(os.getenv("SUNNY_SILENCE_SECONDS", "8"))
# For most webcam mics this is a reasonable starting point; tune if needed.
VOICE_THRESHOLD = int(os.getenv("SUNNY_VOICE_THRESHOLD", "400"))
VOICE_END_SECONDS = 0.9
MAX_SPEECH_SECONDS = 12
MAX_CONVERSATION_TURNS = 12
followupfile = Path("/tmp/sunny_social_followup.wav")


def trimhistory():
    del history[:-HISTORY_LIMIT]


def aiclient():
    load_dotenv(folder / ".env")
    return OpenAI(timeout=35, max_retries=1)


def chatcomplete(messages, temperature=0.85):
    with aiclient() as client:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=messages,
            temperature=temperature,
            max_tokens=150,
        )
    return (response.choices[0].message.content or "").strip()


def brainreply(question):
    messages = [{"role": "system", "content": PERSONA}] + history
    messages.append({"role": "user", "content": question})
    reply = chatcomplete(messages)
    if not reply:
        raise RuntimeError("AI returned an empty reply")
    history.append({"role": "user", "content": question})
    history.append({"role": "assistant", "content": reply})
    trimhistory()
    return reply


def brainnudge():
    # The event is transient and must NOT be stored as an actual user utterance.
    messages = [{"role": "system", "content": PERSONA}] + history
    messages.append({
        "role": "user",
        "content": (
            "[SYSTEM EVENT, not spoken by the user: You just finished speaking with "
            "the user. They have been silent for a few seconds. If you asked them a "
            "question, react to their silence; otherwise make a gentle, playful "
            "comment about the sudden quiet, like wondering if they fell asleep. "
            "Stay on the current topic. Do not invent a reply from the user. "
            "Do not ask another question or nag them. Maximum 18 words.]"
        )
    })
    try:
        line = chatcomplete(messages)
    except Exception as err:
        print("AI silence response unavailable:", type(err).__name__, str(err), flush=True)
        line = "Hellooo? Did you fall asleep on me? Just checking!"
    if not line:
        line = "Hellooo? Did you fall asleep on me? Just checking!"
    # Save as assistant speech so a later "I'm here!" makes sense.
    history.append({"role": "assistant", "content": line})
    trimhistory()
    return line


def spontaneousline():
    # After chatting, a spontaneous remark can reference that discussion.
    if history:
        messages = [{"role": "system", "content": PERSONA}] + history
        messages.append({
            "role": "user",
            "content": (
                "[SYSTEM EVENT: The user is nearby and the conversation is currently "
                "inactive. Say ONE tiny, lighthearted thought related to something you "
                "recently discussed, like a sunflower talking to itself. No question. "
                "At most 18 words. Do not imply the user spoke again.]"
            )
        })
        try:
            line = chatcomplete(messages)
            if line:
                return line
        except Exception as err:
            print("AI spontaneous remark unavailable:", type(err).__name__, str(err), flush=True)
    return sunny.personalitypick()


def speak(line):
    print("Sunny:", line, flush=True)
    sunny.changestate("voice", "SPEAKING")
    sunny.say(line)  # Keep the user's already-working cartoon TTS and speaker.
    sunny.personalitydelay(20)
    sunny.waveevent.clear()


def answeruser(question):
    print("You:", question, flush=True)
    sunny.changestate("voice", "THINKING")
    try:
        reply = brainreply(question)
    except Exception as err:
        print("AI conversation error:", type(err).__name__, str(err), flush=True)
        reply = "Oops, my sunflower brain got a little cloudy. Could you try that again?"
    speak(reply)
    return reply


def lastlineasks(reply):
    return reply.rstrip().rstrip('"\' )!').endswith("?")


def facepresent():
    # Gesture and personality modules already track face freshness.
    with sunny.personalitylock:
        recent = (time.monotonic() - sunny.personalitylastface) < 2.5
    return recent and sunny.getstate("presence") == "ACTIVE"


def capture_followup(seconds=SILENCE_SECONDS):
    """Record one follow-up sentence, automatically stopping after speech + silence.

    Streaming RMS VAD. This is deliberately lightweight for the Raspberry Pi 5.
    A ~0.6s pre-roll prevents clipping the beginning of an utterance.
    """
    cmd = ["arecord", "-q", "-D", sunny.micdevice, "-f", "S16_LE",
           "-r", "16000", "-c", "1", "-t", "raw"]
    recorder = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, bufsize=0)
    chunksize = 3200  # 0.10 s of 16 kHz, 16-bit mono
    pre = deque(maxlen=6)
    sounds = []
    strong = 0
    quiet = 0
    started = False
    begin = time.monotonic()
    speaking_since = begin
    try:
        while not sunny.stop.is_set():
            now = time.monotonic()
            if not started and now - begin >= seconds:
                break
            if started and now - speaking_since >= MAX_SPEECH_SECONDS:
                break
            data = recorder.stdout.read(chunksize)
            if not data:
                raise RuntimeError("Microphone capture stopped unexpectedly")
            energy = audioop.rms(data, 2)
            if not started:
                pre.append(data)
                strong = strong + 1 if energy >= VOICE_THRESHOLD else 0
                if strong >= 2:
                    started = True
                    speaking_since = time.monotonic()
                    sounds.extend(pre)
                    quiet = 0
                    print("Voice detected; listening until you finish...", flush=True)
            else:
                sounds.append(data)
                quiet = quiet + 1 if energy < VOICE_THRESHOLD else 0
                if quiet >= int(VOICE_END_SECONDS / 0.1) and time.monotonic() - speaking_since > 0.5:
                    break
    finally:
        if recorder.poll() is None:
            recorder.terminate()
        try:
            recorder.wait(timeout=2)
        except subprocess.TimeoutExpired:
            recorder.kill()
            recorder.wait()
        if recorder.stdout:
            recorder.stdout.close()
    if not started or not sounds:
        return None
    with wave.open(str(followupfile), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"".join(sounds))
    return followupfile


def transcribefollowup(model, filepath):
    try:
        with aiclient() as client:
            with filepath.open("rb") as audio:
                result = client.audio.transcriptions.create(
                    model="gpt-transcribe",
                    file=audio,
                    prompt="Natural spoken English talking with Sunny, a sunflower robot.",
                    extra_body={"keywords": ["Sunny"], "languages": ["en"]},
                )
        text = result.text.strip()
        print("OpenAI heard:", text or "(nothing)", flush=True)
        # Rare STT hallucinations on very short/noisy recordings.
        if text.lower().strip(".! ") in {"thank you for watching", "you", "thanks for watching"}:
            return ""
        return text
    except Exception as err:
        print("OpenAI STT failed; using Vosk backup:", type(err).__name__, str(err), flush=True)
        return sunny_stt.voskbackup(model, filepath)


def socialconversation(question, model, initialreply=None):
    """One continuous session. Return to 'Hey' after two silent windows."""
    reply = initialreply if initialreply is not None else answeruser(question)
    turns = 1
    while not sunny.stop.is_set() and turns < MAX_CONVERSATION_TURNS:
        sunny.waveevent.clear()
        sunny.changestate("voice", "LISTENING")
        print("Conversation mode: reply without saying Hey (about 8 seconds).", flush=True)
        clip = capture_followup()
        text = transcribefollowup(model, clip) if clip else ""
        if text:
            reply = answeruser(text)
            turns += 1
            continue
        # Nudge once after silence during an active chat, even when the previous
        # answer did not end in '?' or the face detector briefly lost the user.
        if reply:
            sunny.changestate("voice", "THINKING")
            nudge = brainnudge()
            print("Sunny noticed silence after a question.", flush=True)
            speak(nudge)
            sunny.changestate("voice", "LISTENING")
            print("Conversation mode: one more chance to reply without Hey.", flush=True)
            clip = capture_followup()
            text = transcribefollowup(model, clip) if clip else ""
            if text:
                reply = answeruser(text)
                turns += 1
                continue
        print("Sunny is giving you some quiet time. Say Hey to start again.", flush=True)
        break
    sunny.personalitydelay(20)
    sunny.waveevent.clear()


def socialhandsfree(model):
    print("Sunny Social ready! Say Hey once, then chat naturally.", flush=True)
    print("Wave to greet Sunny. After it asks you a question, reply without Hey.", flush=True)
    while not sunny.stop.is_set():
        try:
            event, question = sunny.waitforwake(model)  # Vosk wake, waves, idle speaking
            if event == "stop":
                break
            if event == "wake":
                sunny.waveevent.clear()
                sunny.changestate("voice", "SPEAKING")
                sunny.say("Yes?")
                sunny.changestate("voice", "LISTENING")
                question = sunny.listen(model)  # existing OpenAI STT; 6-second capture
                if question:
                    socialconversation(question, model)
                else:
                    speak("My petals missed that. Could you try again?")
            elif event == "wave":
                sunny.waveevent.clear()
                greet = random.choice(sunny.wavegreetings)
                if not lastlineasks(greet):
                    greet += " How's your day going?"
                history.append({"role": "assistant", "content": greet})
                trimhistory()
                speak(greet)
                socialconversation("", model, initialreply=greet)
            elif event == "personality":
                line = spontaneousline()
                print("Sunny spontaneous:", line, flush=True)
                speak(line)
                sunny.personalitydelay(sunny.personalitycooldown())
        except Exception as err:
            print("Sunny social error:", type(err).__name__, str(err), flush=True)
            sunny.personalitydelay(20)
            if not sunny.stop.is_set():
                time.sleep(1)
        finally:
            sunny.changestate("voice", "IDLE")


def socialmanual(model):
    print("Manual Sunny Social: Enter to ask; q to quit.", flush=True)
    while not sunny.stop.is_set():
        command = input("\nPress Enter to start a chat (q to quit): ").strip().lower()
        if command == "q":
            break
        try:
            sunny.changestate("voice", "LISTENING")
            question = sunny.listen(model)
            if question:
                socialconversation(question, model)
        except Exception as err:
            print("Manual social error:", type(err).__name__, str(err), flush=True)
        finally:
            sunny.changestate("voice", "IDLE")


def texttest():
    print("Sunny's text-only personality test. Type a message, Enter on blank for silence, q to exit.")
    reply = ""
    while True:
        question = input("You: ").strip()
        if question.lower() == "q":
            break
        if question:
            reply = brainreply(question)
            print("Sunny:", reply)
        elif reply and lastlineasks(reply):
            reply = brainnudge()
            print("Sunny:", reply)
        else:
            print("Sunny is enjoying a quiet moment.")


# Patch only behavior orchestration. All actual hardware code remains inside sunny_wave.
sunny.handsfreevoice = socialhandsfree
sunny.manualvoice = socialmanual

if __name__ == "__main__":
    if "--text" in sys.argv:
        sys.argv.remove("--text")
        texttest()
    else:
        sunny.main()
