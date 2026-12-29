"""Local fake of the Gemini REST endpoint: checks what we send (key header, image part, prompt) and the model fallback."""
import json, os, sys, threading, http.server, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
seen = []
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = self.path.split("/models/")[1].split(":")[0]
        seen.append((model, self.headers.get("x-goog-api-key"), body))
        key = self.headers.get("x-goog-api-key")
        if key == "BADKEY":
            code, out = 400, {"error": {"message": "API key not valid. Please pass a valid API key."}}
        elif model == "m-limited":
            code, out = 429, {"error": {"message": "quota"}}
        else:
            parts = body["contents"][0]["parts"]
            txt = "**NO_TEXT**" if False else ("## وصف\n* صورة قطة على كنبة" if "blind" not in parts[0]["text"] and "كفيف" in parts[0]["text"] else "A cat on a sofa")
            if parts[0]["text"].startswith("Transcribe"): txt = "مرحبا بكم في مصر\nHello"
            code, out = 200, {"candidates": [{"content": {"parts": [{"text": txt}]}}]}
        d = json.dumps(out).encode(); self.send_response(code); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp(); os.environ.update(OCR_CONF=tmp + "/c", OCR_CACHE=tmp + "/k", OCR_GEMINI_BASE="http://127.0.0.1:%d/v1beta" % srv.server_port)
import ocr_core as O
O.save_key("GOODKEY")
img = sys.argv[1]
t = O.describe_image(img, "ar", "image", models=["m-limited", "m-ok"])
assert t.startswith("وصف\nصورة قطة على كنبة") and "m-ok" in t and "m-limited: خطأ 429" in t, repr(t)
assert seen[1][2]["generationConfig"]["maxOutputTokens"] == 32000
pr = seen[1][2]["contents"][0]["parts"][0]["text"]
assert "الوصف:" in pr and "النص الظاهر:" in pr and "حرفيًا" in pr
assert [s[0] for s in seen] == ["m-limited", "m-ok"], seen
b = seen[1][2]["contents"][0]["parts"]
assert b[1]["inline_data"]["mime_type"] == "image/jpeg" and len(b[1]["inline_data"]["data"]) > 100
assert seen[1][1] == "GOODKEY"
print("fallback + request shape + markdown strip: OK ->", repr(t))
print("en:", O.describe_image(img, "en", "screen", models=["m-ok"]))
print("online OCR:", repr(O.ocr_online(img)))
O.save_key("BADKEY")
try: O.describe_image(img, "ar", "image", models=["m-ok"]); print("FAIL no error")
except O.OcrError as e: print("bad key message:", e)
os.remove(O.KEY_FILE); os.environ.pop("GEMINI_API_KEY", None)
try: O.describe_image(img, "ar", "image")
except O.OcrError as e: print("no key message:", e)
print("key file mode when saved:", end=" "); O.save_key("x"); print(oct(os.stat(O.KEY_FILE).st_mode & 0o777))

# all models fail -> real reason listed
os.environ["X"]="1"
try: O.describe_image(img, "ar", "image", models=["m-limited"])
except O.OcrError as e: print("all fail:", e)
t = O.describe_image(img, "ar", "image", models=["gemini-x-flash-lite"]); print("weak model footer:", t.splitlines()[-1])
