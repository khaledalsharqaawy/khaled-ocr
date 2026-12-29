"""The smart read mode: off by default, switched with set-read / toggle-read, refused without a key,
falling back to the local engine when the model fails, and never touching the network in local mode."""
import json, os, sys, tempfile, threading, http.server

T = tempfile.mkdtemp(prefix="ko-smart-")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
os.makedirs(T + "/k", exist_ok=True)
HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.path.join(HERE, "..", "payload")
sys.path.insert(0, PAYLOAD)

calls = []
MODE = {"fail": False}


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        calls.append(self.path)
        if MODE["fail"]:
            d = b'{"error":{"message":"quota"}}'
            self.send_response(429)
        else:
            d = json.dumps({"candidates": [{"content": {"parts": [{"text": "نص من جيميني\nHello"}]},
                                            "finishReason": "STOP"}]}).encode()
            self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
import ocr_core as O

O.GEMINI_BASE = os.environ["OCR_GEMINI_BASE"]
O.speak = lambda *a, **k: True
O.stop_speech = lambda: None
res = []


def ck(name, cond, extra=""):
    res.append(bool(cond))
    print(("OK   " if cond else "FAIL ") + name, extra)


from PIL import Image, ImageDraw, ImageFont
NASKH = "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf"
img = os.path.join(T, "screen.png")
im = Image.new("RGB", (900, 300), "white")
d = ImageDraw.Draw(im)
y = 20
for line in ("الإعدادات العامة للحساب", "تم حفظ التغييرات بنجاح", "اضغط على الزر للمتابعة"):
    d.text((880, y), line, fill="black", font=ImageFont.truetype(NASKH, 15), direction="rtl", anchor="ra")
    y += 30
im.save(img)

ck("smart is the default once there is a key", O.read_mode() == "local" and O.default_engine() == "tesseract",
   "no key yet: reads locally until he adds one")
mode, msg = O.set_read_mode("smart")
ck("smart without a key is refused, with the reason", mode == "local" and "set-key" in msg, msg)
O.save_key("AIza" + "G" * 35)
ck("a key alone makes smart the default, with no extra switch", O.default_engine() == "gemini" and O.read_mode() == "smart")
mode, msg = O.set_read_mode("smart")
ck("with a key smart turns on", mode == "smart" and O.default_engine() == "gemini", msg)
ck("the message says the picture leaves the machine", "بتطلع لسيرفرات" in msg, msg[:60])

calls.clear()
r = O.read_image(img, do_speak=False)
ck("smart reads through the model", r.get("engine") == "gemini" and "جيميني" in r.get("raw", ""), r.get("engine"))
ck("it really called the API", len(calls) >= 1, calls[:1])

mode, msg = O.toggle_read()
ck("toggle-read goes back to local", mode == "local" and O.default_engine() == "tesseract", mode)
calls.clear()
r = O.read_image(img, do_speak=False)
ck("local reads without any network call", not calls and r.get("engine") == "tesseract", (len(calls), r.get("engine")))
ck("local still returns text without the network", len(r.get("raw", "")) > 5, r.get("raw", "")[:40])

O.set_read_mode("smart")
MODE["fail"] = True
r = O.read_image(img, do_speak=False)
ck("when the model fails it falls back to local and says so",
   r.get("engine") == "tesseract" and "الذكاء الاصطناعي" in r.get("text", ""), r.get("engine"))
MODE["fail"] = False
c = O.compare_read(img, do_print=False)
ck("compare runs both engines on the same picture",
   c["local"].get("ok") and c["smart"].get("ok") and c["local"]["text"] != c["smart"]["text"],
   (c["local"].get("secs"), c["smart"].get("ok")))

O.set_read_mode("local")
print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
