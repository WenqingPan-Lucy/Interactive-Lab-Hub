"""Add Sunny's spontaneous personality to an existing sunny_full.py.

Run once on Raspberry Pi in final_project:
    python add_sunny_personality.py

Creates a NEW sunny_personality.py. Does not overwrite sunny_full.py.
"""
from pathlib import Path
import ast

folder = Path(__file__).resolve().parent
source = folder / "sunny_full.py"
target = folder / "sunny_personality.py"

personalitycode = '''# Sunny personality: local lines, no new API calls for choosing what to say.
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
        personalitynext = time.monotonic() + (15 if demo else 75)

def personalityface():
    # Called by the EXISTING camera thread; never open a second camera.
    global personalitylastface, personalitynext
    now = time.monotonic()
    with personalitylock:
        if now - personalitylastface > 3:
            personalitynext = max(personalitynext, now + (15 if personalitydemo else 75))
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

'''

wakecode = '''def waitforwake(model):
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
                        return ("wake", question)
                    # Somebody is talking; do not interrupt them with a random comment.
                    personalitydelay(10)
                    lastpartial = time.monotonic()
            else:
                partial = json.loads(recognizer.PartialResult()).get("partial", "").strip()
                if partial:
                    lastpartial = time.monotonic()
            # A user wake phrase always takes priority over spontaneous talking.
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

'''

handsfreecode = '''def handsfreevoice(model):
    print("Hands-free mode: say 'Hey' to ask a question.", flush=True)
    print("Sunny may occasionally say a playful line when you're nearby and it's quiet.", flush=True)
    while not stop.is_set():
        event = "stop"
        try:
            event, question = waitforwake(model)
            if event == "stop":
                break
            if event == "personality":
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
                personalitydelay(15 if personalitydemo else 75)
        except Exception as err:
            print("Voice / personality error:", type(err).__name__, str(err), flush=True)
            personalitydelay(20)
            if not stop.is_set():
                time.sleep(1)
        finally:
            changestate("voice", "IDLE")

'''

def replace_between(data, begin, end, replacement):
    left = data.find(begin)
    if left == -1:
        raise ValueError("Cannot find function: " + begin.strip())
    right = data.find(end, left + len(begin))
    if right == -1:
        raise ValueError("Cannot find end of function: " + end.strip())
    return data[:left] + replacement + data[right:]


def build(data):
    if "def personalityready():" in data:
        raise ValueError("Personality code already present; do not install twice")
    marker = "def changestate(name, value):"
    if data.count(marker) != 1:
        raise ValueError("Cannot find the original changestate() anchor")
    # Import random just once; preserve all existing imports and TTS modifications.
    data = data.replace("import argparse\n", "import argparse\nimport random\n", 1)
    data = data.replace(marker, personalitycode + marker, 1)
    # The original camera already detects face; share that event with Personality.
    old = "                lastseen = now\n                seen = min(seen + 1, 3)"
    new = "                lastseen = now\n                personalityface()\n                seen = min(seen + 1, 3)"
    if data.count(old) != 1:
        raise ValueError("Camera code differs: cannot safely add face detection hook")
    data = data.replace(old, new, 1)
    data = replace_between(data, "def waitforwake(model):\n", "def manualvoice(model):\n", wakecode)
    data = replace_between(data, "def handsfreevoice(model):\n", "def main():\n", handsfreecode)
    oldargs = '    args = parser.parse_args()\n'
    if data.count(oldargs) != 1:
        raise ValueError("Cannot find main() argument parser")
    data = data.replace(oldargs, '    parser.add_argument("--demo", action="store_true", help="Test spontaneous talking after 15 seconds")\n' + oldargs + '    personalityconfigure(args.demo)\n', 1)
    ast.parse(data)
    return data


def main():
    if not source.exists():
        raise SystemExit("Cannot find sunny_full.py in this folder. Put this installer beside sunny_full.py.")
    if target.exists():
        raise SystemExit("sunny_personality.py already exists. Original not changed. Rename it if you want a new version.")
    try:
        data = build(source.read_text(encoding="utf-8"))
    except (ValueError, SyntaxError) as err:
        raise SystemExit("SAFE STOP: no files changed. " + str(err))
    target.write_text(data, encoding="utf-8")
    print("Created:", target)
    print("Original sunny_full.py was NOT changed.")
    print("Test: python sunny_personality.py --demo")
    print("Normal: python sunny_personality.py")
    print("Note: spontaneous speaking works in Hands-Free mode, not --manual mode.")

if __name__ == "__main__":
    main()
