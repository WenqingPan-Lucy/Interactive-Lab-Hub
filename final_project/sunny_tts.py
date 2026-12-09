"""Natural voice for Sunny.

Quick test: python sunny_tts.py
In sunny_full.py, replace the existing say() body with:
    from sunny_tts import say as sunny_say
    def say(text):
        sunny_say(text)

Uses existing .env OPENAI_API_KEY and pw-play audio output.
"""
import subprocess
from pathlib import Path
from dotenv import load_dotenv
from openai import OpenAI

folder = Path(__file__).resolve().parent
load_dotenv(folder / ".env")
voice = "coral"
replyfile = folder / "sunnyreply.wav"
instructions = (
    "You are Sunny, an adorable little sunflower character "
    "from a cheerful children's cartoon. "
    "Speak in a cute, youthful, bright, high-pitched sounding voice. "
    "Sound bubbly, playful, innocent, energetic and full of curiosity. "
    "Use expressive intonation, happy little reactions, "
    "and a warm smile in your voice. "
    "Speak like a lovable animated mascot, not a formal AI assistant. "
    "Keep the delivery natural, clear, and slightly bouncy. "
    "Avoid sounding robotic, serious, monotone, or overly dramatic."
)

def say(text):
    text = str(text).strip()
    if not text:
        return
    try:
        client = OpenAI(timeout=35, max_retries=1)
        with client.audio.speech.with_streaming_response.create(
            model="gpt-4o-mini-tts",
            voice=voice,
            input=text,
            instructions=instructions,
            response_format="wav",
            speed=1.08,
        ) as response:
            response.stream_to_file(replyfile)
    except Exception as err:
        print("Cloud TTS unavailable, using eSpeak:", type(err).__name__, str(err), flush=True)
        subprocess.run([
            "espeak-ng", "-v", "en-us", "-s", "150",
            "-w", str(replyfile), text
        ], check=True)
    subprocess.run(["pw-play", str(replyfile)], check=True)

if __name__ == "__main__":
    say("Hey there! I'm Sunny, your cheerful little sunflower friend! "
        "I'm so excited to see you today. What shall we explore together?")
