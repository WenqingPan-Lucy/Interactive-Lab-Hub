
import os
from dotenv import load_dotenv
from openai import OpenAI
# Load the API key
load_dotenv()
key = os.getenv("OPENAI_API_KEY")
if not key:
    raise ValueError("OpenAI API key not found in .env")
# Connect to OpenAI
client = OpenAI(api_key=key, timeout=25.0, max_retries=1)
def askai(question):
    response = client.responses.create(
        model="gpt-5.4-mini",
        instructions="You are Sunny, a friendly sunflower-shaped AI desktop assistant. You are cheerful, cute, and helpful. Answer in simple conversational English. Keep your answers short, usually one or two sentences. Do not use emojis or special symbols because your responses will be spoken aloud.",
        input=question,
        max_output_tokens=180
    )
    return response.output_text
if __name__ == "__main__":
    print("Sunny AI is ready!")
    question = input("Ask Sunny: ").strip()
    if question:
        try:
            answer = askai(question)
            print("Sunny:", answer)
        except Exception as e:
            print("API request failed:", type(e).__name__)
            print("Details:", str(e))
    else:
        print("Please enter a question.")
