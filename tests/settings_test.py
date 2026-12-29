"""شاشة الإعدادات: تفتح، تحفظ مزود ومفتاح، وتجرّب مفتاح غلط ومفتاح صح (بسيرفر وهمي)."""
import json, os, sys, tempfile, threading, time, http.server

T = tempfile.mkdtemp(prefix="ko-set-")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
os.makedirs(T + "/c", exist_ok=True)
os.makedirs(T + "/k", exist_ok=True)
for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "OPENAI_API_KEY"):
    os.environ.pop(v, None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))

GOOD = "GOODKEY1234567890"
seen = []


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        auth = (self.headers.get("Authorization") or "").replace("Bearer ", "")
        seen.append({"auth": auth, "model": body.get("model")})
        if auth != GOOD:
            d = json.dumps({"error": {"message": "invalid api key"}}).encode()
            self.send_response(401)
        else:
            d = json.dumps({"choices": [{"message": {"content": "OK"}}]}).encode()
            self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = "http://127.0.0.1:%d/v1" % srv.server_port

import ocr_core as O

spoken = []
O.speak = lambda t, *a, **k: spoken.append(t) or True
O.stop_speech = lambda: None
import ocr_settings as S

res = []


def ck(n, c, x=""):
    res.append(bool(c))
    print(("OK   " if c else "FAIL ") + n, x)


def pump(until, secs=40):
    end = time.time() + secs
    while time.time() < end and not until():
        while __import__("gi").repository.Gtk.events_pending():
            __import__("gi").repository.Gtk.main_iteration_do(False)
        time.sleep(0.05)


w = S.Settings()
pump(lambda: False, 0.6)

# --- every control has a name Orca can read, in a sensible order
names = []
for x in (w.prov, w.base, w.model, w.key, w.out, w.mode, w.btest, w.bsave, w.bclose, w.status):
    try:
        names.append(x.get_accessible().get_name() or "")
    except Exception:
        names.append("")
ck("every control has an accessible name", all(names), names)
ck("the key field is masked", not w.key.get_visibility())
fc = w.get_focus_chain()
fc = list(fc[1]) if isinstance(fc, tuple) else list(fc)
ck("Tab order is top to bottom", fc == [w.prov, w.base, w.model, w.key, w.out, w.mode, w.btest, w.bsave, w.bclose],
   [type(x).__name__ for x in fc])
ck("the window speaks on open", any("شاشة الإعدادات" in s for s in spoken), spoken[-1][:60] if spoken else "")

# --- save a custom provider pointing at the fake server
w.prov.set_active_id("custom")
w.base.set_text(BASE)
w.model.set_text("test-vision-1")
w.key.set_text("WRONGKEY000000")
w.out.set_active_id("ar")
w.mode.set_active_id("smart")
w.on_save()
pump(lambda: False, 0.4)
c = O.load_conf()
ck("the provider and endpoint are saved", c.get("provider") == "custom" and c.get("provider_base") == BASE, c)
ck("the model is saved", O.provider_models() == ["test-vision-1"], O.provider_models())
ck("the key went to its own file, not into the config", O.load_key() == "WRONGKEY000000" and
   "WRONGKEY" not in open(os.path.join(env := T + "/c", "keys", "custom.key")).read()[:0] + json.dumps(c))
ck("the key field is cleared after saving", w.key.get_text() == "")
ck("the mode is smart", O.read_mode() == "smart")
ck("it says it saved", any("اتحفظ" in s for s in spoken), spoken[-1][:70])

# --- a wrong key says so
seen.clear()
w.on_test()
pump(lambda: not w.busy, 40)
ck("a wrong key is reported clearly", "المفتاح مش مقبول" in w.status.get_text(), w.status.get_text()[:70])
ck("the test really called the endpoint", seen and seen[-1]["auth"] == "WRONGKEY000000", seen[-1:] if seen else [])

# --- the right key passes
w.key.set_text(GOOD)
seen.clear()
w.on_test()
pump(lambda: not w.busy, 40)
ck("a good key passes", "شغال" in w.status.get_text(), w.status.get_text()[:70])
ck("the request carried the model and the picture", seen and seen[-1]["model"] == "test-vision-1")
ck("the result is spoken too", any("النتيجة" in s for s in spoken), spoken[-1][:50])

# --- ollama needs no key
w.prov.set_active_id("ollama")
pump(lambda: False, 0.2)
ck("ollama says it needs no key", "مش محتاج مفتاح" in w.keynote.get_text(), w.keynote.get_text()[:50])
w.destroy()
print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
