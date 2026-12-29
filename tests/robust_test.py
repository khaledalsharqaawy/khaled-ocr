"""Failure paths of Ctrl+Alt+6: slow Gemini (budget), crash inside, Gemini failing, all must end with a window (or error window) + spoken local notice + log."""
import os, subprocess, sys, tempfile, time, threading, http.server, json
T = tempfile.mkdtemp(); os.makedirs(T + "/bin"); os.makedirs(T + "/k")
env = dict(os.environ, OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T, PATH=T + "/bin:" + os.environ["PATH"])
open(T + "/bin/auto-tts", "w").write('#!/bin/bash\n[ "$1" = speak ] && echo "SPOKE: $(cat)" >> %s/k/spoken.txt\n' % T); os.chmod(T + "/bin/auto-tts", 0o755)
mode = {"m": "slow"}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        if mode["m"] == "slow":
            time.sleep(30)
        d = json.dumps({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "نص من جيميني\nHello"}]}}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
env["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload")
img = sys.argv[1]
subprocess.run([sys.executable, "-c", "import sys;sys.path.insert(0,%r);import ocr_core as O;O.save_key('K');O.save_conf({'ocr_engine':'gemini'})" % P], env=env)
def clip():
    subprocess.Popen(["xclip", "-selection", "clipboard", "-t", "image/png", "-i", img], env=env); time.sleep(0.7)
def window_titles():
    out = subprocess.run(["xdotool", "search", "--onlyvisible", "--name", "."], capture_output=True, text=True).stdout.split()
    return [subprocess.run(["xdotool", "getwindowname", w], capture_output=True, text=True).stdout.strip() for w in out]
def case(name, extra_env, budget, wait):
    clip(); e = dict(env, **extra_env)
    t0 = time.time()
    p = subprocess.Popen([sys.executable, P + "/ocr_cli.py", "clip"], env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    seen = None
    while time.time() - t0 < wait:
        time.sleep(0.5)
        ts = [t for t in window_titles() if "OCR" in t or "وصف" in t or "نتيجة" in t]
        if ts: seen = (time.time() - t0, ts[0]); break
    p.terminate(); p.wait(timeout=10)
    spoken = open(T + "/k/spoken.txt").read() if os.path.exists(T + "/k/spoken.txt") else ""
    print("%s: window=%s" % (name, seen)); print("   spoken:", spoken.replace("\n", " | ")[:260])
    assert seen, name
    open(T + "/k/spoken.txt", "w").close()
# 1. Gemini hangs 30s per request: budget 8s -> tesseract fallback window + heartbeat spoken
case("slow gemini", {"OCR_GEMINI_BUDGET": "8"}, 8, 40)
# 2. Gemini fine
mode["m"] = "ok"; case("gemini ok", {}, 0, 30)
# 3. tesseract fails and Gemini unreachable -> error window with the reason
open(T + "/bin/tesseract", "w").write("#!/bin/bash\nexit 1\n"); os.chmod(T + "/bin/tesseract", 0o755)
case("both fail", {"OCR_GEMINI_BASE": "http://127.0.0.1:9/v1beta"}, 0, 40)
# 4. a real Python exception inside the reader -> caught, noticed, error window
os.makedirs(T + "/sc"); open(T + "/sc/sitecustomize.py", "w").write("import sys\nsys.path.insert(0, %r)\nimport ocr_core as O\ndef boom(*a, **k): raise RuntimeError('simulated crash')\nO._read_image = boom\n" % P)
case("python exception", {"PYTHONPATH": T + "/sc"}, 0, 40)
r = subprocess.run([sys.executable, P + "/ocr_cli.py", "last-error"], env=env, capture_output=True, text=True).stdout
print("last-error:\n", r[:700])
