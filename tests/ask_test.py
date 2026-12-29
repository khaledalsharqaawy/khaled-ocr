"""Ask about the last picture: kept after the read, asked again without a new capture, follow-ups keep the context."""
import json, os, sys, tempfile, threading, http.server

T = tempfile.mkdtemp(prefix="ko-ask-")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
os.makedirs(T + "/k", exist_ok=True)
os.makedirs(T + "/c", exist_ok=True)
for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY"):
    os.environ.pop(v, None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))

calls = []


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        calls.append(b)
        parts = b["contents"][-1]["parts"]
        txt = "الإجابة رقم %d" % len(calls)
        d = json.dumps({"candidates": [{"content": {"parts": [{"text": txt}]}, "finishReason": "STOP"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
import ocr_core as O

O.GEMINI_BASE = "http://127.0.0.1:%d/v1beta" % srv.server_port
O.speak = lambda *a, **k: True
O.stop_speech = lambda: None
res = []


def ck(n, c, x=""):
    res.append(bool(c))
    print(("OK   " if c else "FAIL ") + n, x)


from PIL import Image, ImageDraw
img = os.path.join(T, "shot.png")
im = Image.new("RGB", (600, 200), "white")
ImageDraw.Draw(im).text((20, 20), "Save changes", fill="black")
im.save(img)

try:
    O.ask_last("ايه ده؟")
    ck("asking before any capture is refused with a clear line", False)
except O.OcrError as e:
    ck("asking before any capture is refused with a clear line", "مفيش صورة محفوظة" in str(e), str(e)[:40])

O.save_key("KEY123456789012345")
O.save_last_image(img)
ck("the last picture is kept", O.last_image() and os.path.exists(O.last_image()), O.last_image())
ck("it is a copy, not a link to the capture file", os.path.abspath(O.last_image()) != os.path.abspath(img))

calls.clear()
a1 = O.ask_last("ايه اللي مكتوب في الصورة؟")
ck("the question goes to the provider with the picture", len(calls) == 1 and
   any("inline_data" in p or "inlineData" in p for p in calls[0]["contents"][0]["parts"]))
ck("the answer comes back", "الإجابة رقم 1" in a1, a1[:30])

a2 = O.ask_last("طب ده زرار؟")
ck("a second question needs no new capture", len(calls) == 2 and "الإجابة رقم 2" in a2, a2[:30])
ctx = json.dumps(calls[1]["contents"], ensure_ascii=False)
ck("the follow-up carries the earlier question and answer", "ايه اللي مكتوب" in ctx and "الإجابة رقم 1" in ctx)

os.remove(O.last_image())
try:
    O.ask_last("لسه؟")
    ck("a deleted picture is reported, not crashed on", False)
except O.OcrError as e:
    ck("a deleted picture is reported, not crashed on", "مفيش صورة" in str(e), str(e)[:40])

print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
