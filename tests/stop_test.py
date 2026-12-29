"""AI voice helper: pause/resume with Ctrl+P and Space, Stop, Escape, window close and a new shortcut must leave NO helper/player processes."""
import base64, json, os, subprocess, sys, tempfile, threading, time, http.server
T = tempfile.mkdtemp(); os.makedirs(T + "/bin"); os.makedirs(T + "/k")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T, PATH=T + "/bin:" + os.environ["PATH"])
def script(n, b): open(T + "/bin/" + n, "w").write("#!/bin/bash\n" + b); os.chmod(T + "/bin/" + n, 0o755)
script("paplay", "exec sleep 600\n")          # a long 'playback' we can inspect
script("auto-tts", '[ "$1" = speak ] && echo "LOCAL: $(cat)" >> %s/k/local.txt\n' % T)
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        d = json.dumps({"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;rate=24000", "data": base64.b64encode(b"\1\0" * 500).decode()}}]}}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"); sys.path.insert(0, P)
import ocr_core as O, ocr_gui
O.GEMINI_BASE = os.environ["OCR_GEMINI_BASE"]; O.save_key("AIza" + "K" * 35); O.save_conf({"voice": "ai"})
def procs(): return subprocess.run("ps -eo pid,stat,args | grep -E 'ai-speak|sleep 600' | grep -v grep", shell=True, capture_output=True, text=True).stdout.strip().splitlines()
def states(): return [l.split()[1] for l in procs()]
def xd(*a): subprocess.run(["xdotool"] + list(a))
from gi.repository import GLib, Gtk
w = ocr_gui.Win("جملة أولى. جملة تانية.", path="/downloads/ocr/ocr_window.png", kind="image")
res = []
def ck(name, cond, extra=""):
    res.append((name, bool(cond))); print(("OK   " if cond else "FAIL ") + name, extra)
def step(i=[0]):
    i[0] += 1; n = i[0]
    if n == 1:
        w.present(); w.tv.grab_focus(); O.speak("جملة أولى. جملة تانية.", ai=True)
    elif n == 3:
        ck("helper + player running", len(procs()) >= 2, procs())
        xd("key", "ctrl+p")
    elif n == 4:
        ck("Ctrl+P pauses (player stopped)", any(s.startswith("T") for s in states()), states())
        xd("key", "space")                    # focus is the result text: Space toggles
    elif n == 5:
        ck("Space resumes", not any(s.startswith("T") for s in states()) and len(procs()) >= 2, states())
        xd("key", "ctrl+p")
    elif n == 6:
        xd("key", "ctrl+s")                   # stop while paused
    elif n == 7:
        ck("Ctrl+S stops even when paused, no leftovers", not procs(), procs())
        O.speak("جملة. أخرى.", ai=True)
    elif n == 9:
        ck("playing again", len(procs()) >= 2)
        xd("key", "Escape")                   # closes the window (destroy quits the main loop)
        return False
    return True
def after_escape():
    time.sleep(0.8); ck("Escape closes window and silences: no leftovers", not procs(), procs())
GLib.timeout_add(1200, step)
Gtk.main()
after_escape()
# a new shortcut press silences the old reading (separate process, like the keybinding)
O.begin_op()
O.speak("جملة طويلة. وجملة تانية.", ai=True); time.sleep(2.0)
before = len(procs())
subprocess.run([sys.executable, P + "/ocr_cli.py", "clip", "--nogui"], timeout=40, capture_output=True, env=dict(os.environ))   # empty clipboard -> notice only, but it must stop the old voice first
ck("new shortcut press kills the previous voice", before >= 2 and not procs(), (before, procs()))
# window closed with the X (delete-event) while speaking
w2 = ocr_gui.Win("نص. نص.", path="/downloads/ocr/ocr_window.png", kind="image")
O.speak("جملة. تانية.", ai=True)
GLib.timeout_add(2500, lambda: (w2.emit("delete-event", Gdk.Event.new(Gdk.EventType.DELETE)) if False else w2.close(), False)[1])
Gtk.main(); time.sleep(0.8)
ck("window closed while speaking: no leftovers", not procs(), procs())
sys.exit(0 if all(ok for _, ok in res) else 1)
