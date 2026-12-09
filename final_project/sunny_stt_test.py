
from openai import OpenAI
client = OpenAI()
with open("/tmp/sunnytest.wav", "rb") as audio:
    result = client.audio.transcriptions.create(
        model="gpt-transcribe",
        file=audio,
        prompt="A person is speaking to Sunny, a friendly sunflower robot.",
        extra_body={
            "keywords": ["Sunny"],
            "languages": ["en"]
        }
    )
print("Sunny heard:", result.text)