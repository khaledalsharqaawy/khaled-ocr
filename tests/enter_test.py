"""Real key presses (xdotool) into the question box: Enter sends at once, Shift+Enter is a newline."""
import os, sys, tempfile, subprocess, threading, http.server, json
T = tempfile.mkdtemp(); os.makedirs(T + "/k"); os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
got = []
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); got.append(b["contents"][-1]["parts"][0]["text"])
        d = json.dumps({"candidates": [{"content": {"parts": [{"text": "الجواب"}]}}]}).encode(); self.send_response(200); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O, ocr_gui
O.GEMINI_BASE = os.environ["OCR_GEMINI_BASE"]; O.save_key("AIza" + "K" * 35); O.speak = lambda *a, **k: True; O.stop_speech = lambda: None
from gi.repository import GLib, Gtk
w = ocr_gui.Win("وصف", path="/downloads/ocr/ocr_window.png", kind="image")
def xd(*a): subprocess.run(["xdotool"] + list(a))
def go():
    w.present(); w.q.grab_focus()
    xd("type", "--delay", "40", "hello"); xd("key", "shift+Return"); xd("type", "--delay", "40", "second"); xd("key", "Return")
    return False
GLib.timeout_add(800, go)
def check():
    print("sent to Gemini:", got)
    t = w.tv3.get_buffer(); print("answers:", repr(t.get_text(t.get_start_iter(), t.get_end_iter(), False)))
    assert got == ["hello\nsecond"], got
    print("question box emptied:", repr(w.q.get_text())); Gtk.main_quit()
GLib.timeout_add(3500, check)
Gtk.main()
