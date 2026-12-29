"""Latency work: streaming vision -> first-sentence AI voice, fast OCR models/low thinking/smaller upload, describe keeps full quality."""
import base64, json, os, subprocess, sys, tempfile, threading, time, http.server
T = tempfile.mkdtemp(); os.makedirs(T + "/bin"); os.makedirs(T + "/k")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T, PATH=T + "/bin:" + os.environ["PATH"])
def script(n, b): open(T + "/bin/" + n, "w").write("#!/bin/bash\n" + b); os.chmod(T + "/bin/" + n, 0o755)
script("paplay", 'echo "$(date +%%s.%%N) PLAY" >> %s/k/played.txt\ncat > /dev/null\n' % T)
script("auto-tts", '[ "$1" = speak ] && echo "LOCAL: $(cat)" >> %s/k/local.txt\n' % T)
seen = []
tts_texts = []
STREAM = {"parts": [("جملة أولى مهمة جدا. ", 0.3), ("جملة تانية فيها كلام كتير عشان نعدي الحد الأدنى للطول ونشوف التقسيم بيشتغل. ", 0.3), ("Third sentence in English with numbers 13.5 g/dL and 4.2 mmol/L and more. ", 2.5), ("آخر سطر.", 0.1)], "mode": "ok"}
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m = self.path.split("/models/")[1].split(":")[0]; stream = "streamGenerateContent" in self.path
        gc = body["generationConfig"]
        if gc.get("responseModalities") == ["AUDIO"]:
            tts_texts.append(body["contents"][0]["parts"][0]["text"])
            d = json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(b"\1\0" * 400).decode()}}]}}]}).encode()
            time.sleep(0.4); self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d); return
        seen.append((m, stream, gc, body))
        if "thinkingConfig" in gc and m == "gemini-3.5-flash-lite" and STREAM["mode"] == "think400":
            d = json.dumps({"error": {"message": "bad request"}}).encode(); self.send_response(400); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d); return
        if not stream:
            d = json.dumps({"candidates": [{"content": {"parts": [{"text": "نص كامل"}]}}]}).encode(); self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d); return
        self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
        parts = STREAM["parts"] if STREAM["mode"] != "notext" else [("NO_TEXT", 0.1)]
        for i, (t, dl) in enumerate(parts):
            time.sleep(dl)
            self.wfile.write(("data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": t}]}, "finishReason": "STOP" if i == len(parts) - 1 else None}]}) + "\r\n\r\n").encode()); self.wfile.flush()
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O
O.GEMINI_BASE = os.environ["OCR_GEMINI_BASE"]; O.save_key("AIza" + "K" * 35); O.save_conf({"voice": "ai"})
img = sys.argv[1]
rd = lambda f: open(T + "/k/" + f).read() if os.path.exists(T + "/k/" + f) else ""
res = []
def ck(n, c, x=""): res.append(bool(c)); print(("OK   " if c else "FAIL ") + n, x)
# 1. streaming OCR: voice starts on the first sentence, long before the stream ends (stream takes ~3.2 s)
open(T + "/k/played.txt", "w").close()
t0 = time.time(); r = O.read_image(img, engine="gemini")
t_total = time.time() - t0
time.sleep(5)
plays = [float(l.split()[0]) for l in rd("played.txt").splitlines()]
ck("OCR text complete", r["raw"].replace(" ", "") == "".join(p for p, _ in STREAM["parts"]).replace(" ", ""), repr(r["raw"][:60]))
ck("first audio before the vision answer finished", plays and plays[0] - t0 < t_total - 0.5, "first audio at +%.1fs, full text at +%.1fs" % (plays[0] - t0, t_total) if plays else "no audio")
ck("all chunks played (%d)" % len(plays), len(plays) >= 3)
ck("not spoken twice / no local fallback", not rd("local.txt"))
s1 = seen[0]
ck("OCR uses fast model first, stream endpoint, low thinking, <=2000px JPEG", s1[0] == "gemini-3.5-flash-lite" and s1[1] and s1[2].get("thinkingConfig") == {"thinkingLevel": "low"}, (s1[0], s1[1], s1[2]))
import io
b = s1[3]["contents"][0]["parts"][1]["inline_data"]; raw = base64.b64decode(b["data"])
from PIL import Image
w, h = Image.open(io.BytesIO(raw)).size; ck("upload size", max(w, h) <= 2000 and b["mime_type"] == "image/jpeg", (w, h))
print(subprocess.run([sys.executable, O.__file__.replace("ocr_core.py", "ocr_cli.py"), "timing"], env=dict(os.environ), capture_output=True, text=True).stdout)
# 2. thinking rejected -> same model retried plainly
STREAM["mode"] = "think400"; seen.clear(); O.stop_speech(); O.read_image(img, do_speak=False, engine="gemini")
ck("400 on thinking -> retried plain on the same model", [(x[0], "thinkingConfig" in x[2]) for x in seen[:2]] == [("gemini-3.5-flash-lite", True), ("gemini-3.5-flash-lite", False)], [(x[0], "thinkingConfig" in x[2]) for x in seen[:2]])
# 3. description: quality path, strongest model first, full size, no forced low thinking, spoken on first sentence
STREAM["mode"] = "ok"; seen.clear(); open(T + "/k/played.txt", "w").close()
d = O.describe_and_speak(img, "ar", "image"); time.sleep(4)
x = seen[0]; ck("describe keeps quality: gemini-4-hydrogen first, no thinking override", x[0] == "gemini-4-hydrogen" and "thinkingConfig" not in x[2], (x[0], x[2]))
ck("describe voice streamed", len(rd("played.txt").splitlines()) >= 3 and not rd("local.txt"))
ck("footer not spoken but shown", "معلومات تقنية" in d["text"])
# 4. speed quality: strongest models for OCR too
O.save_conf({"voice": "ai", "speed": "quality"}); seen.clear(); O.read_image(img, do_speak=False, engine="gemini")
ck("set speed quality -> strongest first, no low thinking", seen[0][0] == "gemini-4-hydrogen" and "thinkingConfig" not in seen[0][2], seen[0][0])
O.save_conf({"voice": "ai"})
# 5. NO_TEXT is never spoken
STREAM["mode"] = "notext"; O.stop_speech(); open(T + "/k/played.txt", "w").close()
r = O.read_image(img, engine="gemini"); time.sleep(2)
ck("NO_TEXT never sent to the voice", not any("NO_TEXT" in t for t in tts_texts), tts_texts[-2:])
tts_texts.clear()
# 6. TTS quota dies on the streamed read -> rest read locally (covered by voice_test), local voice mode never streams
STREAM["mode"] = "ok"; O.save_conf({"voice": "local"}); seen.clear(); open(T + "/k/local.txt", "w").close(); O.stop_speech()
r = O.read_image(img, engine="gemini"); time.sleep(1)
ck("local voice: speaks the full text once through Auto TTS", rd("local.txt").count("LOCAL:") >= 1 and "نص كامل" in rd("local.txt"))
O.stop_speech(); print("leftovers:", subprocess.run("ps -eo args | grep -E 'ai-speak' | grep -v grep", shell=True, capture_output=True, text=True).stdout.strip() or "none")
sys.exit(0 if all(res) else 1)
