"""Final Sunny demo: keep working wave-fix + social chat, add Goodbye detection.

Put beside: sunny_social_wavefix.py, sunny_social_fixed.py, sunny_stt.py,
           sunny_wave.py, gesturetest.py, ai_service.py and the Vosk/model files.

Usage:
    python sunny_final.py --selftest       # safe logic-only tests; no motors/camera/API
    python sunny_final.py --manual         # manual conversation test
    python sunny_final.py --demo           # hands-free full demo

Only conversation orchestration is overridden; all camera, gestures, servos,
OpenAI STT, conversational context, spontaneous remarks and TTS are reused.
"""
import re
import sys
from pathlib import Path

# The actual, already-tested waving module must be imported FIRST so its
# fixed hand detector remains installed. It imports the social/STT stack.
import sunny_social_wavefix as wavefix

sunny = wavefix.sunny
social = wavefix.social

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Recognize explicit conversational farewells, but not ordinary questions
# such as "How do you say goodbye in Spanish?".
GOODBYE_PATTERN = re.compile(
    r"\b(?:good[ -]?bye|bye(?:[ -]?bye)?|see you (?:later|soon|tomorrow)|"
    r"see ya|talk to you later|catch you later|gotta go|got to go|"
    r"i (?:have|need) to go|i should get back to work)\b",
    re.IGNORECASE,
)
QUESTION_PATTERN = re.compile(
    r"\b(?:what|why|how|when|where|who|which|can|could|would|should|"
    r"do|does|did|is|are)\b", re.IGNORECASE
)
NEGATED_GOODBYE_PATTERN = re.compile(
    r"\b(?:don't|do not|didn't|did not|never|not)\s+(?:say(?:ing)?\s+)?good[ -]?bye\b",
    re.IGNORECASE,
)


def isgoodbye(text):
    """Detect an intention to end the conversation (not a question about 'bye')."""
    text = str(text or "").strip()
    if not text or not GOODBYE_PATTERN.search(text):
        return False
    if NEGATED_GOODBYE_PATTERN.search(text):
        return False
    if "?" in text and QUESTION_PATTERN.search(text):
        return False
    return True


def saygoodbye(usertext):
    """One characterful AI farewell; fallback to a fixed line if offline."""
    print("[Goodbye] User ended the conversation:", usertext, flush=True)
    sunny.changestate("voice", "THINKING")
    messages = [{
        "role": "system",
        "content": (
            social.PERSONA + " "
            "The user is saying goodbye and ending this conversation. "
            "As Sunny, say ONE short, playful, warm farewell, at most 22 words. "
            "Do not ask any questions. Do not pressure the user to stay. "
            "Do not claim to be human or that you can see things you haven't seen."
        ),
    }] + list(social.history)
    messages.append({"role": "user", "content": usertext})
    try:
        line = social.chatcomplete(messages, temperature=0.75)
    except Exception as err:
        print("[Goodbye] AI farewell unavailable:", type(err).__name__, str(err), flush=True)
        line = "Bye-bye, sunshine! Don't forget to take a little break. See you soon!"
    if not line:
        line = "Bye-bye, sunshine! Don't forget to take a little break. See you soon!"
    social.history.append({"role": "user", "content": usertext})
    social.history.append({"role": "assistant", "content": line})
    social.trimhistory()
    social.speak(line)
    print("[Goodbye] Chat closed. Waiting for a new Hey.", flush=True)


def socialconversation_goodbye(question, model, initialreply=None):
    """Continuous talk, playful silence response, and explicit goodbye exit."""
    ended = False
    try:
        # Handles 'Hey' -> 'Goodbye Sunny' without entering a conversation.
        if initialreply is None and isgoodbye(question):
            saygoodbye(question)
            ended = True
            return
        reply = initialreply if initialreply is not None else social.answeruser(question)
        turns = 1
        while not sunny.stop.is_set() and turns < social.MAX_CONVERSATION_TURNS:
            sunny.waveevent.clear()
            sunny.changestate("voice", "LISTENING")
            print("[Conversation] Listening: reply normally, no Hey needed.", flush=True)
            clip = social.capture_followup()
            text = social.transcribefollowup(model, clip) if clip else ""
            if text:
                if isgoodbye(text):
                    saygoodbye(text)
                    ended = True
                    return
                reply = social.answeruser(text)
                turns += 1
                continue
            # Existing design: ONE context-aware nudge after user silence.
            if reply:
                sunny.changestate("voice", "THINKING")
                nudge = social.brainnudge()
                print("[Conversation] Silence -> one playful nudge.", flush=True)
                social.speak(nudge)
                sunny.changestate("voice", "LISTENING")
                print("[Conversation] One more chance to respond without Hey.", flush=True)
                clip = social.capture_followup()
                text = social.transcribefollowup(model, clip) if clip else ""
                if text:
                    if isgoodbye(text):
                        saygoodbye(text)
                        ended = True
                        return
                    reply = social.answeruser(text)
                    turns += 1
                    continue
            print("[Conversation] Quiet time. Say Hey to start again.", flush=True)
            break
    finally:
        # Don't let the five-second demo idle chatter immediately undo the goodbye.
        sunny.personalitydelay(60 if ended else 20)
        sunny.waveevent.clear()
        # In --demo the existing hands-free loop switches SPEAKING -> IDLE;
        # here ensure no stale LISTENING state remains if an exception occurs.
        sunny.changestate("voice", "IDLE")


# Patch the original social loop; it remains responsible for face tracking,
# the first 'Hey', greeting, spontaneous comments and all physical hardware.
social.socialconversation = socialconversation_goodbye


def selftest():
    """Run logic-only regression checks, with no mic/camera/motor/API calls."""
    cases_true = [
        "Goodbye, Sunny!", "Bye!", "See you later", "Talk to you later",
        "Alright Sunny, I should get back to work. Goodbye!",
        "I gotta go", "See ya", "Catch you later",
    ]
    cases_false = [
        "How are you today?", "I'm still here", "I'm tired",
        "How do you say goodbye in Spanish?", "Don't say goodbye yet!",
        "What should I do now?", "I'll be back in five minutes",
    ]
    for phrase in cases_true:
        assert isgoodbye(phrase), "Missed farewell: " + phrase
    for phrase in cases_false:
        assert not isgoodbye(phrase), "False farewell: " + phrase
    print("[PASS] Goodbye detection: 8 positive + 7 negative phrases", flush=True)

    # Simulate continuous chat and a goodbye, never opening a real microphone.
    original = {
        "capture": social.capture_followup,
        "transcribe": social.transcribefollowup,
        "answer": social.answeruser,
        "chat": social.chatcomplete,
        "speak": social.speak,
        "nudge": social.brainnudge,
        "history": list(social.history),
    }
    spoken = []
    clips = []
    inputs = iter(["I'm tired from homework", "Goodbye Sunny"])
    try:
        social.capture_followup = lambda: clips.append("clip") or "fake.wav"
        social.transcribefollowup = lambda model, filename: next(inputs)
        social.answeruser = lambda question: spoken.append("reply:" + question) or "You can do it!"
        social.chatcomplete = lambda messages, temperature=0.85: "Bye-bye, sunshine! See you soon!"
        social.speak = lambda line: spoken.append("said:" + line)
        social.brainnudge = lambda: spoken.append("nudge") or "Hello?"
        socialconversation_goodbye("", None, initialreply="Hi! How's your day?")
        assert len(clips) == 2, "Goodbye should stop recordings immediately"
        assert "reply:I'm tired from homework" in spoken, "Normal follow-up skipped"
        assert any("Bye-bye, sunshine" in s for s in spoken), "Farewell was not spoken"
        assert "nudge" not in spoken, "Goodbye wrongly triggered a silence nudge"
        print("[PASS] Conversation -> normal answer -> goodbye -> exit; no nudge", flush=True)
    finally:
        social.capture_followup = original["capture"]
        social.transcribefollowup = original["transcribe"]
        social.answeruser = original["answer"]
        social.chatcomplete = original["chat"]
        social.speak = original["speak"]
        social.brainnudge = original["nudge"]
        social.history[:] = original["history"]
        sunny.waveevent.clear()
        sunny.changestate("voice", "IDLE")
    print("All logic-only tests passed. Hardware still requires the live demo test.", flush=True)


def demoreport(paths):
    """Summarize REAL hardware demo logs; reports evidence, not guessed success."""
    checks = [
        ("Camera face tracking", ["Face:"]),
        ("Open-palm / wave detected", ["[Gesture] Detected:"]),
        ("Wave greeting queued", ["[Gesture] Greeting queued"]),
        ("Five-second spontaneous remark", ["Sunny spontaneous:"]),
        ("Hey wake word", ["Wake word detected!"]),
        ("OpenAI heard user speech", ["OpenAI heard:"]),
        ("Sunny speech attempted", ["Sunny: "]),
        ("Continuous conversation", ["[Conversation] Listening:"]),
        ("Playful silence reaction", ["[Conversation] Silence -> one playful nudge."]),
        ("Goodbye session exit", ["[Goodbye] Chat closed."]),
        ("Returning to resting mode", ["presence -> RESTING"]),
    ]
    errors = (
        "Traceback (most recent call last)", "Sunny social error:",
        "Manual social error:", "[Gesture] ERROR:",
        "Camera / pan error:", "Tilt error:",
        "Microphone capture stopped unexpectedly",
    )
    allclear = True
    for file in paths:
        path = Path(file)
        if not path.is_file():
            print("Missing log:", path, flush=True)
            allclear = False
            continue
        data = path.read_text(encoding="utf-8", errors="replace")
        print("\nDemo report:", path.name, flush=True)
        for label, markers in checks:
            count = sum(data.count(marker) for marker in markers)
            if label == "OpenAI heard user speech":
                count = sum(1 for line in data.splitlines()
                            if "OpenAI heard:" in line and
                            not any(x in line for x in ["(nothing)", "(silence)"]))
            print("  {} {:<30} {:>3}".format("[OK]" if count else "[MISSING]", label, count), flush=True)
            if not count:
                allclear = False
        bad = [(error, data.count(error)) for error in errors if error in data]
        if bad:
            print("  [ERROR] Issues seen:", bad, flush=True)
            allclear = False
        else:
            print("  [OK] No fatal error markers found", flush=True)
    print("\nResult:", "All expected milestones observed in supplied logs." if allclear else
          "Some milestones were not observed, or errors occurred. Review the logs.", flush=True)
    print("Note: log checks cannot confirm audio quality, gesture accuracy, or safe servo motion.", flush=True)
    return allclear


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.argv.remove("--selftest")
        selftest()
    elif "--report" in sys.argv:
        position = sys.argv.index("--report")
        files = sys.argv[position + 1:]
        if not files:
            print("Usage: python sunny_final.py --report sunny_demo_1.log [more.log]", flush=True)
            sys.exit(2)
        sys.exit(0 if demoreport(files) else 1)
    else:
        print("Sunny Final: wave-fix + AI conversation + Goodbye Detection enabled.", flush=True)
        sunny.main()
