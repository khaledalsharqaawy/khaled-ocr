"""Self-healing model choice: dead/slow models are remembered and skipped, per-model timeout is capped, footer shows model + seconds."""
import json, os, sys, tempfile, threading, time, http.server
T = tempfile.mkdtemp(); os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
hits = []
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a): pass
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        m = self.path.split("/models/")[1].split(":")[0]; hits.append(m)
        if m == "dead-404":
            d = b'{"error":{"message":"not found"}}'; self.send_response(404)
        elif m == "limited-429":
            d = b'{"error":{"message":"quota"}}'; self.send_response(429)
        elif m == "slow":
            time.sleep(6); d = b"{}"; self.send_response(200)
        else:
            time.sleep(0.3); d = json.dumps({"candidates": [{"content": {"parts": [{"text": "الوصف الكامل"}]}, "finishReason": "STOP"}]}).encode(); self.send_response(200)
        self.send_header("Content-Length", str(len(d))); self.end_headers()
        try: self.wfile.write(d)
        except Exception: pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O
O.GEMINI_BASE = "http://127.0.0.1:%d/v1beta" % srv.server_port; O.save_key("AIza" + "K" * 35)
res = []
def ck(n, c, x=""): res.append(bool(c)); print(("OK   " if c else "FAIL ") + n, x)
c = [{"role": "user", "parts": [{"text": "x"}]}]
order = ["dead-404", "limited-429", "slow", "good"]
t0 = time.time(); txt, m, tried, fin = O._generate(c, models=order, per=2); d1 = time.time() - t0
ck("first call falls through to the good model", m == "good" and txt == "الوصف الكامل", (m, tried))
ck("slow model capped by per-model timeout (not 100 s)", d1 < 5.5, "%.1fs" % d1)
ck("reasons with seconds in tried", any("404" in x for x in tried) and any("429" in x for x in tried) and any("بطيء" in x for x in tried), tried)
hits.clear(); t0 = time.time(); txt, m, tried, fin = O._generate(c, models=order, per=2); d2 = time.time() - t0
ck("second call skips the dead/limited/slow models immediately", hits == ["good"] and d2 < 1.5, (hits, "%.1fs" % d2))
f = O._footer(m, tried, False)
ck("footer shows model and seconds", "good" in f and "ثانية" in f, f)
h = O.health_report(); ck("health report lists each model", all(x in h for x in order), h)
# all models marked dead -> still tried (never gives up silently)
hits.clear(); O.health_note("good", False, "429"); txt, m, tried, fin = O._generate(c, models=["good"], per=2)
ck("if every model looks dead they are tried anyway", m == "good" and hits == ["good"])
print("ALL OK" if all(res) else "SOME FAILED")
