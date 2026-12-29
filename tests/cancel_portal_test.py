"""Pressing Escape / another shortcut while the permission window is open must stop the wait at once,
not leave two portal requests fighting over GNOME's single screenshot window."""
import json, os, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.path.join(HERE, "..", "payload")
ROOT = tempfile.mkdtemp(prefix="ko-cancel-")
from PIL import Image, ImageDraw
PNG = os.path.join(ROOT, "s.png")
im = Image.new("RGB", (700, 300), "white")
ImageDraw.Draw(im).text((20, 20), "hello there", fill="black")
im.save(PNG)

ready = os.path.join(ROOT, "ready")
env = dict(os.environ, FAKE_PNG=PNG, FAKE_MODE="slow_interactive", FAKE_TARGETS="0",
           FAKE_LOG=os.path.join(ROOT, "calls.log"), FAKE_READY=ready)
fake = subprocess.Popen([sys.executable, os.path.join(HERE, "fake_dbus.py")], env=env,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
for _ in range(80):
    if os.path.exists(ready):
        break
    time.sleep(0.1)

flag = os.path.join(ROOT, "cancel.flag")
code = r'''
import json, os, sys, threading, time
sys.path.insert(0, %r)
import ocr_env as E
E.configure(notify=lambda m: None, cancel_check=lambda: os.path.exists(%r))
def trip():
    time.sleep(2.5)
    open(%r, "w").close()
threading.Thread(target=trip, daemon=True).start()
t0 = time.time()
try:
    E.capture(window=False)
    out = {"ok": True}
except Exception as e:
    out = {"ok": False, "error": str(e), "kind": type(e).__name__}
out["seconds"] = round(time.time() - t0, 1)
out["portal_code"] = E.LAST.get("portal_code")
out["cancelled"] = E.LAST.get("cancelled")
print(json.dumps(out))
''' % (PAYLOAD, flag, flag)

child_env = dict(os.environ, XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME",
                 WAYLAND_DISPLAY="wayland-0", OCR_CACHE=os.path.join(ROOT, "cache"),
                 OCR_CONF=os.path.join(ROOT, "conf"))
child_env.pop("DISPLAY", None)
t0 = time.time()
r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=child_env, timeout=90)
took = time.time() - t0
print(r.stdout.strip()[-400:], r.stderr[-300:])
fake.terminate()
try:
    out = json.loads(r.stdout.strip().splitlines()[-1])
except Exception:
    out = {}
ok = (out.get("ok") is False and out.get("seconds", 99) < 12 and "لغيت" in out.get("error", ""))
print("OK  cancel stops the permission wait in %.1fs" % took if ok else "FAIL %s" % (out,))
sys.exit(0 if ok else 1)
