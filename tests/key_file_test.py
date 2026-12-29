"""المفتاح: أول سطر نضيف بس، ملف فيه تلات مفاتيح يشتغل، والخطأ ما يحتويش مفتاح."""
import os, sys, tempfile, subprocess, json, socket

T = tempfile.mkdtemp(prefix="ko-key-")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
os.makedirs(T + "/c", exist_ok=True)
os.makedirs(T + "/k", exist_ok=True)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O

O.speak = lambda *a, **k: True
O.stop_speech = lambda: None
res = []
K1 = "AIza" + "A" * 35
K2 = "AIza" + "B" * 35
K3 = "AIza" + "C" * 35


def ck(n, c, x=""):
    res.append(bool(c))
    print(("OK   " if c else "FAIL ") + n, x)


def write_key_file(text):
    fp = os.path.join(T + "/c", "gemini.key")
    open(fp, "w").write(text)
    os.chmod(fp, 0o600)
    return fp


# --- a file with three keys on three lines: the first one is used
write_key_file("%s\n%s\n%s\n" % (K1, K2, K3))
ck("three keys in the file: the first one is used", O.load_key() == K1, O.load_key()[:8])
ck("and the header is safe", "\n" not in O.load_key() and " " not in O.load_key())

# --- blank lines, spaces, quotes, CRLF
write_key_file("\r\n   \n\t%s   \r\n\n" % K1)
ck("spaces, blank lines and CRLF are cleaned", O.load_key() == K1, repr(O.load_key()[:10]))

write_key_file('  "%s"  \n' % K1)
ck("quotes around the key are dropped", O.load_key() == K1)

# --- an empty or whitespace-only file is empty, not a crash
write_key_file("   \n\n \t\n")
ck("an empty key file gives an empty key", O.load_key() == "")

# --- clean_key counts what was pasted
one, n = O.clean_key("%s\n%s\n%s" % (K1, K2, K3))
ck("clean_key counts the keys it found", one == K1 and n == 3, (one[:6], n))
one, n = O.clean_key("export GEMINI_API_KEY=%s" % K1)
ck("an 'export ...' paste still yields the key", one == K1, one[:8])

# --- shape check
ck("a real-shaped Gemini key passes", O.key_shape_ok(K1, "gemini"))
ck("a short key is refused", not O.key_shape_ok("AIza123", "gemini"))
ck("a key with a newline is refused", not O.key_shape_ok(K1 + "\n" + K2, "gemini"))
ck("a non-Gemini provider only needs length", O.key_shape_ok("sk-" + "x" * 30, "openai"))

# --- save_key always writes one clean line
O.save_key("%s\n%s\n%s" % (K1, K2, K3), "gemini")
raw = open(os.path.join(T + "/c", "gemini.key")).read()
ck("save_key writes exactly one line", raw.strip() == K1 and "\n" not in raw.strip(), repr(raw))

# --- an error message never carries the key
leak = O.net_reason(ValueError("Invalid header value b'%s\\n%s'" % (K1, K2)))
ck("an exception that quotes the key is scrubbed", K1 not in leak and K2 not in leak, leak[:100])
ck("the scrubbed key still shows its ends", ("AIza" in leak) and leak.count("…") >= 1, leak[:100])
ck("scrub keeps normal text", O.scrub("القراءة فشلت في 3 ثواني") == "القراءة فشلت في 3 ثواني")

O.log("key test with %s inside" % K1)
logged = open(os.path.join(T + "/k", "ocr.log")).read()
ck("the log file has no key in it", K1 not in logged, logged[-80:])

# --- and a real request to a dead port never prints the key
srv = socket.socket(); srv.bind(("127.0.0.1", 0)); port = srv.getsockname()[1]; srv.close()
O.set_provider("custom"); O.set_provider_base("http://127.0.0.1:%d/v1" % port); O.set_provider_model("m")
O.save_key(K1, "custom")
try:
    O._generate([{"role": "user", "parts": [{"text": "hi"}]}], maxout=8, per=5)
    ck("a dead endpoint raises", False)
except O.OcrError as e:
    msg = str(e)
    ck("the failure message has no key in it", K1 not in msg, msg[:120])

# --- the net report has no key in it either
rep = O.net_report()
ck("the net report has no key in it", K1 not in rep and K2 not in rep, rep[:120])

print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
