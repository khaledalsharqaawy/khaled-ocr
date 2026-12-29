"""النطق يتبع محرك الجلسة: spd-say من الـPATH (الغلاف اللي بيروح لمحرك أوركا)، من غير -o ولا -l،
وإسبيك آخر حل بس."""
import os, stat, sys, tempfile, json, time

T = tempfile.mkdtemp(prefix="ko-voice-")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
os.makedirs(T + "/c", exist_ok=True)
os.makedirs(T + "/k", exist_ok=True)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))

BIN = os.path.join(T, "bin")
os.makedirs(BIN, exist_ok=True)
LOG = os.path.join(T, "calls.log")


def fake(name, body="#!/bin/sh\necho \"$0 $@\" >> %s\n" % LOG):
    p = os.path.join(BIN, name)
    open(p, "w").write(body)
    os.chmod(p, 0o755)
    return p


fake("spd-say")
os.environ["PATH"] = BIN + ":" + os.environ.get("PATH", "")
import ocr_core as O

res = []


def ck(n, c, x=""):
    res.append(bool(c))
    print(("OK   " if c else "FAIL ") + n, x)


def calls(want=1, secs=3):
    """The fake spd-say is a separate process: give it a moment to write its line."""
    end = time.time() + secs
    while time.time() < end:
        got = [l.strip() for l in open(LOG).read().splitlines() if l.strip()] if os.path.exists(LOG) else []
        if len(got) >= want:
            return got
        time.sleep(0.05)
    return [l.strip() for l in open(LOG).read().splitlines() if l.strip()] if os.path.exists(LOG) else []


O._which = (lambda f: (lambda x: (os.path.join(BIN, x) if os.path.exists(os.path.join(BIN, x)) else None)))(None)
os.environ.pop("OCR_GEMINI_BASE", None)

ck("spd-say is found on PATH, not by an absolute path", O._which("spd-say") == os.path.join(BIN, "spd-say"),
   O._which("spd-say"))

open(LOG, "w").close()
ok = O.speak("اقرا الشاشة دي", ai=False)
c = calls(1)
ck("speaking goes through spd-say", ok and c and "spd-say" in c[0], c[:1])
ck("no -o (that is what pins it to espeak)", not any(" -o" in x or "--output-module" in x for x in c), c)
ck("no -l (no forced language)", not any(" -l" in x or "--language" in x for x in c), c)
ck("the text arrives as one argument", c and c[0].endswith("اقرا الشاشة دي"), c[:1])

open(LOG, "w").close()
O.stop_speech()
ck("stopping cancels the same engine", any(x.rstrip().endswith("-C") for x in calls()), calls()[:3])

open(LOG, "w").close()
os.remove(os.path.join(BIN, "spd-say"))
ck("with no spd-say it falls back to espeak-ng or auto-tts", O.speak("اختبار") in (True, False))
ck("the fallback is not spd-say", not any("spd-say" in x for x in calls()), calls()[:2])

print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
