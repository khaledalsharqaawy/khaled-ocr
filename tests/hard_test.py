"""Hard deadlines: a slow-trickle or hanging Gemini call is cut at its limit (not minutes); a slow TTS chunk is read locally; TTS health skips 429 models."""
import base64, json, os, sys, tempfile, threading, time, http.server
T = tempfile.mkdtemp(); os.makedirs(T + "/bin"); os.makedirs(T + "/k")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T, PATH=T + "/bin:" + os.environ["PATH"])
def script(n, b): open(T + "/bin/" + n, "w").write("#!/bin/bash\n" + b); os.chmod(T + "/bin/" + n, 0o755)
script("paplay", 'echo PLAY >> %s/k/played.txt\ncat > /dev/null\n' % T)
script("auto-tts", '[ "$1" = speak ] && echo "LOCAL: $(cat)" >> %s/k/local.txt\n' % T)
MODE = {"v": "hang"}; tts_hits = []
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m = self.path.split("/models/")[1].split(":")[0]
        try:
            if body["generationConfig"].get("responseModalities") == ["AUDIO"]:
                tts_hits.append(m); txt = body["contents"][0]["parts"][0]["text"]
                if m == "gemini-3.8-flash-tts":
                    d = b'{"error":{"message":"quota"}}'; self.send_response(429); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d); return
                if "SLOWCHUNK" in txt or MODE["v"] == "ttsslow":
                    time.sleep(20)
                d = json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(b"\1\0" * 400).decode()}}]}}]}).encode()
                self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d); return
            if MODE["v"] == "hang":
                time.sleep(30); return
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            for i in range(100):                      # trickle: a bit of text every 2 s, never ends
                self.wfile.write(("data: " + json.dumps({"candidates": [{"content": {"parts": [{"text": "كلمة %d. " % i}]}}]}) + "\r\n\r\n").encode()); self.wfile.flush(); time.sleep(2)
        except Exception: pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
os.environ["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
import ocr_core as O
O.GEMINI_BASE = os.environ["OCR_GEMINI_BASE"]; O.save_key("AIza" + "K" * 35); O.save_conf({"voice": "ai"})
res = []
def ck(n, c, x=""): res.append(bool(c)); print(("OK   " if c else "FAIL ") + n, x)
c = [{"role": "user", "parts": [{"text": "x"}]}]
# 1. hanging call: cut at `per`, not at 30 s
t0 = time.time()
try: O._generate(c, models=["m1"], per=3); ok = False
except O.OcrError as e: ok = True; msg = str(e)
d = time.time() - t0; ck("hanging request cut at the hard limit", ok and d < 5.5, "%.1fs %s" % (d, msg[:60]))
# 2. trickle: text keeps coming forever -> total cap 3x per, partial text kept
MODE["v"] = "trickle"; got = []; O.health_note("m2", True, secs=1)
t0 = time.time(); txt, m, tried, fin = O._generate(c, models=["m2"], per=3, on_text=got.append); d = time.time() - t0
ck("endless trickle stopped by the total cap (3x limit)", d < 12 and fin == "STREAM_BROKEN" and txt.startswith("كلمة"), "%.1fs fin=%s %d pieces" % (d, fin, len(got)))
# 3. TTS: first model 429 -> skipped in health, second used; then remembered
key, voice = "K", "Sadachbia"
O.stop_speech(); O._TTS_DEAD.clear()
pcm = O.tts_gemini("hello", key, voice); ck("TTS falls to the next model on 429", pcm and tts_hits[:2] == ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"], tts_hits)
O._TTS_DEAD.clear(); tts_hits.clear(); O.tts_gemini("hello again", key, voice)
ck("next chunk goes straight to the working model (health cache, new process too)", tts_hits == ["gemini-3.8-flash-lite-tts"], tts_hits)
# 4. slow chunk: hard deadline then local voice for that chunk, AI continues with the next
O.tts_gemini.__defaults__ = (None, 4)           # deadline 4 s for the test
t0 = time.time()
try: O.tts_gemini("SLOWCHUNK", key, voice); ok = False
except O.TtsSlow: ok = True
ck("slow TTS chunk -> TtsSlow at the deadline", ok and time.time() - t0 < 6, "%.1fs" % (time.time() - t0))
O.health_note("tts:gemini-3.8-flash-lite-tts", True, secs=1)       # forget the slow mark
O._TTS_DEAD.clear(); open(T + "/k/local.txt", "w").close(); open(T + "/k/played.txt", "w").close()
t0 = time.time()
O.run_ai_chunks(iter(["SLOWCHUNK هذه جملة بطيئة.", "جملة سريعة تانية للصوت."]))
ck("slow chunk read locally, next chunk by AI voice", "SLOWCHUNK" in open(T + "/k/local.txt").read() and open(T + "/k/played.txt").read().count("PLAY") == 1, "%.1fs" % (time.time() - t0))
print("ALL OK" if all(res) else "SOME FAILED")
