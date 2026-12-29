"""Escape / close / new shortcut must cancel EVERYTHING: pending Gemini request, TTS prefetch, playback. Nothing may speak afterwards."""
import base64, json, os, subprocess, sys, tempfile, threading, time, http.server
T = tempfile.mkdtemp(); os.makedirs(T + "/bin"); os.makedirs(T + "/k")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T, PATH=T + "/bin:" + os.environ["PATH"])
def script(n, b): open(T + "/bin/" + n, "w").write("#!/bin/bash\n" + b); os.chmod(T + "/bin/" + n, 0o755)
script("paplay", 'echo "PLAY" >> %s/k/played.txt\ncat > /dev/null\nsleep 3\n' % T)
script("auto-tts", '[ "$1" = speak ] && echo "LOCAL: $(cat)" >> %s/k/local.txt\n' % T)
CFG = {"vision_delay": 6, "tts_delay": 0.5}
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body["generationConfig"].get("responseModalities") == ["AUDIO"]:
            time.sleep(CFG["tts_delay"])
            d = json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(b"\1\0" * 400).decode()}}]}}]}).encode()
        else:
            time.sleep(CFG["vision_delay"])
            d = json.dumps({"candidates": [{"content": {"parts": [{"text": "جملة أولى طويلة كفاية للاختبار. جملة تانية طويلة كمان للاختبار. جملة تالتة."}]}, "finishReason": "STOP"}]}).encode()
            if "streamGenerateContent" in self.path:
                d = b"data: " + d + b"\r\n\r\n"
        try:
            self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
        except Exception: pass
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O
os.environ["OCR_GEMINI_BASE"] = O.GEMINI_BASE = "http://127.0.0.1:%d/v1beta" % srv.server_port; O.save_key("AIza" + "K" * 35); O.save_conf({"voice": "ai", "ocr_engine": "gemini"})
img = sys.argv[1]
rd = lambda f: open(T + "/k/" + f).read() if os.path.exists(T + "/k/" + f) else ""
procs = lambda: subprocess.run("ps -eo args | grep -E 'ai-speak|paplay' | grep -v -E 'grep|defunct'", shell=True, capture_output=True, text=True).stdout.strip()
res = []
def ck(n, c, x=""): res.append(bool(c)); print(("OK   " if c else "FAIL ") + n, x)
# A. Escape during the vision wait (no stream): the answer arrives later and must NOT be spoken
O.begin_op(); out = {}
th = threading.Thread(target=lambda: out.update(O.read_image(img, engine="gemini")), daemon=True); th.start()
time.sleep(2); O.cancel_all(); th.join(12)
time.sleep(3)
ck("A vision wait cancelled: returns cancelled", out.get("cancelled"), out)
ck("A nothing spoke after Escape (no AI, no local)", not rd("played.txt") and not rd("local.txt") and not procs(), (rd("played.txt"), rd("local.txt"), procs()))
# B. Escape during TTS prefetch (vision done, audio generation pending)
CFG.update(vision_delay=0.2, tts_delay=4); O.begin_op(); open(T + "/k/played.txt", "w").close()
O.speak("جملة طويلة كفاية للصوت. وجملة تانية كمان.", ai=True); time.sleep(1.5)
ck("B helper running while TTS pending", bool(procs()))
O.cancel_all(); time.sleep(6)
ck("B nothing played after Escape", not rd("played.txt") and not procs(), (rd("played.txt"), procs()))
# C. Escape during playback
CFG.update(tts_delay=0.2); O.begin_op()
O.speak("جملة طويلة كفاية للصوت. وجملة تانية كمان. وجملة تالتة كمان.", ai=True); time.sleep(2.0)
ck("C playing", "PLAY" in rd("played.txt") and bool(procs()))
n = rd("played.txt").count("PLAY"); O.cancel_all(); time.sleep(5)
ck("C playback stops, nothing more plays", rd("played.txt").count("PLAY") == n and not procs(), (n, rd("played.txt").count("PLAY"), procs()))
# D. cancel from ANOTHER process (the window) while this process waits for Gemini
CFG.update(vision_delay=5); O.begin_op(); out.clear(); open(T + "/k/played.txt", "w").close()
th = threading.Thread(target=lambda: out.update(O.read_image(img, engine="gemini")), daemon=True); th.start()
time.sleep(1.5)
subprocess.run([sys.executable, "-c", "import sys;sys.path.insert(0,%r);import ocr_core as O;O.cancel_all()" % os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload")], env=dict(os.environ))
th.join(12); time.sleep(3)
ck("D cross-process cancel stops the pending read, silent", out.get("cancelled") and not rd("played.txt") and not rd("local.txt"), out)
# E. a new operation after a cancel works again
CFG.update(vision_delay=0.2); O.begin_op()
r = O.read_image(img, engine="gemini"); time.sleep(3)
ck("E new operation speaks again", r.get("ok") and "PLAY" in rd("played.txt"), r.get("error"))
O.stop_speech(); print("ALL OK" if all(res) else "SOME FAILED")
