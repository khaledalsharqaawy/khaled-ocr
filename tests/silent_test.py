"""Speech must never be silent: all TTS models 429 / stale cancel file / dead health file / no player -> the local voice speaks, with the reason."""
import base64, json, os, subprocess, sys, tempfile, threading, time, http.server
T = tempfile.mkdtemp(); os.makedirs(T + "/bin"); os.makedirs(T + "/k")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T, PATH=T + "/bin:" + os.environ["PATH"])
def script(n, b): open(T + "/bin/" + n, "w").write("#!/bin/bash\n" + b); os.chmod(T + "/bin/" + n, 0o755)
script("paplay", 'echo PLAY >> %s/k/played.txt\ncat > /dev/null\n' % T)
script("auto-tts", '[ "$1" = speak ] && echo "LOCAL: $(cat)" >> %s/k/local.txt\n' % T)
MODE = {"tts": "429"}
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        stream = "streamGenerateContent" in self.path
        if body["generationConfig"].get("responseModalities") == ["AUDIO"]:
            if MODE["tts"] == "429":
                d = b'{"error":{"message":"quota"}}'; self.send_response(429)
            else:
                d = json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(b"\1\0" * 400).decode()}}]}}]}).encode(); self.send_response(200)
        else:
            d = json.dumps({"candidates": [{"content": {"parts": [{"text": "جملة أولى طويلة كفاية للاختبار. جملة تانية طويلة كمان للاختبار. جملة تالتة."}]}, "finishReason": "STOP"}]}).encode()
            if stream: d = b"data: " + d + b"\r\n\r\n"
            self.send_response(200)
        self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O
O.GEMINI_BASE = os.environ["OCR_GEMINI_BASE"]; O.save_key("AIza" + "K" * 35); O.save_conf({"voice": "ai", "ocr_engine": "gemini"})
img = sys.argv[1]
rd = lambda f: open(T + "/k/" + f).read() if os.path.exists(T + "/k/" + f) else ""
clr = lambda: [open(T + "/k/" + f, "w").close() for f in ("local.txt", "played.txt")]
res = []
def ck(n, c, x=""): res.append(bool(c)); print(("OK   " if c else "FAIL ") + n, x)
# 1. all TTS models exhausted: reading by AI text, voice falls back to local at once, with the reason
clr(); t0 = time.time(); r = O.read_image(img, engine="gemini"); time.sleep(3)
ck("1 all TTS 429 -> local voice reads the text (not silent)", "LOCAL:" in rd("local.txt") and "بالصوت العادي" in rd("local.txt") and "جملة تالتة" in rd("local.txt"), rd("local.txt")[:200])
ck("1b it did not take long", time.time() - t0 < 12, "%.1fs" % (time.time() - t0))
ck("1c reason saved for the window status", "الصوت" in rd("voice_note.txt"), rd("voice_note.txt"))
# 1d. every TTS model now in cooldown: next AI-voice request is skipped at once (no HTTP at all), local voice, notice only once
n_before = []; 
class Count: pass
import ocr_core as _O
ck("1d health says all voice models cooling", O.tts_all_cooling())
clr(); calls0 = len(open(T + "/k/ocr.log").read().split("gemini tts http")); t0 = time.time()
O.speak("جملة طويلة كفاية للاختبار هنا. وجملة تانية.", wait=True, ai=True); time.sleep(1)
O.speak("جملة تانية للاختبار كمان مرة. وجملة.", wait=True, ai=True); time.sleep(1)
loc = rd("local.txt")
ck("1e no waiting and no new TTS requests while cooling", time.time() - t0 < 4 and len(open(T + "/k/ocr.log").read().split("gemini tts http")) == calls0, "%.1fs" % (time.time() - t0))
ck("1f both readings spoken locally", "وجملة تانية" in loc and "مرة" in loc, loc[:200])
ck("1g the quota notice is not repeated (it was spoken once, in step 1)", loc.count("الصوت الذكي واقف") == 0, loc[:300])
# 2. plain speak with everything dead again (health file says dead)
clr(); O.speak("جملة طويلة كفاية للاختبار هنا. وجملة تانية.", wait=True, ai=True); time.sleep(2)
ck("2 speak(ai) with dead health -> local voice", "LOCAL:" in rd("local.txt"), rd("local.txt")[:120])
# 2b. toggle: no key -> stays local with a hint; with key flips and says which
O.save_conf({"voice": "local"}); new, msg = O.toggle_voice(); ck("2b toggle local -> ai (says cooling)", new == "ai" and "الصوت الذكي شغال" in msg, msg)
new, msg = O.toggle_voice(); ck("2c toggle ai -> local", new == "local" and "العادي" in msg, msg)
# 3. STALE cancel file from an earlier Escape (written just now, before this operation began) must not mute anything
MODE["tts"] = "ok"; os.remove(O.HEALTH_FILE); O._TTS_DEAD.clear()
O.cancel_all(); time.sleep(0.05); clr(); O.begin_op(); O.save_conf({"voice": "ai", "ocr_engine": "gemini"})
O.speak("بعد الإلغاء القديم. كلام جديد.", wait=True, ai=True); time.sleep(1.5)
ck("3 after an old cancel, a new operation speaks (AI)", rd("played.txt").count("PLAY") >= 1, rd("played.txt"))
# 3b. a process that starts after the stale cancel file exists
open(O.CANCEL_FILE, "w").write(repr(time.time() + 0))   # stale
time.sleep(0.05)
out = subprocess.run([sys.executable, "-c", "import sys;sys.path.insert(0,%r);import ocr_core as O;O.speak('إشعار محلي جديد', wait=True)" % os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload")], env=dict(os.environ), capture_output=True, text=True)
ck("3b a NEW process ignores a stale cancel file", "إشعار محلي جديد" in rd("local.txt"), out.stderr[-200:])
# 4. no player at all
clr(); O.begin_op(); _pl = O._player; O._player = lambda rate: None
try:
    O.run_ai_speak("جملة أولى للاختبار طويلة كفاية. جملة تانية.")
finally: O._player = _pl
ck("4 no audio player -> local voice says so and reads", "LOCAL:" in rd("local.txt"), rd("local.txt")[:200])
# 5. the real thing: CLI + GUI window in Xvfb, AI reading, every TTS model 429 -> the text must still be spoken locally
MODE["tts"] = "429"
try: os.remove(O.HEALTH_FILE)
except OSError: pass
O.save_conf({"voice": "ai", "ocr_engine": "gemini"}); clr()
p = subprocess.Popen([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload", "ocr_cli.py"), "file", img], env=dict(os.environ), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
time.sleep(14); note = open(T + "/k/voice_note.txt").read() if os.path.exists(T + "/k/voice_note.txt") else ""
p.terminate(); p.wait(timeout=10); subprocess.run("pkill -f ai-speak", shell=True)
ck("5 GUI flow: local voice really spoke the reading", "جملة أولى طويلة" in rd("local.txt"), rd("local.txt")[:200])
ck("5b reason saved for the window status line", "الصوت" in note, note)
print("ALL OK" if all(res) else "SOME FAILED")
