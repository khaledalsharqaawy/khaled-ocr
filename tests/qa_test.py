"""Q&A follow-up: real GTK window under Xvfb, fake Gemini server checks multi-turn context, system prompt, language, thinking retry."""
import json, os, sys, threading, http.server, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
seen = []
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m = self.path.split("/models/")[1].split(":")[0]
        seen.append((m, body))
        gc = body["generationConfig"]
        if m == "no-think" and "thinkingConfig" in gc:
            c, o = 400, {"error": {"message": "thinking level not supported"}}
        else:
            last = body["contents"][-1]["parts"][0]["text"]
            o = {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"thought": True, "text": "hidden"}, {"text": "**الجواب** على: " + last}]}}]}; c = 200
        d = json.dumps(o).encode(); self.send_response(c); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp(); os.environ.update(OCR_CONF=tmp + "/c", OCR_CACHE=tmp + "/k", HOME=tmp, OCR_GEMINI_BASE="http://127.0.0.1:%d/v1beta" % srv.server_port)
os.makedirs(tmp + "/k")
import ocr_core as O
spoken = []
O.speak = lambda t, wait=False, ai=False: spoken.append(t) or True
O.stop_speech = lambda: None
O.save_key("AIza" + "K" * 35)
img = sys.argv[1]
q = O.QA(img, "الوصف:\nتقرير\nالنص الظاهر:\nHb 13.5\n\nمعلومات تقنية: النموذج المستخدم x.")
a1 = q.ask("اقرا الجدول تاني", models=["m1"])
a2 = q.ask("what is the last number?", models=["m1"])
c = seen[-1][1]["contents"]
assert [x["role"] for x in c] == ["user", "model", "user", "model", "user"], [x["role"] for x in c]
assert "inline_data" in c[0]["parts"][1] and c[1]["parts"][0]["text"].endswith("Hb 13.5"), c[1]
assert "LANGUAGE RULES" in seen[-1][1]["systemInstruction"]["parts"][0]["text"]
assert a1.startswith("الجواب على: اقرا") and "hidden" not in a1 and a2.endswith("what is the last number?"), (a1, a2)
print("multi-turn context + thought parts dropped + system prompt: OK")
# thinking setting: retried plainly when a model rejects it
O.save_conf({"thinking": "high"}); seen.clear()
O.QA(img).ask("x", models=["no-think"]); print("thinking retry:", [("thinkingConfig" in b["generationConfig"]) for m, b in seen])
O.QA(img).ask("x", models=["ok-model"]); print("thinking sent:", seen[-1][1]["generationConfig"]["thinkingConfig"])
O.save_conf({})
# real window
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, GLib
import ocr_gui
w = ocr_gui.Win("الوصف:\nتقرير\n\nمعلومات تقنية: x", path=img, kind="image", lang="ar")
O.GEMINI_MODELS = None
O.DEFAULT_MODELS[:] = ["m1"]
def step1():
    w.q.set_text("ايه الرقم اللي تحت؟"); w.q.emit("activate")
GLib.timeout_add(200, step1)
def step2():
    t = w.tv3.get_buffer(); s = t.get_text(t.get_start_iter(), t.get_end_iter(), False)
    print("answers view:", repr(s)); assert "السؤال: ايه الرقم" in s and "الجواب: الجواب" in s
    assert spoken and "الجواب" in spoken[-1], spoken
    w.q.set_text(""); w.q.emit("activate"); assert "اكتب سؤالك" in w.status.get_text()
    print("empty question message OK; focus after answer on entry:", w.q.has_focus() or w.get_focus() is w.q)
    # tab order
    names = []
    f = w.get_focus()
    Gtk.main_quit()
GLib.timeout_add(2500, step2)
Gtk.main()
def labels(wd, acc):
    if isinstance(wd, (Gtk.Button, Gtk.Entry, Gtk.TextView)):
        acc.append(wd.get_accessible().get_name() or "(NO NAME)")
    if isinstance(wd, Gtk.Container):
        for c in wd.get_children(): labels(c, acc)
acc = []; labels(w, acc); print("accessible names:", acc); assert "(NO NAME)" not in acc
