"""Session detection: every environment the package claims to support must be recognised, and nothing else.

No display needed: only environment variables are fed in, so this runs anywhere.
"""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_env as E

KEYS = ("XDG_SESSION_TYPE", "XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION",
        "WAYLAND_DISPLAY", "DISPLAY")
res = []


def ck(name, cond, extra=""):
    res.append(bool(cond))
    print(("OK   " if cond else "FAIL ") + name, extra)


def in_env(fn, **kw):
    """Run fn() with exactly these variables set, then put the real environment back."""
    old = {k: os.environ.get(k) for k in KEYS}
    for k in KEYS:
        os.environ.pop(k, None)
    for k, v in kw.items():
        os.environ[k] = v
    try:
        return fn()
    finally:
        for k in KEYS:
            os.environ.pop(k, None)
            if old[k] is not None:
                os.environ[k] = old[k]


def with_env(**kw):
    old = {k: os.environ.get(k) for k in KEYS}
    for k in KEYS:
        os.environ.pop(k, None)
    for k, v in kw.items():
        os.environ[k] = v
    try:
        return E.session()
    finally:
        for k in KEYS:
            os.environ.pop(k, None)
            if old[k] is not None:
                os.environ[k] = old[k]


cases = [
    # what he has now
    ("Wayland + GNOME (ubuntu:GNOME, 26.04)", dict(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME",
                                                   WAYLAND_DISPLAY="wayland-0", DISPLAY=":0"), "wayland", "gnome"),
    # what he had before
    ("X11 + MATE (24.04)", dict(XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="MATE", DISPLAY=":0"), "x11", "mate"),
    # 24.04 with the GNOME session
    ("X11 + GNOME (24.04, Xorg session)", dict(XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="ubuntu:GNOME", DISPLAY=":0"),
     "x11", "gnome"),
    ("Wayland + GNOME without DISPLAY", dict(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="GNOME",
                                             WAYLAND_DISPLAY="wayland-0"), "wayland", "gnome"),
    ("Wayland + labwc", dict(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="labwc", WAYLAND_DISPLAY="wayland-1"),
     "wayland", "wlroots"),
    ("Wayland + sway", dict(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="sway", WAYLAND_DISPLAY="wayland-1"),
     "wayland", "wlroots"),
    ("Wayland + KDE", dict(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="KDE", WAYLAND_DISPLAY="wayland-0"),
     "wayland", "kde"),
    ("X11 + unknown desktop", dict(XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="X-Cinnamon", DISPLAY=":0"), "x11", "other"),
    ("nothing at all", dict(), "none", "other"),
    ("declared wayland, no socket (systemd unit)", dict(XDG_SESSION_TYPE="wayland"), "wayland", "other"),
]
for name, env, want_type, want_desk in cases:
    s = with_env(**env)
    ck(name, s["type"] == want_type and s["desktop"] == want_desk, (s["type"], s["desktop"], s["raw_desktop"]))

# the summary must say the session plainly, in both languages
s = with_env(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME", WAYLAND_DISPLAY="wayland-0")
ck("Arabic summary names Wayland and GNOME", "Wayland" in E.summary_ar(s) and "GNOME" in E.summary_ar(s), E.summary_ar(s))
ck("English summary names Wayland and GNOME", "Wayland" in E.summary_en(s) and "GNOME" in E.summary_en(s), E.summary_en(s))
s = with_env(XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="MATE", DISPLAY=":0")
ck("Arabic summary names X11 and MATE", "X11" in E.summary_ar(s) and "MATE" in E.summary_ar(s), E.summary_ar(s))

# window mode: the honest answer per session
wl = dict(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="ubuntu:GNOME", WAYLAND_DISPLAY="wayland-0")
ck("GNOME Wayland: window mode reported unavailable",
   in_env(E.window_mode_available, **wl) is False)
ck("GNOME Wayland: the reason is spelled out",
   "GNOME Wayland" in in_env(E.window_mode_note_ar, **wl), in_env(E.window_mode_note_ar, **wl)[:90])
x11 = dict(XDG_SESSION_TYPE="x11", XDG_CURRENT_DESKTOP="MATE", DISPLAY=":0")
ck("X11: window mode follows xprop/xwininfo being installed",
   in_env(E.window_mode_available, **x11) == bool(E._which("xprop") and E._which("xwininfo")))
lab = dict(XDG_SESSION_TYPE="wayland", XDG_CURRENT_DESKTOP="labwc", WAYLAND_DISPLAY="wayland-1")
ck("labwc: window mode needs grim + swaymsg",
   in_env(E.window_mode_available, **lab) == bool(E._which("grim") and E._which("swaymsg")))

print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
