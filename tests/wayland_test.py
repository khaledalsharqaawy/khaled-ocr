"""Wayland capture and clipboard, end to end: a real session bus, fake portal / shell D-Bus services,
fake grim / wl-paste / wl-copy programs.

Covers the GNOME 49+ reality: the Shell interface says no, gnome-screenshot is blocked, a silent portal
request is refused (code 2), and the program must ask the user out loud and go through GNOME's picker.

Run through dbus-run-session (the harness does it for you):
    dbus-run-session -- python3 tests/wayland_test.py
"""
import json, os, shutil, subprocess, sys, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.path.join(HERE, "..", "payload")
res = []


def ck(name, cond, extra=""):
    res.append(bool(cond))
    print(("OK   " if cond else "FAIL ") + name, extra)


ROOT = tempfile.mkdtemp(prefix="ko-wl-")
PNG = os.path.join(ROOT, "screen.png")
BIN = os.path.join(ROOT, "bin-gnome")
BIN_WL = os.path.join(ROOT, "bin-wlroots")
CLIP = os.path.join(ROOT, "clip")
for d in (BIN, BIN_WL, CLIP):
    os.makedirs(d, exist_ok=True)

from PIL import Image, ImageDraw
im = Image.new("RGB", (900, 400), "white")
dr = ImageDraw.Draw(im)
dr.text((30, 40), "Hello from the fake screen 2026", fill="black")
dr.rectangle([30, 120, 400, 200], outline="black", width=3)
im.save(PNG)

SHOT = os.path.join(ROOT, "fake_shot.py")
with open(SHOT, "w") as f:
    f.write("import os, shutil, sys\n"
            "from PIL import Image\n"
            "out = sys.argv[1]\n"
            "if os.environ.get('FAKE_BLANK'):\n"
            "    Image.new('RGB', (400, 300), 'white').save(out)\n"
            "else:\n"
            "    shutil.copyfile(%r, out)\n" % PNG)


def tool(dirname, name, body):
    p = os.path.join(dirname, name)
    with open(p, "w") as f:
        f.write("#!/bin/bash\n" + body)
    os.chmod(p, 0o755)


tool(BIN_WL, "grim", 'echo "grim $*" >> %s/calls.log\n'
                     'f=""; for a in "$@"; do f="$a"; done\n'
                     'python3 %s "$f"\n' % (ROOT, SHOT))
tool(BIN_WL, "swaymsg", """cat <<'JSON'
{"type":"root","rect":{"x":0,"y":0,"width":1920,"height":1080},"nodes":[
 {"type":"output","rect":{"x":0,"y":0,"width":1920,"height":1080},"nodes":[
  {"type":"con","name":"foot","focused":false,"rect":{"x":100,"y":100,"width":800,"height":600},"nodes":[],"floating_nodes":[]},
  {"type":"con","name":"pluma","focused":true,"rect":{"x":60,"y":40,"width":700,"height":500},"nodes":[],"floating_nodes":[]}
 ]}]}
JSON
""")
tool(BIN, "wl-paste", """echo "wl-paste $*" >> %s/calls.log
case "$*" in
  *--list-types*) cat %s/types.txt 2>/dev/null; exit 0;;
esac
t=""; prev=""
for a in "$@"; do [ "$prev" = "--type" ] && t="$a"; prev="$a"; done
[ -z "$t" ] && t="text/plain"
f="%s/$(echo "$t" | tr '/' '_')"
[ -f "$f" ] && cat "$f" || exit 1
""" % (ROOT, CLIP, CLIP))
tool(BIN, "wl-copy", """echo "wl-copy $*" >> %s/calls.log
t="text/plain"; prev=""
for a in "$@"; do [ "$prev" = "--type" ] && t="$a"; prev="$a"; done
cat > "%s/written_$(echo "$t" | tr '/' '_')"
""" % (ROOT, CLIP))

FAKE = os.path.join(HERE, "fake_dbus.py")
READY = os.path.join(ROOT, "ready")
LOG = os.path.join(ROOT, "calls.log")
NOTICE = os.path.join(ROOT, "spoken.txt")


def start_fake(mode="ok", targets=0):
    for f in (READY, LOG, NOTICE):
        try:
            os.unlink(f)
        except OSError:
            pass
    env = dict(os.environ, FAKE_PNG=PNG, FAKE_MODE=mode, FAKE_TARGETS=str(targets), FAKE_LOG=LOG,
               FAKE_READY=READY)
    p = subprocess.Popen([sys.executable, FAKE], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for _ in range(80):
        if os.path.exists(READY):
            return p
        if p.poll() is not None:
            print("fake_dbus died:", p.stdout.read().decode()[-800:])
            sys.exit(2)
        time.sleep(0.1)
    print("fake_dbus never got ready")
    sys.exit(2)


CHILD = r'''
import json, os, sys
sys.path.insert(0, %r)
import ocr_env as E
E.configure(notify=lambda m: open(%r, "a").write(m + "\n"))
try:
    p = E.capture(window=%s)
    out = {"ok": True, "backend": E.LAST.get("backend"), "fell_back": E.LAST.get("fell_back_to_screen"),
           "window": E.LAST.get("window"), "asked": E.LAST.get("asked"),
           "portal_code": E.LAST.get("portal_code"), "size": os.path.getsize(p)}
except Exception as e:
    out = {"ok": False, "error": str(e), "kind": type(e).__name__,
           "asked": E.LAST.get("asked"), "portal_code": E.LAST.get("portal_code")}
print(json.dumps(out))
'''


def run_capture(window, desktop="ubuntu:GNOME", extra_path=None, session="wayland", blank=False):
    env = dict(os.environ)
    if blank:
        env["FAKE_BLANK"] = "1"
    env.update(XDG_SESSION_TYPE=session, XDG_CURRENT_DESKTOP=desktop, OCR_CACHE=os.path.join(ROOT, "cache"),
               OCR_CONF=os.path.join(ROOT, "conf"))
    env.pop("DISPLAY", None)
    if session == "wayland":
        env["WAYLAND_DISPLAY"] = "wayland-0"
    env["PATH"] = ((extra_path + ":") if extra_path else "") + env.get("PATH", "")
    code = CHILD % (PAYLOAD, NOTICE, "True" if window else "False")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=120)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"ok": False, "error": "child failed: " + (r.stdout[-300:] + r.stderr[-500:])}


def calls():
    try:
        return open(LOG).read()
    except Exception:
        return ""


def spoken():
    try:
        return open(NOTICE).read()
    except Exception:
        return ""


# ---------------------------------------------------------------- 1. GNOME 49+: silent portal works
fake = start_fake("deny_shell")
r = run_capture(False, extra_path=BIN)
ck("1 GNOME 49+: Shell refuses, the portal answers a silent request", r.get("backend") == "xdg-desktop-portal", r)
ck("1b no permission window was opened when it was not needed", r.get("asked") is False and "interactive=True" not in calls(),
   calls().splitlines()[-2:])

# ---------------------------------------------------------------- 2. the real 26.04 case: silent refused
fake.terminate()
fake = start_fake("refuse_silent")
r = run_capture(False, extra_path=BIN)
ck("2 silent request refused (code 2) -> asks, then uses GNOME's own picker",
   r.get("ok") is True and r.get("backend") == "xdg-desktop-portal (بموافقتك)", r)
ck("2b the program said out loud what to press before waiting", "Enter" in spoken() and "Escape" in spoken(), spoken()[:90])
ck("2c the second portal call was interactive", "interactive=True" in calls(), calls().splitlines()[-2:])
ck("2d the refusal code was recorded", r.get("portal_code") == 2, r.get("portal_code"))

# ---------------------------------------------------------------- 3. the user cancels
fake.terminate()
fake = start_fake("cancel_portal")
r = run_capture(False, extra_path=BIN)
ck("3 user cancel (code 1) is respected: no second window", r.get("ok") is False and r.get("asked") is False, r)
ck("3b and it says it was cancelled, in one line", "لغيت" in r.get("error", ""), r.get("error", "")[:80])
ck("3c only one portal request was made", calls().count("portal:Screenshot") == 1, calls().count("portal:Screenshot"))

# ---------------------------------------------------------------- 4. an older shell that still allows it
fake.terminate()
fake = start_fake("ok")
r = run_capture(False, extra_path=None)
ck("4 where the Shell interface still answers, it is used (no portal, no window)",
   r.get("backend") == "gnome-shell-dbus" and r.get("asked") is False, r)

# ---------------------------------------------------------------- 5. window target when the portal has it
fake.terminate()
fake = start_fake("deny_shell", targets=1 | 2 | 4 | 8)
r = run_capture(True, extra_path=None)
ck("5 portal that advertises the active window is asked for it", "target=8" in calls(), calls().splitlines()[-2:])

fake.terminate()
fake = start_fake("refuse_silent", targets=8)
r = run_capture(True, extra_path=None)
ck("5b window mode that needs permission says which key takes the window",
   r.get("ok") is True and "النافذة" in spoken(), spoken()[:120])

# ---------------------------------------------------------------- 6. portal without that target
fake.terminate()
fake = start_fake("deny_shell", targets=1)
r = run_capture(True, extra_path=None)
ck("6 portal without the active-window target: whole screen + honest flag",
   r.get("fell_back") is True and r.get("ok") is True, r)

# ---------------------------------------------------------------- 7. nothing works at all
fake.terminate()
fake = start_fake("deny_all")
r = run_capture(False, extra_path=None)
ck("7 nothing works: says what to press instead (PrintScreen, Enter, Ctrl+C, Ctrl+Alt+6)",
   r.get("ok") is False and "PrintScreen" in r.get("error", "") and "Ctrl+Alt+6" in r.get("error", ""),
   r.get("error", "")[:100])

# ---------------------------------------------------------------- 8. a blank grab is not trusted
fake.terminate()
fake = start_fake("ok")
r = run_capture(False, extra_path=BIN_WL, blank=True)
ck("8 a flat/blank grab is refused and the next backend is tried",
   r.get("ok") is True and r.get("backend") == "gnome-shell-dbus", r)

# ---------------------------------------------------------------- 9. wlroots
fake.terminate()
r = run_capture(False, desktop="labwc", extra_path=BIN_WL)
ck("9 labwc: grim takes the screenshot", r.get("backend") == "grim", r)
r = run_capture(True, desktop="sway", extra_path=BIN_WL)
ck("9b sway: the focused window rectangle is cropped by grim",
   r.get("backend") == "grim" and r.get("fell_back") is False and "-g 60,40 700x500" in calls(),
   calls().splitlines()[-1:])

# ---------------------------------------------------------------- 10. clipboard
def clip_child():
    code = r'''
import json, os, sys
sys.path.insert(0, %r)
import ocr_env as E
out = {"kind": E.clipboard_kind(), "targets": E.clipboard_targets()}
p = E.clipboard_image_or_file()
out["image"] = bool(p) and os.path.getsize(p) > 1000
out["set_text"] = E.clipboard_set_text("مرحبا hello")
print(json.dumps(out))
''' % PAYLOAD
    env = dict(os.environ)
    env.update(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME", WAYLAND_DISPLAY="wayland-0",
               PATH=BIN + ":" + env.get("PATH", ""), OCR_CACHE=os.path.join(ROOT, "cache"))
    env.pop("DISPLAY", None)
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env)
    try:
        return json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        return {"error": r.stdout[-300:] + r.stderr[-400:]}


with open(os.path.join(CLIP, "types.txt"), "w") as f:
    f.write("image/png\ntext/uri-list\n")
shutil.copyfile(PNG, os.path.join(CLIP, "image_png"))
o = clip_child()
ck("10 Wayland clipboard goes through wl-clipboard", o.get("kind") == "wayland", o)
ck("10b image/png on the clipboard becomes a real image file", o.get("image") is True, o)
ck("10c copying text out uses wl-copy", o.get("set_text") is True, o)
ck("10d the text really reached wl-copy",
   os.path.exists(os.path.join(CLIP, "written_text_plain")) and
   "مرحبا" in open(os.path.join(CLIP, "written_text_plain"), encoding="utf-8").read(), "")

with open(os.path.join(CLIP, "types.txt"), "w") as f:
    f.write("x-special/gnome-copied-files\ntext/uri-list\n")
with open(os.path.join(CLIP, "x-special_gnome-copied-files"), "w") as f:
    f.write("copy\nfile://" + PNG + "\n")
o = clip_child()
ck("10e a file copied in the file manager is found on Wayland", o.get("image") is True, o)

with open(os.path.join(CLIP, "types.txt"), "w") as f:
    f.write("")
o = clip_child()
ck("10f empty clipboard -> nothing, no crash", o.get("image") is False, o)

fake.terminate()
print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
