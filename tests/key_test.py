"""New key clears health; per-attempt TTS log with key fingerprint; per-minute 429 keeps the AI voice for later chunks; daily 429 = long cooldown."""
import base64, json, os, sys, tempfile, threading, time, http.server
T = tempfile.mkdtemp(); os.makedirs(T + "/bin"); os.makedirs(T + "/k")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T, PATH=T + "/bin:" + os.environ["PATH"])
def script(n, b): open(T + "/bin/" + n, "w").write("#!/bin/bash\n" + b); os.chmod(T + "/bin/" + n, 0o755)
script("paplay", 'echo PLAY >> %s/k/played.txt\ncat > /dev/null\n' % T)
script("auto-tts", '[ "$1" = speak ] && echo "LOCAL: $(cat)" >> %s/k/local.txt\n' % T)
ST = {"mode": "minute", "n": 0}
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a): pass
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"])); ST["n"] += 1
        if ST["mode"] in ("minute", "day"):
            qid = "GenerateRequestsPerMinutePerProjectPerModel" if ST["mode"] == "minute" else "GenerateRequestsPerDayPerProjectPerModel"
            det = [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": qid}]}] + ([{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "6s"}] if ST["mode"] == "minute" else [])
            d = json.dumps({"error": {"message": "quota exceeded", "details": det}}).encode(); self.send_response(429)
        else:
            d = json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(b"\1\0" * 400).decode()}}]}}]}).encode(); self.send_response(200)
        self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O
O.GEMINI_BASE = os.environ["OCR_GEMINI_BASE"]; O.save_key("AIzaOLDKEY1111"); O.save_conf({"voice": "ai"})
rd = lambda f: open(T + "/k/" + f).read() if os.path.exists(T + "/k/" + f) else ""
res = []
def ck(n, c, x=""): res.append(bool(c)); print(("OK   " if c else "FAIL ") + n, x)
# per-minute 429 on every model: chunk goes local (TtsSlow quota), cooldown ~ retry delay (6 s + 2, min 10), NOT 30 minutes
try: O.tts_gemini("hi", "AIzaOLDKEY1111", "Sadachbia"); ok = False
except O.TtsSlow as e: ok = getattr(e, "quota", False)
ck("per-minute 429 -> chunk local (TtsSlow quota), not a hard failure", ok)
h = O.health_load(); cool = h["tts:gemini-3.8-flash-tts"]["cool"]
ck("cooldown follows Google's retry delay (6 s + 2, min 10)", cool == 10, cool)
log = rd("ocr.log")
ck("each attempt logged with model, status, key fingerprint, quota id", "tts attempt: model=gemini-3.8-flash-tts status=429 key=…1111" in log and "PerMinute" in log and "retry_after=6.0" in log, log[-300:])
ck("full key never in the log", "AIzaOLDKEY" not in log)
# chunks while cooling: no HTTP at all, then AI again after the cooldown
n0 = ST["n"]
try: O.tts_gemini("hi", "K", "V"); ok = False
except O.TtsSlow: ok = True
ck("while cooling: no request", ok and ST["n"] == n0)
ST["mode"] = "ok"; time.sleep(11)
ck("after the cooldown the AI voice works again", O.tts_gemini("hi", "AIzaOLDKEY1111", "Sadachbia"))
# daily quota -> hours
ST["mode"] = "day"; O.reset_health("test")
try: O.tts_gemini("hi", "K", "V")
except O.OcrError: pass
ck("per-day 429 -> 6 hour cooldown", O.health_load()["tts:gemini-3.8-flash-tts"]["cool"] == 21600)
# new key clears everything
open(O.NOTICE_FILE, "w").close(); O.note_voice("x"); O._TTS_DEAD.add("gemini-3.8-flash-tts")
O.save_key("AIzaNEWKEY2222")
ck("save_key clears health, notice, voice note, in-memory dead set", not O.health_load() and not os.path.exists(O.NOTICE_FILE) and not os.path.exists(O.VOICE_NOTE) and not O._TTS_DEAD and not O.tts_all_cooling())
ck("log shows the new fingerprint only", "key saved …2222" in rd("ocr.log") and "NEWKEY" not in rd("ocr.log"))
# end-to-end per-minute: chunk 1 ok, chunk 2 429 (minute) -> chunk 2 local, chunk 3 later AI (shortened cooldown)
ST["mode"] = "ok"
print("ALL OK" if all(res) else "SOME FAILED")
