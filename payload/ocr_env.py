#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ocr_env: on which desktop session are we running, and how do we take a screenshot and read the clipboard there.

One package, four worlds:
  X11 + MATE        -> MATE keybindings, Gdk root grab (+ xwd / import / scrot), xclip
  X11 + GNOME       -> gsettings custom keybindings, same capture, xclip
  Wayland + GNOME   -> gsettings custom keybindings, gnome-screenshot / org.gnome.Shell.Screenshot / xdg portal, wl-clipboard
  Wayland + wlroots -> grim (sway: crop to the focused window), wl-clipboard, labwc / sway config

Nothing here decides anything about keybindings; that lives in ocr_keys.py.
"""
import os, re, shutil, subprocess, sys, tempfile

LOG = None
CACHE = None
LAST = {}                      # what the last capture really did: backend, window, fell_back_to_screen


def configure(cache_dir=None, logger=None, notify=None, cancel_check=None):
    global CACHE, LOG, NOTIFY, CANCELLED
    if cache_dir:
        CACHE = cache_dir
    if logger is not None:
        LOG = logger
    if notify is not None:
        NOTIFY = notify
    if cancel_check is not None:
        CANCELLED = cancel_check


NOTIFY = None
CANCELLED = None


def _cancelled():
    """Escape, closing the window or a new shortcut must also stop a request that is waiting on the portal."""
    try:
        return bool(CANCELLED and CANCELLED())
    except Exception:
        return False


def _say(msg):
    """Say something out loud before a step that may sit and wait for the user."""
    if NOTIFY and msg:
        try:
            NOTIFY(msg)
        except Exception:
            pass


def _log(*a):
    if LOG:
        try:
            LOG(*a)
        except Exception:
            pass


def _which(x):
    p = shutil.which(x)
    if p:
        return p
    q = os.path.expanduser("~/.local/bin/" + x)
    return q if os.path.exists(q) else None


def _run(cmd, timeout=10, inp=None):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, input=inp,
                           stdin=None if inp is not None else subprocess.DEVNULL)
        return r.returncode, r.stdout, r.stderr
    except Exception as e:
        return 1, b"", str(e).encode()


def _tmp_png():
    d = CACHE or os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "khaled-ocr")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        d = tempfile.gettempdir()
    fd, p = tempfile.mkstemp(suffix=".png", prefix="cap-", dir=d)
    os.close(fd)
    return p


# ------------------------------------------------------------------ session
_TOKEN_GNOME = ("gnome", "ubuntu", "unity", "gnome-classic", "gnome-xorg")
_TOKEN_MATE = ("mate",)
_TOKEN_WLROOTS = ("sway", "labwc", "wayfire", "river", "hyprland", "wlroots", "kde-plasma-wayland")


def _tokens():
    raw = " ".join(os.environ.get(k, "") for k in ("XDG_CURRENT_DESKTOP", "XDG_SESSION_DESKTOP", "DESKTOP_SESSION"))
    return raw, [t for t in re.split(r"[:;\s]+", raw.lower()) if t]


def _os_release():
    d = {}
    try:
        with open("/etc/os-release", encoding="utf-8", errors="replace") as f:
            for line in f:
                if "=" in line:
                    k, v = line.rstrip("\n").split("=", 1)
                    d[k] = v.strip().strip('"')
    except Exception:
        pass
    return d


def _dbus_name_present(name, timeout=3):
    """True when something owns that name on the session bus (no lease needed, no call made)."""
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS") and not os.path.exists("/run/user/%d/bus" % os.getuid()):
        return False
    rc, out, _ = _run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus",
                       "--object-path", "/org/freedesktop/DBus", "--method",
                       "org.freedesktop.DBus.NameHasOwner", name], timeout)
    return rc == 0 and b"true" in out


def session():
    """Everything the rest of the program needs to know about the session it is running in."""
    st = (os.environ.get("XDG_SESSION_TYPE") or "").strip().lower()
    wl = os.environ.get("WAYLAND_DISPLAY") or ""
    dp = os.environ.get("DISPLAY") or ""
    raw, toks = _tokens()
    if wl:
        typ = "wayland"
    elif dp:
        typ = "x11"
    elif st in ("wayland", "x11"):
        typ = st                     # declared, but no socket visible from here (systemd unit, ssh, sudo)
    else:
        typ = "none"
    if any(t in _TOKEN_MATE for t in toks):
        desk = "mate"
    elif any(t in _TOKEN_WLROOTS for t in toks):
        desk = "wlroots"
    elif any(t in ("kde", "plasma") for t in toks):
        desk = "kde"
    elif any(t in _TOKEN_GNOME for t in toks) or "gnome" in raw.lower():
        desk = "gnome"
    elif typ == "wayland":
        desk = "wlroots" if _which("grim") else "other"
    elif typ == "x11":
        desk = "other"
    else:
        desk = "other"
    osr = _os_release()
    return {"type": typ, "desktop": desk, "raw_desktop": os.environ.get("XDG_CURRENT_DESKTOP", ""),
            "session_desktop": os.environ.get("XDG_SESSION_DESKTOP", ""),
            "xdg_session_type": st, "wayland_display": wl, "display": dp,
            "os": (osr.get("PRETTY_NAME") or osr.get("NAME") or "?"),
            "os_id": osr.get("ID", ""), "os_version": osr.get("VERSION_ID", ""),
            "uid": os.getuid()}


def summary_ar(s=None):
    s = s or session()
    if s["type"] == "none":
        return "من غير جلسة رسومية (DISPLAY و WAYLAND_DISPLAY فاضيين)"
    t = {"wayland": "Wayland", "x11": "X11"}.get(s["type"], s["type"])
    d = {"gnome": "GNOME", "mate": "MATE", "wlroots": "wlroots (labwc/sway)", "kde": "KDE Plasma",
         "other": "سطح مكتب تاني"}.get(s["desktop"], s["desktop"])
    extra = s["raw_desktop"] or s["session_desktop"] or "-"
    return "%s + %s  (%s)" % (t, d, extra)


def summary_en(s=None):
    s = s or session()
    if s["type"] == "none":
        return "no graphical session (DISPLAY and WAYLAND_DISPLAY are empty)"
    t = {"wayland": "Wayland", "x11": "X11"}.get(s["type"], s["type"])
    d = {"gnome": "GNOME", "mate": "MATE", "wlroots": "wlroots (labwc/sway)", "kde": "KDE Plasma",
         "other": "other desktop"}.get(s["desktop"], s["desktop"])
    return "%s + %s  (%s)" % (t, d, s["raw_desktop"] or s["session_desktop"] or "-")


# ------------------------------------------------------------------ capture backends
def _ok_png(path):
    try:
        if not path or not os.path.exists(path) or os.path.getsize(path) < 100:
            return False
        with open(path, "rb") as f:
            if f.read(8) != b"\x89PNG\r\n\x1a\n":
                return False
        return not _looks_blank(path)
    except Exception:
        return False


def _looks_blank(path):
    try:
        from PIL import Image, ImageStat
        im = Image.open(path).convert("L")
        im.thumbnail((400, 400))
        return max(ImageStat.Stat(im).stddev) < 3
    except Exception:
        return False


def _gio():
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    return Gio, GLib


def _session_bus():
    Gio, GLib = _gio()
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def _b_shell(out, window=False, timeout=8):
    """org.gnome.Shell.Screenshot. Works on GNOME Wayland, but GNOME 45+ only answers the portal
    backend and the Screenshot app, so a plain program usually gets AccessDenied here. Cheap to try."""
    Gio, GLib = _gio()
    bus = _session_bus()
    if window:
        method, args, sig = "ScreenshotWindow", GLib.Variant("(bbbs)", (True, False, False, out)), "(bs)"
    else:
        method, args, sig = "Screenshot", GLib.Variant("(bbs)", (False, False, out)), "(bs)"
    r = bus.call_sync("org.gnome.Shell", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot",
                      method, args, GLib.VariantType(sig), Gio.DBusCallFlags.NONE, timeout * 1000, None)
    ok, used = r.unpack()
    used = used or out
    if not ok:
        raise RuntimeError("Shell.Screenshot said no")
    return used


def _b_gnome_screenshot(out, window=False, timeout=20):
    """The gnome-screenshot program. On Wayland it asks the Shell for the whole screen (silent, no dialog);
    it cannot do a single window on Wayland at all."""
    exe = _which("gnome-screenshot")
    if not exe:
        raise RuntimeError("gnome-screenshot مش متثبت")
    if window and session()["type"] == "wayland":
        raise RuntimeError("gnome-screenshot ما بيعملش نافذة على Wayland")
    cmd = [exe] + (["-w"] if window else []) + ["-f", out]
    try:
        os.unlink(out)
    except OSError:
        pass
    rc, o, e = _run(cmd, timeout)
    if rc != 0 or not os.path.exists(out):
        raise RuntimeError("gnome-screenshot فشل: " + (e or o).decode("utf-8", "replace").strip()[:120])
    return out


def _b_portal(out, window=False, timeout=15):
    """xdg-desktop-portal Screenshot. Works on GNOME and wlroots; silent when the portal allows
    non-interactive grabs. A window-only target (8) only exists on portal interface version 3."""
    Gio, GLib = _gio()
    bus = _session_bus()
    DEST, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
    IFR = "org.freedesktop.portal.Screenshot"
    target = None
    if window:
        try:
            pv = bus.call_sync(DEST, PATH, "org.freedesktop.DBus.Properties", "Get",
                               GLib.Variant("(ss)", (IFR, "AvailableTargets")),
                               GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, 3000, None)
            mask = pv.unpack()[0]
            if isinstance(mask, tuple):
                mask = mask[0]
            if int(mask) & 8:
                target = 8
        except Exception:
            target = None
        if target is None:
            raise RuntimeError("البوابة ما بتدعمش نافذة لوحدها (portal < 3)")
    token = "khaledocr%d" % (os.getpid() + (int.from_bytes(os.urandom(2), "big")))
    uniq = (bus.get_unique_name() or ":0.0")[1:].replace(".", "_")
    guess = "%s/request/%s/%s" % (PATH, uniq, token)
    state = {}
    loop = GLib.MainLoop()

    def on_resp(conn, sender, path, iface, sig, params, data=None):
        try:
            code, results = params.unpack()
            state["code"] = int(code)
            u = results.get("uri")
            state["uri"] = str(u) if u else None
        except Exception:
            state["code"] = 2
        loop.quit()

    sub = bus.signal_subscribe(DEST, "org.freedesktop.portal.Request", "Response", guess, None,
                               Gio.DBusSignalFlags.NONE, on_resp)
    opts = {"handle_token": GLib.Variant("s", token),
            "interactive": GLib.Variant("b", False),
            "modal": GLib.Variant("b", False)}
    if target:
        opts["target"] = GLib.Variant("u", target)
    try:
        r = bus.call_sync(DEST, PATH, IFR, "Screenshot", GLib.Variant("(sa{sv})", ("", opts)),
                          GLib.VariantType("(o)"), Gio.DBusCallFlags.NONE, 6000, None)
        handle = r.unpack()[0]
    except Exception:
        bus.signal_unsubscribe(sub)
        raise
    if handle and handle != guess:                    # the portal may hand back a different request object
        bus.signal_unsubscribe(sub)
        sub = bus.signal_subscribe(DEST, "org.freedesktop.portal.Request", "Response", handle, None,
                                   Gio.DBusSignalFlags.NONE, on_resp)
    alive = {"deadline": True, "tick": True}

    def on_deadline():
        alive["deadline"] = False
        loop.quit()
        return False

    def on_cancel():
        if _cancelled():
            state["cancelled"] = True
            alive["tick"] = False
            loop.quit()
            return False
        return True

    src = GLib.timeout_add_seconds(timeout, on_deadline)
    tick = GLib.timeout_add(400, on_cancel)
    loop.run()
    for sid, still in ((src, alive["deadline"]), (tick, alive["tick"])):
        if still:
            try:
                GLib.source_remove(sid)
            except Exception:
                pass
    bus.signal_unsubscribe(sub)
    if state.get("code") != 0 or not state.get("uri"):
        raise RuntimeError("البوابة ما رجعتش صورة (code=%s)" % state.get("code"))
    from urllib.parse import unquote, urlparse
    src_path = unquote(urlparse(state["uri"]).path)
    shutil.copyfile(src_path, out)
    return out


def _b_grim(out, window=False, timeout=20):
    exe = _which("grim")
    if not exe:
        raise RuntimeError("grim مش متثبت")
    cmd = [exe]
    if window:
        geo = _sway_focused_geometry()
        if not geo:
            raise RuntimeError("ما قدرتش أعرف مكان النافذة على wlroots من غير swaymsg")
        cmd += ["-g", geo]
    cmd.append(out)
    rc, o, e = _run(cmd, timeout)
    if rc != 0:
        raise RuntimeError("grim فشل: " + (e or o).decode("utf-8", "replace").strip()[:120])
    return out


def _sway_focused_geometry():
    """sway only: the focused window rectangle, as grim -g wants it."""
    if not _which("swaymsg"):
        return None
    rc, out, _ = _run(["swaymsg", "-t", "get_tree", "-r"], 5)
    if rc != 0:
        return None
    try:
        import json
        tree = json.loads(out.decode("utf-8", "replace"))

        def walk(n, ox, oy):
            r = n.get("rect") or {}
            x, y = ox + int(r.get("x", 0)), oy + int(r.get("y", 0))
            if n.get("focused") and n.get("type") in ("con", "floating_con") and r.get("width", 0) > 50:
                return x, y, int(r["width"]), int(r["height"])
            for c in n.get("nodes", []) + n.get("floating_nodes", []):
                got = walk(c, x, y)
                if got:
                    return got
            return None
        g = walk(tree, 0, 0)
        return "%d,%d %dx%d" % g if g else None
    except Exception:
        return None


def _b_gdk(out, window=False, timeout=10):
    """X11 only: grab the root window through Gdk. On Wayland this returns nothing useful and GTK complains,
    so it is not even attempted there."""
    if session()["type"] == "wayland":
        raise RuntimeError("Gdk ما بياخدش الشاشة على Wayland")
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    root = Gdk.get_default_root_window()
    if root is None:
        raise RuntimeError("مفيش root window (طبيعي على Wayland)")
    sw, sh = root.get_width(), root.get_height()
    if not sw or not sh:
        raise RuntimeError("مقاس الشاشة صفر")
    x, y, w, h = 0, 0, sw, sh
    if window:
        g = _x11_active_window()
        if not g:
            raise RuntimeError(NO_ACTIVE)
        x, y, w, h = g
        x, y = max(0, x), max(0, y)
        w, h = min(w, sw - x), min(h, sh - y)
        if w < 20 or h < 20:
            raise RuntimeError(NO_ACTIVE)
    pb = Gdk.pixbuf_get_from_window(root, x, y, w, h)
    if pb is None:
        raise RuntimeError("Gdk ما رجعش صورة")
    pb.savev(out, "png", [], [])
    return out


def _b_x11_tools(out, window=False, timeout=20):
    """xwd (x11-apps) or ImageMagick import or scrot; then crop to the active window."""
    crop = None
    if window:
        crop = _x11_active_window()
        if not crop:
            raise RuntimeError(NO_ACTIVE)
    if _which("xwd"):
        raw = out + ".xwd"
        rc, _, _ = _run([_which("xwd"), "-root", "-silent", "-out", raw], timeout)
        if rc == 0 and os.path.exists(raw):
            if _which("convert"):
                rc2, _, _ = _run([_which("convert"), raw, out], timeout)
                try:
                    os.unlink(raw)
                except OSError:
                    pass
                if rc2 == 0 and os.path.exists(out):
                    return _crop(out, crop)
            try:
                os.unlink(raw)
            except OSError:
                pass
    for cmd in (["import", "-window", "root", out], ["scrot", "-o", out]):
        exe = _which(cmd[0])
        if exe:
            rc, _, _ = _run([exe] + cmd[1:], timeout)
            if rc == 0 and os.path.exists(out) and os.path.getsize(out) > 100:
                return _crop(out, crop)
    raise RuntimeError("مفيش أداة تصوير على X11 (xwd / import / scrot)")


def _crop(path, box):
    if not box:
        return path
    try:
        from PIL import Image
        im = Image.open(path)
        x, y, w, h = box
        im.crop((x, y, min(im.width, x + w), min(im.height, y + h))).save(path)
    except Exception:
        pass
    return path


def _x11_active_window():
    """The focused window rectangle on X11 without xdotool: _NET_ACTIVE_WINDOW + xwininfo."""
    if not os.environ.get("DISPLAY"):
        return None
    wid = None
    if _which("xprop"):
        rc, out, _ = _run([_which("xprop"), "-root", "_NET_ACTIVE_WINDOW"], 4)
        m = re.search(rb"#\s*(0x[0-9a-fA-F]+)", out or b"")
        if rc == 0 and m:
            wid = m.group(1).decode()
    if not wid or not _which("xwininfo"):
        return None
    rc, out, _ = _run([_which("xwininfo"), "-id", wid], 4)
    if rc != 0:
        return None
    txt = out.decode("utf-8", "replace")
    def num(label):
        m = re.search(label + r":\s*(-?\d+)", txt)
        return int(m.group(1)) if m else None
    x, y = num("Absolute upper-left X"), num("Absolute upper-left Y")
    w, h = num("Width"), num("Height")
    name = ""
    if _which("xprop"):
        rc2, o2, _ = _run([_which("xprop"), "-id", wid, "_NET_WM_NAME"], 3)
        if rc2 == 0:
            m = re.search(r'"(.*)"', (o2 or b"").decode("utf-8", "replace"))
            name = (m.group(1) if m else "")[:80]
    LAST["active"] = {"id": wid, "name": name or "?"}
    if None in (x, y, w, h) or w < 20 or h < 20:
        return None
    return x, y, w, h


# ------------------------------------------------------------------ capture
class PortalRefused(Exception):
    """The portal answered, and the answer was no. code 1 = the user cancelled, 2 = it was refused."""

    def __init__(self, code, detail=""):
        self.code = code
        self.detail = detail
        Exception.__init__(self, "portal response %s%s" % (code, (" " + detail) if detail else ""))


ASK_SCREEN = ("GNOME مش بيدي صورة من غير إذنك، فهفتح لك شاشة التصوير بتاعة النظام دلوقتي. "
              "دوس Enter عشان تاخد الشاشة كلها. ولو مش عايز اضغط Escape.")
ASK_WINDOW = ("GNOME مش بيدي صورة من غير إذنك، فهفتح لك شاشة التصوير بتاعة النظام دلوقتي. "
              "الاختيار الافتراضي فيها الشاشة كلها، فلو عايز النافذة بس دوس Tab لحد ما تختار النافذة، "
              "وبعدين Enter. ولو مش عايز اضغط Escape.")
REFUSED_HELP = ("GNOME رفض التصوير. اعمل كده: اضغط PrintScreen، وبعد ما تظهر شاشة التصوير دوس Enter، "
                "وبعدين Ctrl+C عشان الصورة تتحط في الحافظة، وبعدين Ctrl+Alt+6 عشان أقراها.")


def _portal_props():
    """version and AvailableTargets of the Screenshot portal, or None when it is not there."""
    try:
        Gio, GLib = _gio()
        bus = _session_bus()
        out = {}
        for prop in ("version", "AvailableTargets"):
            try:
                r = bus.call_sync("org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop",
                                  "org.freedesktop.DBus.Properties", "Get",
                                  GLib.Variant("(ss)", ("org.freedesktop.portal.Screenshot", prop)),
                                  GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, 3000, None)
                v = r.unpack()[0]
                out[prop] = int(v[0] if isinstance(v, tuple) else v)
            except Exception:
                pass
        return out or None
    except Exception:
        return None


def _b_portal(out, window=False, interactive=False, timeout=8):
    """xdg-desktop-portal Screenshot. On GNOME this is the only sanctioned route, and GNOME answers
    'refused' (code 2) to a silent request from a normal program, so the caller may have to ask again
    with interactive=True: that opens GNOME's own picker, which the user can drive from the keyboard."""
    Gio, GLib = _gio()
    bus = _session_bus()
    DEST, PATH = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop"
    IFR = "org.freedesktop.portal.Screenshot"
    target = None
    if window:
        props = _portal_props() or {}
        if int(props.get("AvailableTargets") or 0) & 8:
            target = 8
        else:
            raise PortalRefused(2, "البوابة ما بتعرفش نافذة نشطة (AvailableTargets=%s)" % props.get("AvailableTargets"))
    token = "khaledocr%d" % (os.getpid() + int.from_bytes(os.urandom(2), "big"))
    uniq = (bus.get_unique_name() or ":0.0")[1:].replace(".", "_")
    guess = "%s/request/%s/%s" % (PATH, uniq, token)
    state = {}
    loop = GLib.MainLoop()

    def on_resp(conn, sender, path, iface, sig, params, data=None):
        try:
            code, results = params.unpack()
            state["code"] = int(code)
            state["uri"] = results.get("uri")
            state["detail"] = results.get("error") or ""
        except Exception:
            state["code"] = 2
        loop.quit()

    sub = bus.signal_subscribe(DEST, "org.freedesktop.portal.Request", "Response", guess, None,
                               Gio.DBusSignalFlags.NONE, on_resp)
    opts = {"handle_token": GLib.Variant("s", token),
            "interactive": GLib.Variant("b", bool(interactive)),
            "modal": GLib.Variant("b", bool(interactive))}
    if target:
        opts["target"] = GLib.Variant("u", target)
    try:
        r = bus.call_sync(DEST, PATH, IFR, "Screenshot", GLib.Variant("(sa{sv})", ("", opts)),
                          GLib.VariantType("(o)"), Gio.DBusCallFlags.NONE, 6000, None)
        handle = r.unpack()[0]
    except Exception:
        bus.signal_unsubscribe(sub)
        raise
    if handle and handle != guess:                    # the portal may hand back a different request object
        bus.signal_unsubscribe(sub)
        sub = bus.signal_subscribe(DEST, "org.freedesktop.portal.Request", "Response", handle, None,
                                   Gio.DBusSignalFlags.NONE, on_resp)
    alive = {"deadline": True, "tick": True}

    def on_deadline():
        alive["deadline"] = False
        loop.quit()
        return False

    def on_cancel():
        if _cancelled():
            state["cancelled"] = True
            alive["tick"] = False
            loop.quit()
            return False
        return True

    src = GLib.timeout_add_seconds(timeout, on_deadline)
    tick = GLib.timeout_add(400, on_cancel)
    loop.run()
    for sid, still in ((src, alive["deadline"]), (tick, alive["tick"])):
        if still:
            try:
                GLib.source_remove(sid)
            except Exception:
                pass
    bus.signal_unsubscribe(sub)
    if state.get("cancelled"):
        raise PortalRefused(1, "اتلغى من عندنا")
    code = state.get("code")
    if code != 0 or not state.get("uri"):
        raise PortalRefused(code if code is not None else 2, state.get("detail") or "")
    from urllib.parse import unquote, urlparse
    src_path = unquote(urlparse(state["uri"]).path)
    shutil.copyfile(src_path, out)
    _log("capture: portal saved %s (interactive=%s, target=%s)" % (src_path, interactive, target))
    return out


def _b_portal_ask(out, window=False):
    return _b_portal(out, window=window, interactive=True, timeout=60)


def _b_shell(out, window=False, timeout=4):
    """org.gnome.Shell.Screenshot. GNOME 49 and later answer AccessDenied to every program that is not
    the portal backend or the (now unmaintained) Screenshot app, so this is only a cheap first probe:
    other shells that expose the interface still answer it."""
    Gio, GLib = _gio()
    bus = _session_bus()
    if window:
        method, args, sig = "ScreenshotWindow", GLib.Variant("(bbbs)", (True, False, False, out)), "(bs)"
    else:
        method, args, sig = "Screenshot", GLib.Variant("(bbs)", (False, False, out)), "(bs)"
    r = bus.call_sync("org.gnome.Shell", "/org/gnome/Shell/Screenshot", "org.gnome.Shell.Screenshot",
                      method, args, GLib.VariantType(sig), Gio.DBusCallFlags.NONE, timeout * 1000, None)
    ok, used = r.unpack()
    used = used or out
    if not ok:
        raise RuntimeError("Shell.Screenshot said no")
    return used


def _b_gnome_screenshot(out, window=False, timeout=12):
    """The gnome-screenshot program. Unmaintained since GNOME 49 and blocked on Wayland (it calls the
    private Shell interface), so it is only used on X11."""
    exe = _which("gnome-screenshot")
    if not exe:
        raise RuntimeError("gnome-screenshot مش متثبت")
    if session()["type"] == "wayland":
        raise RuntimeError("gnome-screenshot مش شغال على Wayland في GNOME 49 وما بعده")
    cmd = [exe] + (["-w"] if window else []) + ["-f", out]
    try:
        os.unlink(out)
    except OSError:
        pass
    rc, o, e = _run(cmd, timeout)
    if rc != 0 or not os.path.exists(out):
        raise RuntimeError("gnome-screenshot فشل: " + (e or o).decode("utf-8", "replace").strip()[:120])
    return out


def _b_grim(out, window=False, timeout=12):
    exe = _which("grim")
    if not exe:
        raise RuntimeError("grim مش متثبت")
    cmd = [exe]
    if window:
        geo = _sway_focused_geometry()
        if not geo:
            raise RuntimeError("ما قدرتش أعرف مكان النافذة على wlroots من غير swaymsg")
        cmd += ["-g", geo]
    cmd.append(out)
    rc, o, e = _run(cmd, timeout)
    if rc != 0:
        raise RuntimeError("grim فشل: " + (e or o).decode("utf-8", "replace").strip()[:120])
    return out


def _sway_focused_geometry():
    """sway only: the focused window rectangle, as grim -g wants it."""
    if not _which("swaymsg"):
        return None
    rc, out, _ = _run(["swaymsg", "-t", "get_tree", "-r"], 5)
    if rc != 0:
        return None
    try:
        import json
        tree = json.loads(out.decode("utf-8", "replace"))

        def walk(n, ox, oy):
            r = n.get("rect") or {}
            x, y = ox + int(r.get("x", 0)), oy + int(r.get("y", 0))
            if n.get("focused") and n.get("type") in ("con", "floating_con") and r.get("width", 0) > 50:
                return x, y, int(r["width"]), int(r["height"])
            for c in n.get("nodes", []) + n.get("floating_nodes", []):
                got = walk(c, x, y)
                if got:
                    return got
            return None
        g = walk(tree, 0, 0)
        return "%d,%d %dx%d" % g if g else None
    except Exception:
        return None


def _b_gdk(out, window=False, timeout=10):
    """X11 only: grab the root window through Gdk. On Wayland this returns nothing useful and GTK complains,
    so it is not even attempted there."""
    if session()["type"] == "wayland":
        raise RuntimeError("Gdk ما بياخدش الشاشة على Wayland")
    import gi
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk
    root = Gdk.get_default_root_window()
    if root is None:
        raise RuntimeError("مفيش root window")
    sw, sh = root.get_width(), root.get_height()
    if not sw or not sh:
        raise RuntimeError("مقاس الشاشة صفر")
    x, y, w, h = 0, 0, sw, sh
    if window:
        g = _x11_active_window()
        if not g:
            raise RuntimeError(NO_ACTIVE)
        x, y, w, h = g
        x, y = max(0, x), max(0, y)
        w, h = min(w, sw - x), min(h, sh - y)
        if w < 20 or h < 20:
            raise RuntimeError(NO_ACTIVE)
    pb = Gdk.pixbuf_get_from_window(root, x, y, w, h)
    if pb is None:
        raise RuntimeError("Gdk ما رجعش صورة")
    pb.savev(out, "png", [], [])
    return out


def _b_x11_tools(out, window=False, timeout=20):
    """xwd (x11-apps) or ImageMagick import or scrot; then crop to the active window."""
    crop = None
    if window:
        crop = _x11_active_window()
        if not crop:
            raise RuntimeError(NO_ACTIVE)
    if _which("xwd"):
        raw = out + ".xwd"
        rc, _, _ = _run([_which("xwd"), "-root", "-silent", "-out", raw], timeout)
        if rc == 0 and os.path.exists(raw):
            if _which("convert"):
                rc2, _, _ = _run([_which("convert"), raw, out], timeout)
                try:
                    os.unlink(raw)
                except OSError:
                    pass
                if rc2 == 0 and os.path.exists(out):
                    return _crop(out, crop)
            try:
                os.unlink(raw)
            except OSError:
                pass
    for cmd in (["import", "-window", "root", out], ["scrot", "-o", out]):
        exe = _which(cmd[0])
        if exe:
            rc, _, _ = _run([exe] + cmd[1:], timeout)
            if rc == 0 and os.path.exists(out) and os.path.getsize(out) > 100:
                return _crop(out, crop)
    raise RuntimeError("مفيش أداة تصوير على X11 (xwd / import / scrot)")


def _crop(path, box):
    if not box:
        return path
    try:
        from PIL import Image
        im = Image.open(path)
        x, y, w, h = box
        im.crop((x, y, min(im.width, x + w), min(im.height, y + h))).save(path)
    except Exception:
        pass
    return path


def _x11_active_window():
    """The focused window rectangle on X11 without xdotool: _NET_ACTIVE_WINDOW + xwininfo."""
    if not os.environ.get("DISPLAY"):
        return None
    wid = None
    if _which("xprop"):
        rc, out, _ = _run([_which("xprop"), "-root", "_NET_ACTIVE_WINDOW"], 4)
        m = re.search(rb"#\s*(0x[0-9a-fA-F]+)", out or b"")
        if rc == 0 and m:
            wid = m.group(1).decode()
    if not wid or not _which("xwininfo"):
        return None
    rc, out, _ = _run([_which("xwininfo"), "-id", wid], 4)
    if rc != 0:
        return None
    txt = out.decode("utf-8", "replace")

    def num(label):
        m = re.search(label + r":\s*(-?\d+)", txt)
        return int(m.group(1)) if m else None
    x, y = num("Absolute upper-left X"), num("Absolute upper-left Y")
    w, h = num("Width"), num("Height")
    name = ""
    if _which("xprop"):
        rc2, o2, _ = _run([_which("xprop"), "-id", wid, "_NET_WM_NAME"], 3)
        if rc2 == 0:
            m = re.search(r'"(.*)"', (o2 or b"").decode("utf-8", "replace"))
            name = (m.group(1) if m else "")[:80]
    LAST["active"] = {"id": wid, "name": name or "?"}
    if None in (x, y, w, h) or w < 20 or h < 20:
        return None
    return x, y, w, h


class CaptureError(Exception):
    pass


NO_ACTIVE = "NOACTIVE"          # X11 is fine, there is just no focused window to aim at

NAME = {_b_shell: "gnome-shell-dbus", _b_gnome_screenshot: "gnome-screenshot", _b_portal: "xdg-desktop-portal",
        _b_portal_ask: "xdg-desktop-portal (بموافقتك)", _b_grim: "grim", _b_gdk: "gdk",
        _b_x11_tools: "x11-tools"}


def _plan(window):
    """The backends for this session, in the order that wastes the least of his time."""
    s = session()
    steps = []
    if s["type"] == "wayland":
        if s["desktop"] == "wlroots":
            steps = [dict(fn=_b_grim, timeout=15)]
        elif s["desktop"] == "kde":
            steps = [dict(fn=_b_portal, timeout=8), dict(fn=_b_grim, timeout=10)]
        else:
            # GNOME 49+: the Shell interface is closed to us, gnome-screenshot is blocked the same way,
            # and a silent portal request is refused. So: one cheap probe, one silent try, then ask.
            steps = [dict(fn=_b_shell, timeout=4),
                     dict(fn=_b_portal, timeout=6),
                     dict(fn=_b_portal_ask, timeout=60, ask=True),
                     dict(fn=_b_grim, timeout=8)]
        steps.append(dict(fn=_b_x11_tools, timeout=8))       # last resort: an XWayland root grab
        return steps
    return [dict(fn=_b_gdk, timeout=10), dict(fn=_b_x11_tools, timeout=20),
            dict(fn=_b_gnome_screenshot, timeout=15), dict(fn=_b_portal, timeout=6)]


def capture(window=False, allow_ask=True):
    """Returns a PNG path. Sets LAST: which backend worked, why anything had to change, portal codes.
    allow_ask=False never opens the permission window: used by doctor, which must not surprise him."""
    state = {"asked": False, "cancelled": False, "portal_code": None, "no_active": False, "detail": "",
             "allow_ask": bool(allow_ask)}
    return _capture(window, state)


def _capture(window, state):
    s = session()
    LAST.clear()
    LAST.update({"session": summary_en(s), "backend": None, "window": bool(window), "fell_back_to_screen": False,
                 "no_active": False, "asked": state["asked"], "cancelled": state["cancelled"],
                 "portal_code": state["portal_code"], "tried": []})
    if s["type"] == "none":
        raise CaptureError("مفيش جلسة رسومية (DISPLAY و WAYLAND_DISPLAY فاضيين)")
    problems = []
    weak = None                      # a real PNG that just looks uniform: an empty desktop is a real answer
    for step in _plan(window):
        fn = step["fn"]
        if step.get("ask") and (not state["allow_ask"] or state["asked"] or state["cancelled"]):
            continue                 # never ask him twice in one press, and never from doctor
        out = _tmp_png()
        try:
            if step.get("ask"):
                state["asked"] = True
                LAST["asked"] = True
                _say(ASK_WINDOW if window else ASK_SCREEN)
            p = fn(out, window=window)
            if _ok_png(p):
                LAST["backend"] = NAME.get(fn, fn.__name__)
                LAST["window"] = bool(window)
                _log("capture: %s ok (%s, window=%s)" % (LAST["backend"], p, window))
                return p
            if p and os.path.exists(p) and os.path.getsize(p) > 100:
                weak = (p, NAME.get(fn, fn.__name__))
            problems.append("%s: صورة فاضية" % NAME.get(fn, fn.__name__))
        except PortalRefused as e:
            state["portal_code"] = e.code
            LAST["portal_code"] = e.code
            if e.code == 1:
                state["cancelled"] = True
                LAST["cancelled"] = True
            problems.append("%s: رفض (%s)" % (NAME.get(fn, fn.__name__), e.code))
            _log("capture: portal refused, code=%s %s" % (e.code, e.detail))
        except Exception as e:
            if NO_ACTIVE in str(e):
                state["no_active"] = True
                LAST["no_active"] = True
            problems.append("%s: %s" % (NAME.get(fn, fn.__name__), e))
            _log("capture: %s failed: %s" % (NAME.get(fn, fn.__name__), e))
        try:
            if not (weak and weak[0] == out):
                os.unlink(out)
        except OSError:
            pass
        LAST["tried"] = problems[:]
    if weak:
        # every backend gave the same flat picture: that is what the screen looks like (an empty
        # workspace), so hand it over instead of claiming the capture failed.
        LAST["backend"] = weak[1]
        LAST["window"] = bool(window)
        LAST["blank"] = True
        _log("capture: %s returned a uniform image; using it (screen probably empty)" % weak[1])
        if window:
            LAST["fell_back_to_screen"] = LAST.get("no_active", False) or not window_mode_available()
        return weak[0]
    if window:
        # A window-only grab is not offered by this session: read the whole screen instead of failing,
        # and say so out loud so the text he hears is not silently from the wrong place.
        p = _capture(False, state)
        LAST["fell_back_to_screen"] = True
        LAST["window"] = False
        LAST["no_active"] = bool(state["no_active"])
        _log("capture: window mode unavailable, used whole screen")
        return p
    raise CaptureError(failure_note(problems))


def failure_note(problems):
    """Why it failed, in words he can act on."""
    s = session()
    if LAST.get("cancelled"):
        return "لغيت التصوير. مفيش حاجة اتقريت."
    if s["type"] == "wayland" and s["desktop"] == "gnome":
        if LAST.get("portal_code") == 2:
            return REFUSED_HELP
        return ("GNOME ما رضيش يديني صورة الشاشة. " + REFUSED_HELP)
    return "ما قدرتش ألتقط الشاشة. " + " | ".join(problems[:3])


def window_mode_available():
    """Honest answer per session, used by doctor and by the spoken notice."""
    s = session()
    if s["type"] == "x11":
        return bool(s["display"] and (_which("xprop") or _which("xwininfo")))
    if s["desktop"] == "wlroots":
        return bool(_which("grim") and _which("swaymsg"))
    if s["type"] == "wayland" and s["desktop"] == "gnome":
        props = _portal_props() or {}
        return bool(int(props.get("AvailableTargets") or 0) & 8)
    return False


def fallback_note_ar():
    """Why this press read the whole screen instead of one window: the honest sentence."""
    if not window_mode_available():
        return window_mode_note_ar()
    if LAST.get("no_active"):
        return "مفيش نافذة مفتوحة في المقدمة دلوقتي، فقريت الشاشة كلها."
    return "ما قدرتش أمسك النافذة لوحدها، فقريت الشاشة كلها."


def window_mode_note_ar():
    s = session()
    if window_mode_available():
        return ""
    if s["type"] == "none":
        return "مفيش جلسة رسومية، فمفيش التقاط ولا نافذة."
    if s["type"] == "x11" and not s["display"]:
        return "مفيش DISPLAY في الجلسة دي، فمفيش التقاط ولا نافذة."
    if s["type"] == "wayland" and s["desktop"] == "gnome":
        return ("على GNOME Wayland مفيش طريقة مسموحة لبرنامج عادي ياخد النافذة لوحدها من غير اختيارك: "
                "واجهة Shell.Screenshot محجوزة للبوابة، وواجهة Introspect كمان محجوزة، "
                "والبوابة ما بتعرفش النافذة النشطة قبل نسختها الثالثة اللي GNOME ما بيدعمهاش. "
                "فالاختصار بياخد الشاشة كلها، وإلا بتختار النافذة بنفسك من شاشة التصوير بتاعة النظام.")
    if s["type"] == "wayland":
        return "على Wayland ده مفيش طريقة لنافذة لوحدها، فالاختصار بياخد الشاشة كلها."
    return "أداة قراءة النافذة الحالية مش موجودة (x11-utils)، فالاختصار بياخد الشاشة كلها."


def diagnose():
    """What each door really says on this machine, without ever opening a permission window."""
    s = session()
    out = {"session": summary_ar(s), "portal_props": _portal_props(), "grim": _which("grim"),
           "wayland_info": _which("wayland-info"), "shell_dbus": None, "portal_silent": None,
           "portal_targets": None}
    try:
        _b_shell(_tmp_png(), window=False, timeout=4)
        out["shell_dbus"] = "شغال"
    except Exception as e:
        out["shell_dbus"] = str(e)[:160]
    try:
        p = _b_portal(_tmp_png(), timeout=6)
        out["portal_silent"] = "شغال (%d بايت)" % os.path.getsize(p)
    except PortalRefused as e:
        out["portal_silent"] = "رفض، code=%s %s" % (e.code, e.detail)
    except Exception as e:
        out["portal_silent"] = str(e)[:160]
    return out


# ------------------------------------------------------------------ clipboard
def clipboard_kind():
    s = session()
    if s["type"] == "wayland" and (_which("wl-paste") or _which("wl-copy")):
        return "wayland"
    if s["type"] == "x11" and _which("xclip"):
        return "x11"
    if _which("wl-paste"):
        return "wayland"
    return None


def clipboard_targets():
    k = clipboard_kind()
    if k == "wayland":
        rc, out, _ = _run([_which("wl-paste") or "wl-paste", "--list-types"], 4)
        return [t.strip() for t in out.decode("utf-8", "replace").splitlines() if t.strip()] if rc == 0 else []
    if k == "x11":
        rc, out, _ = _run([_which("xclip") or "xclip", "-selection", "clipboard", "-t", "TARGETS", "-o"], 4)
        return out.decode("utf-8", "replace").split() if rc == 0 else []
    return []


def clipboard_get(mt, timeout=10):
    k = clipboard_kind()
    if k == "wayland":
        rc, out, _ = _run([_which("wl-paste") or "wl-paste", "--no-newline", "--type", mt], timeout)
        return out if rc == 0 and out else None
    if k == "x11":
        rc, out, _ = _run([_which("xclip") or "xclip", "-selection", "clipboard", "-t", mt, "-o"], timeout)
        return out if rc == 0 and out else None
    return None


IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")


def clipboard_image_or_file():
    """A path to an image: a clipboard bitmap, or a file copied in the file manager. None if neither."""
    if clipboard_kind() is None:
        return None
    t = clipboard_targets()
    for mt in ("image/png", "image/jpeg", "image/bmp", "image/tiff", "image/webp"):
        if mt in t:
            data = clipboard_get(mt)
            if data:
                p = _tmp_png()
                with open(p, "wb") as f:
                    f.write(data)
                if _ok_png(p) or os.path.getsize(p) > 200:
                    _log("clipboard: got %s (%d bytes)" % (mt, len(data)))
                    return p
    cands = []
    for mt in ("x-special/gnome-copied-files", "x-special/mate-copied-files", "text/uri-list",
               "UTF8_STRING", "text/plain;charset=utf-8", "text/plain"):
        if mt in t:
            data = clipboard_get(mt, 4)
            if data:
                cands += data.decode("utf-8", "replace").splitlines()
    from urllib.parse import unquote
    for c in cands:
        c = c.strip().strip("'\"")
        if c.startswith("file://"):
            c = unquote(c[7:])
        c = os.path.expanduser(c)
        if c.lower().endswith(IMG_EXT) and os.path.isfile(c):
            return c
    return None


def clipboard_set_text(text):
    k = clipboard_kind()
    if k == "wayland":
        exe = _which("wl-copy")
        if not exe:
            return False
        rc, _, _ = _run([exe], 10, inp=text.encode("utf-8"))
        return rc == 0
    if k == "x11":
        exe = _which("xclip")
        if not exe:
            return False
        try:                                    # xclip must stay alive to serve the selection
            p = subprocess.Popen([exe, "-selection", "clipboard"], stdin=subprocess.PIPE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            p.stdin.write(text.encode("utf-8"))
            p.stdin.close()
            return True
        except Exception:
            return False
    return False


def clipboard_set_png(path):
    k = clipboard_kind()
    try:
        data = open(path, "rb").read()
    except Exception:
        return False
    if k == "wayland":
        exe = _which("wl-copy")
        if not exe:
            return False
        rc, _, _ = _run([exe, "--type", "image/png"], 15, inp=data)
        return rc == 0
    if k == "x11":
        exe = _which("xclip")
        if not exe:
            return False
        try:
            p = subprocess.Popen([exe, "-selection", "clipboard", "-t", "image/png", "-i"], stdin=subprocess.PIPE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            p.stdin.write(data)
            p.stdin.close()
            return True
        except Exception:
            return False
    return False


# ------------------------------------------------------------------ what doctor prints
def backend_report():
    """What this session offers, without taking a screenshot: names, tools, D-Bus services."""
    s = session()
    tools = {k: _which(k) for k in ("gnome-screenshot", "grim", "wl-paste", "wl-copy", "xclip", "xwd", "import",
                                    "scrot", "xprop", "xwininfo", "gsettings", "gdbus", "swaymsg", "gnome-screenshot")}
    return {"session": s, "tools": tools,
            "shell_dbus": _dbus_name_present("org.gnome.Shell"),
            "portal_bus": _dbus_name_present("org.freedesktop.portal.Desktop"),
            "clipboard": clipboard_kind(),
            "window_mode": window_mode_available(),
            "chain": [NAME.get(st["fn"], st["fn"].__name__) for st in _plan(False)],
            "portal": _portal_props()}


def _main(argv):
    import json
    if "--json" in argv:
        r = backend_report()
        print(json.dumps({"session": r["session"], "summary_ar": summary_ar(), "summary_en": summary_en(),
                          "clipboard": r["clipboard"], "window_mode": r["window_mode"],
                          "window_note": window_mode_note_ar(),
                          "tools": {k: (v or "") for k, v in r["tools"].items()},
                          "shell_dbus": r["shell_dbus"], "portal_bus": r["portal_bus"],
                          "portal_props": r["portal"], "chain": r["chain"]},
                         ensure_ascii=False, indent=1))
        return 0
    if "--diagnose" in argv:
        d = diagnose()
        print("الجلسة:", d["session"])
        print("البوابة:", d["portal_props"])
        print("Shell.Screenshot:", d["shell_dbus"])
        print("البوابة من غير موافقة:", d["portal_silent"])
        print("grim:", d["grim"] or "مش متثبت", "| wayland-info:", d["wayland_info"] or "مش متثبت")
        return 0
    r = backend_report()
    print("الجلسة:", summary_ar())
    print("XDG_SESSION_TYPE=%s  WAYLAND_DISPLAY=%s  DISPLAY=%s" % (
        r["session"]["xdg_session_type"] or "-", r["session"]["wayland_display"] or "-",
        r["session"]["display"] or "-"))
    print("النظام:", r["session"]["os"])
    print("الحافظة:", {"wayland": "wl-clipboard", "x11": "xclip", None: "مفيش"}[r["clipboard"]])
    print("النافذة الحالية:", "متاحة" if r["window_mode"] else "مش متاحة")
    if not r["window_mode"]:
        print("  " + window_mode_note_ar())
    print("ترتيب الالتقاط:", " -> ".join(r["chain"]))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
