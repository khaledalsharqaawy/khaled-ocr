"""Any provider: Gemini or an OpenAI-compatible endpoint (OpenAI, OpenRouter, Groq, Ollama, custom)."""
import json, os, sys, tempfile, threading, http.server

T = tempfile.mkdtemp(prefix="ko-prov-")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
os.makedirs(T + "/k", exist_ok=True)
for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY", "GROQ_API_KEY", "OPENROUTER_API_KEY", "MYCORP_API_KEY"):
    os.environ.pop(v, None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))

seen = []
STATE = {"code": 200}


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        seen.append({"path": self.path, "auth": self.headers.get("Authorization"), "model": body.get("model"),
                     "msgs": body.get("messages")})
        if STATE["code"] != 200:
            d = json.dumps({"error": {"message": "nope"}}).encode()
            self.send_response(STATE["code"])
        else:
            d = json.dumps({"choices": [{"message": {"role": "assistant", "content": "نص من المزود التاني"}}]}).encode()
            self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d/v1" % srv.server_port

import ocr_core as O

O.speak = lambda *a, **k: True
O.stop_speech = lambda: None
res = []


def ck(name, cond, extra=""):
    res.append(bool(cond))
    print(("OK   " if cond else "FAIL ") + name, extra)


from PIL import Image, ImageDraw, ImageFont
img = os.path.join(T, "s.png")
im = Image.new("RGB", (700, 120), "white")
ImageDraw.Draw(im).text((690, 40), "زر الإعدادات", fill="black",
                        font=ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf", 15),
                        direction="rtl", anchor="ra")
im.save(img)

ck("gemini is the default provider", O.provider_name() == "gemini" and O.provider_kind() == "gemini")

# --- a custom OpenAI-compatible endpoint with its own key in the environment
O.set_provider("mycorp")
ck("unknown name is accepted as a custom endpoint", O.provider_name() == "mycorp" and O.provider_kind() == "openai")
mode, msg = O.set_read_mode("smart")
ck("smart refuses without a key and says which provider", mode == "local" and "mycorp" in msg, msg[:50])
O.set_provider_base(BASE)
O.set_provider_model("corp-vision-1")
os.environ["MYCORP_API_KEY"] = "CORPKEY1234567890"
ck("key is found in the provider's env var", O.load_key() == "CORPKEY1234567890" and O.key_source()[0] == "env",
   O.key_source())
mode, msg = O.set_read_mode("smart")
ck("smart turns on with that key", mode == "smart", msg[:40])

seen.clear()
r = O.read_image(img, do_speak=False)
ck("reading goes through the OpenAI-compatible endpoint", r.get("engine", "").startswith("mycorp"), r.get("engine"))
ck("it sent the right model and bearer key",
   seen and seen[0]["model"] == "corp-vision-1" and seen[0]["auth"] == "Bearer CORPKEY1234567890", seen[:1])
ck("the picture went as an image_url data URL",
   "image_url" in json.dumps(seen[0]["msgs"]), json.dumps(seen[0]["msgs"])[:80])
ck("the text came back", "نص من المزود" in r.get("raw", ""), r.get("raw", "")[:30])

STATE["code"] = 401
r = O.read_image(img, do_speak=False)
ck("a bad key falls back to local with a clear reason",
   r.get("engine") == "tesseract" and "المفتاح مش مقبول" in r.get("text", ""), r.get("text", "")[:60])
STATE["code"] = 200

# --- ollama on this machine: no key at all
O.set_provider("ollama")
O.set_provider_base(BASE)
O.set_provider_model("llava")
ck("ollama works without any key", O.load_key() == "" and O.provider_kind() == "openai")
seen.clear()
r = O.read_image(img, do_speak=False)
ck("local ollama reads", r.get("engine", "").startswith("ollama") and seen and seen[0]["auth"] is None,
   (r.get("engine"), seen[0]["auth"] if seen else None))

# --- back to gemini, one model, and the voice stays at Google
O.set_provider("gemini")
ck("back to gemini", O.provider_kind() == "gemini" and O.provider_base().endswith("v1beta"))
O.save_conf({**O.load_conf(), "voice": "ai"})
ck("the AI voice only uses a Gemini key", O.gemini_key() == "" and not O.StreamSpeaker.wanted())
O.save_key("GEMINIKEY99990000")
ck("gemini key saved per provider", O.load_key("gemini") == "GEMINIKEY99990000" and O.StreamSpeaker.wanted())
ck("that key does not leak to another provider", O.load_key("groq") == "")
print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
