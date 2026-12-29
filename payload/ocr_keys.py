#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ocr_keys: the seven shortcuts, in whatever keybinding system this session has.

  GNOME (Wayland or Xorg) -> gsettings custom keybindings in
                             org.gnome.settings-daemon.plugins.media-keys
  MATE                    -> org.mate.control-center.keybinding under /org/mate/desktop/keybindings/
  wlroots (labwc)         -> a marked block inside ~/.config/labwc/rc.xml
  wlroots (sway)          -> a marked block inside ~/.config/sway/config

Same seven shortcuts everywhere; --alt-keys moves them to Super+Alt.

  ocr_keys.py install [--alt] [--env auto|gnome|mate|labwc|sway] [--bin PATH] [--json] [--dry-run]
  ocr_keys.py remove  [--json] [--dry-run]
  ocr_keys.py status  [--json]
  ocr_keys.py probe   [--json]        (only on X11 with xdotool: presses the key for real)
"""
import json, os, re, shutil, subprocess, sys, time

# (id, الاسم, الأمر, Ctrl+Alt, Super+Alt, يحتاج التقاط نافذة واحدة؟)
# على Wayland لا يستطيع برنامج عادي التقاط نافذة واحدة، فالأمران اللذان يحتاجان ذلك لا يُسجَّل لهما اختصار
# (لأنهما سيقرآن الشاشة كلها، فيصيران تكرارًا لاختصار الشاشة). الأمران نفسهما يبقيان متاحين من الطرفية،
# وعلى X11 يُسجَّلان كالمعتاد.
KEYS = [
    ("ocr-window",       "قارئ الصور: قراءة النافذة الحالية",            "window",            "<Control><Alt>5",         "<Super><Alt>5",         True),
    ("ocr-image",        "قارئ الصور: قراءة صورة (من الحافظة أو ملف)",   "clip",              "<Control><Alt>6",         "<Super><Alt>6",         False),
    ("ocr-screen",       "قارئ الصور: قراءة الشاشة كلها",                "screen",            "<Control><Alt>7",         "<Super><Alt>7",         False),
    ("ocr-translate",    "قارئ الصور: ترجمة آخر نص متقرا",               "translate-last",    "<Control><Alt>8",         "<Super><Alt>8",         False),
    ("ocr-desc-window",  "قارئ الصور: وصف النافذة الحالية",              "describe-window",   "<Control><Alt><Shift>5",  "<Super><Alt><Shift>5",  True),
    ("ocr-desc-image",   "قارئ الصور: وصف صورة (من الحافظة أو ملف)",     "describe-image",    "<Control><Alt><Shift>6",  "<Super><Alt><Shift>6",  False),
    ("ocr-desc-screen",  "قارئ الصور: وصف الشاشة كلها",                  "describe-screen",   "<Control><Alt><Shift>7",  "<Super><Alt><Shift>7",  False),
    ("ocr-ask",          "قارئ الصور: اسأل عن آخر صورة",                 "ask",               "<Control><Alt>9",         "<Super><Alt>9",         False),
]


def session_can_capture_window():
    """A single window can only be grabbed on X11 (or on Wayland through a compositor that offers it)."""
    if os.environ.get("OCR_ASSUME_WINDOW"):
        return os.environ["OCR_ASSUME_WINDOW"] not in ("0", "no", "false")
    st = (os.environ.get("XDG_SESSION_TYPE") or "").lower()
    de = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
    if st == "wayland" or os.environ.get("WAYLAND_DISPLAY"):
        return ("labwc" in de) or ("sway" in de)      # wlroots can target a window; GNOME cannot
    return True


def active_keys():
    """The shortcuts that are worth registering in this session: no duplicates, no dead keys."""
    can_window = session_can_capture_window()
    return [k for k in KEYS if (not k[5]) or can_window]


def skipped_keys():
    can_window = session_can_capture_window()
    return [k for k in KEYS if k[5] and not can_window]

GNOME_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
GNOME_RELOC = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
GNOME_PREFIX = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
MATE_SCHEMA = "org.mate.control-center.keybinding"
MATE_DIR = "/org/mate/desktop/keybindings"

GNOME_SCAN = ["org.gnome.desktop.wm.keybindings", "org.gnome.mutter.keybindings",
              "org.gnome.shell.keybindings", GNOME_SCHEMA,
              "org.gnome.desktop.screenshotextensions", "org.gnome.desktop.a11y.keyboard"]
MATE_SCAN = ["org.mate.Marco.global-keybindings", "org.mate.Marco.window-keybindings",
             "org.mate.SettingsDaemon.plugins.media-keys", "org.mate.interface"]

LABWC_CFG = os.path.expanduser("~/.config/labwc/rc.xml")
SWAY_CFG = os.path.expanduser("~/.config/sway/config")
MARK_B, MARK_E = "khaled-ocr begin", "khaled-ocr end"


def _run(cmd, timeout=15, inp=None):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, input=inp,
                           stdin=None if inp is not None else subprocess.DEVNULL)
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except Exception as e:
        return 1, "", str(e)


def _which(x):
    return shutil.which(x)


def gs(*args):
    if not _which("gsettings"):
        return 1, "", "gsettings مش موجود"
    return _run(["gsettings"] + list(args), 10)


def has_schema(name):
    if not _which("gsettings"):
        return False
    for sub in ("list-schemas", "list-relocatable-schemas"):
        rc, out, _ = gs(sub)
        if rc == 0 and name in out.split():
            return True
    return False


def gs_get(schema, key):
    rc, out, _ = gs("get", schema, key)
    return out.strip() if rc == 0 else None


def gs_set(schema, key, value):
    rc, out, err = gs("set", schema, key, value)
    return rc == 0, (err or out).strip()


def accel_list(raw):
    """Every accelerator inside a gsettings value: 'x' or ['x','y'] or @as []."""
    if not raw:
        return []
    return [m for m in re.findall(r"'([^']*)'", raw) if m]


def norm(acc):
    a = (acc or "").strip().lower()
    if not a or a in ("disabled", "[]"):
        return ""
    a = a.replace("<primary>", "<control>").replace("<ctrl>", "<control>")
    mods = sorted(set(re.findall(r"<[^>]+>", a)))
    key = re.sub(r"<[^>]+>", "", a)
    if not key:
        return ""
    return "+".join(mods) + "|" + key


def _scan(schemas):
    used = {}
    for sc in schemas:
        rc, out, _ = gs("list-recursively", sc)
        if rc != 0:
            continue
        for line in out.splitlines():
            parts = line.split(None, 2)
            if len(parts) < 3:
                continue
            for a in accel_list(parts[2]):
                n = norm(a)
                if n:
                    used.setdefault(n, "%s %s" % (sc, parts[1]))
    return used


def _custom_used(reloc, root_dir, skip_prefix):
    """Accelerators already used by other custom keybindings (never ours)."""
    used = {}
    if not has_schema(reloc) or not _which("dconf"):
        return used
    rc, out, _ = _run(["dconf", "list", root_dir + "/"], 8)
    for d in (out or "").splitlines():
        d = d.strip().strip("/")
        if not d or d.startswith(skip_prefix):
            continue
        rc2, val, _ = gs("get", "%s:%s/%s/" % (reloc, root_dir, d), "binding")
        if rc2 == 0:
            n = norm(val.strip().strip("'"))
            if n:
                used[n] = "custom:%s" % d
    return used


# ------------------------------------------------------------------ gsettings array (GNOME custom-keybindings)
def _read_paths():
    raw = gs_get(GNOME_SCHEMA, "custom-keybindings")
    return accel_list(raw)


def _write_paths(paths):
    val = "[" + ", ".join("'%s'" % p for p in paths) + "]" if paths else "@as []"
    return gs_set(GNOME_SCHEMA, "custom-keybindings", val)


# ------------------------------------------------------------------ detection
def keys_system(env_hint="auto"):
    if env_hint and env_hint != "auto":
        return env_hint
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ocr_env
        s = ocr_env.session()
    except Exception:
        s = {"type": "", "desktop": ""}
    d = s.get("desktop", "")
    if d == "mate" and has_schema(MATE_SCHEMA):
        return "mate"
    if d == "gnome" and has_schema(GNOME_RELOC):
        return "gnome"
    if d == "wlroots":
        if os.path.isdir(os.path.dirname(LABWC_CFG)):
            return "labwc"
        if os.path.exists(SWAY_CFG):
            return "sway"
    if has_schema(GNOME_RELOC):
        return "gnome"
    if has_schema(MATE_SCHEMA):
        return "mate"
    if os.path.isdir(os.path.dirname(LABWC_CFG)):
        return "labwc"
    if os.path.exists(SWAY_CFG):
        return "sway"
    return "none"


# ------------------------------------------------------------------ install / remove: gsettings systems
def _install_gnome(bin_path, alt, dry):
    used = _scan(GNOME_SCAN)
    used.update(_custom_used(GNOME_RELOC, GNOME_PREFIX.rstrip("/"), "khaled-ocr-"))
    paths = _read_paths()
    report = []
    active = active_keys()
    active_ids = {k[0] for k in active}
    if not dry:
        for kid, _n, _c, _k, _a, _w in active:
            p = GNOME_PREFIX + "khaled-ocr-" + kid + "/"
            if p not in paths:
                paths.append(p)
        # anything of ours that is no longer wanted is taken out of the session, not just left there
        for kid, _n, _c, _k, _a, _w in KEYS:
            if kid in active_ids:
                continue
            p = GNOME_PREFIX + "khaled-ocr-" + kid + "/"
            if p in paths:
                paths.remove(p)
            gs("reset-recursively", "%s:%s" % (GNOME_RELOC, p))
        ok, err = _write_paths(paths)
        if not ok:
            return {"system": "gnome", "ok": False, "error": "ما قدرتش أكتب قائمة الاختصارات: " + err, "keys": []}
    for kid, name, cmd, want, alt_key, _w in active:
        target = alt_key if alt else want
        note = ""
        n = norm(target)
        if n in used:
            if alt:
                note = "متعارض مع %s" % used[n]
            else:
                target, note = alt_key, "المطلوب %s مستخدم في %s، فاستخدمت البديل" % (want, used[n])
        p = "%s:%s%s/" % (GNOME_RELOC, GNOME_PREFIX, "khaled-ocr-" + kid)
        entry = {"id": kid, "command": cmd, "binding": target, "note": note}
        if not dry:
            ok1, e1 = gs_set(p, "name", name)
            ok2, e2 = gs_set(p, "command", "%s %s" % (bin_path, cmd))
            ok3, e3 = gs_set(p, "binding", target)
            got = (gs_get(p, "binding") or "").strip().strip("'")
            entry["ok"] = bool(ok1 and ok2 and ok3) and norm(got) == norm(target)
            if not entry["ok"]:
                entry["error"] = (e1 or e2 or e3 or ("قرأت %r" % got))[:160]
        report.append(entry)
    return {"system": "gnome", "ok": all(e.get("ok", True) for e in report), "keys": report,
            "skipped": [k[1] for k in skipped_keys()], "schema": GNOME_SCHEMA}


def _install_mate(bin_path, alt, dry):
    used = _scan(MATE_SCAN)
    used.update(_custom_used(MATE_SCHEMA, MATE_DIR, "ocr-"))
    report = []
    active = active_keys()
    active_ids = {k[0] for k in active}
    if not dry:
        for kid, _n, _c, _k, _a, _w in KEYS:
            if kid not in active_ids:
                gs("reset-recursively", "%s:%s/%s/" % (MATE_SCHEMA, MATE_DIR, kid))
    for kid, name, cmd, want, alt_key, _w in active:
        target = alt_key if alt else want
        note = ""
        n = norm(target)
        if n in used:
            if alt:
                note = "متعارض مع %s" % used[n]
            else:
                target, note = alt_key, "المطلوب %s مستخدم في %s، فاستخدمت البديل" % (want, used[n])
        p = "%s:%s/%s/" % (MATE_SCHEMA, MATE_DIR, kid)
        entry = {"id": kid, "command": cmd, "binding": target, "note": note}
        if not dry:
            ok1, e1 = gs_set(p, "name", name)
            ok2, e2 = gs_set(p, "action", "%s %s" % (bin_path, cmd))
            ok3, e3 = gs_set(p, "binding", target)
            got = (gs_get(p, "binding") or "").strip().strip("'")
            entry["ok"] = bool(ok1 and ok2 and ok3) and norm(got) == norm(target)
            if not entry["ok"]:
                entry["error"] = (e1 or e2 or e3 or ("قرأت %r" % got))[:160]
        report.append(entry)
    return {"system": "mate", "ok": all(e.get("ok", True) for e in report), "keys": report,
            "skipped": [k[1] for k in skipped_keys()], "schema": MATE_SCHEMA}


# ------------------------------------------------------------------ labwc / sway config blocks
def _labwc_key(accel, alt):
    m = re.findall(r"<(\w+)>", accel)
    key = re.sub(r"<[^>]+>", "", accel)
    order = {"Control": "C", "Alt": "A", "Shift": "S", "Super": "W"}
    mods = [order[x] for x in ("Control", "Shift", "Alt", "Super") if x in m]
    return "-".join(mods + [key])


def _sway_key(accel, alt):
    m = re.findall(r"<(\w+)>", accel)
    key = re.sub(r"<[^>]+>", "", accel)
    parts = [{"Control": "Ctrl", "Alt": "Alt", "Shift": "Shift", "Super": "Mod4"}.get(x, x)
             for x in ("Control", "Shift", "Alt", "Super") if x in m]
    return "+".join(parts + [key])


def _block(system, bin_path, alt):
    lines = ["<!-- %s -->" % MARK_B if system == "labwc" else "# %s" % MARK_B]
    for kid, name, cmd, want, alt_key, _w in active_keys():
        accel = alt_key if alt else want
        exe = "%s %s" % (bin_path, cmd)
        if system == "labwc":
            lines.append('  <keybind key="%s"><action name="Execute"><command>%s</command></action></keybind>'
                         % (_labwc_key(accel, alt), exe))
        else:
            lines.append("bindsym --to-code %s exec %s" % (_sway_key(accel, alt), exe))
    lines.append("<!-- %s -->" % MARK_E if system == "labwc" else "# %s" % MARK_E)
    return lines


def _strip_block(text, system):
    if system == "labwc":
        return re.sub(r"\n?[ \t]*<!-- %s -->.*?<!-- %s -->\n?" % (MARK_B, MARK_E), "\n", text, flags=re.S)
    return re.sub(r"\n?[ \t]*# %s\n.*?# %s\n?" % (MARK_B, MARK_E), "\n", text, flags=re.S)


def _install_config(system, bin_path, alt, dry):
    path = LABWC_CFG if system == "labwc" else SWAY_CFG
    try:
        text = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        text = None
    if text is None and system == "sway":
        return {"system": system, "ok": False, "keys": [],
                "error": "ملف إعدادات sway مش موجود: %s" % path}
    block = _block(system, bin_path, alt)
    if system == "labwc":
        base = text if text is not None else (
            '<?xml version="1.0"?>\n<labwc_config>\n  <keyboard>\n  </keyboard>\n</labwc_config>\n')
        base = _strip_block(base, "labwc")
        inner = "\n".join(block)
        if re.search(r"<keyboard\s*>", base):
            new = re.sub(r"(<keyboard\s*>)", lambda m: m.group(1) + "\n" + inner, base, count=1)
        elif re.search(r"</labwc_config>", base):
            new = re.sub(r"</labwc_config>",
                         lambda m: "  <keyboard>\n" + inner + "\n  </keyboard>\n</labwc_config>", base, count=1)
        else:
            return {"system": system, "ok": False, "keys": [], "error": "rc.xml مش مفهوم (مفيش labwc_config)"}
    else:
        new = _strip_block(text or "", "sway").rstrip("\n") + "\n" + "\n".join(block) + "\n"
    if dry:
        return {"system": system, "ok": True, "dry_run": True, "file": path,
                "keys": [{"id": k[0], "binding": _labwc_key(k[4] if alt else k[3], alt) if system == "labwc"
                          else _sway_key(k[4] if alt else k[3], alt)} for k in KEYS]}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if text is not None:
            shutil.copyfile(path, path + ".bak-khaled-ocr")
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)
    except Exception as e:
        return {"system": system, "ok": False, "keys": [], "error": str(e)}
    return {"system": system, "ok": True, "file": path, "reload": _reload_cmd(system),
            "keys": [{"id": k[0], "binding": (_labwc_key(k[4] if alt else k[3], alt) if system == "labwc"
                                               else _sway_key(k[4] if alt else k[3], alt))} for k in KEYS]}


def _reload_cmd(system):
    if system == "sway":
        return "swaymsg reload"
    if system == "labwc":
        return "labwc --reconfigure  (أو افتح القائمة واختار Reconfigure)"
    return ""


# ------------------------------------------------------------------ public
def install(bin_path=None, alt=False, env_hint="auto", dry=False):
    bin_path = bin_path or os.path.expanduser("~/.local/share/khaled-ocr/bin/khaled-ocr")
    system = keys_system(env_hint)
    if system == "gnome":
        r = _install_gnome(bin_path, alt, dry)
    elif system == "mate":
        r = _install_mate(bin_path, alt, dry)
    elif system in ("labwc", "sway"):
        r = _install_config(system, bin_path, alt, dry)
    else:
        r = {"system": "none", "ok": False, "keys": [],
             "error": "مفيش نظام اختصارات معروف في الجلسة دي (لا gsettings ولا labwc/sway)"}
    r["alt"] = alt
    return r


def remove(dry=False, env_hint="auto"):
    out = []
    if has_schema(GNOME_RELOC):
        paths = [p for p in _read_paths() if not p.startswith(GNOME_PREFIX + "khaled-ocr-")]
        if not dry:
            _write_paths(paths)
            for kid, _n, _c, _k, _a, _w in KEYS:
                gs("reset-recursively", "%s:%s%s/" % (GNOME_RELOC, GNOME_PREFIX, "khaled-ocr-" + kid))
        out.append({"system": "gnome", "ok": True})
    if has_schema(MATE_SCHEMA):
        if not dry:
            for kid, _n, _c, _k, _a, _w in KEYS:
                gs("reset-recursively", "%s:%s/%s/" % (MATE_SCHEMA, MATE_DIR, kid))
        out.append({"system": "mate", "ok": True})
    for system, path in (("labwc", LABWC_CFG), ("sway", SWAY_CFG)):
        try:
            text = open(path, encoding="utf-8").read()
        except Exception:
            continue
        if MARK_B not in text:
            continue
        if not dry:
            new = _strip_block(text, system)
            if not new.endswith("\n"):
                new += "\n"
            with open(path, "w", encoding="utf-8") as f:
                f.write(new)
        out.append({"system": system, "ok": True, "file": path, "reload": _reload_cmd(system)})
    return {"removed": out}


def status(env_hint="auto"):
    """What this session's keybinding system says right now. Follows the session, not which schema
    happens to be installed: on a machine that has both MATE and GNOME schemas, the one that matters
    is the one the desktop is running."""
    system = keys_system(env_hint)
    st = {"system": system, "keys": []}
    if system == "gnome" or (system not in ("mate", "labwc", "sway") and has_schema(GNOME_RELOC)):
        paths = _read_paths()
        for kid, name, cmd, want, alt, _w in active_keys():
            p = "%s:%s%s/" % (GNOME_RELOC, GNOME_PREFIX, "khaled-ocr-" + kid)
            b = (gs_get(p, "binding") or "").strip().strip("'")
            st["keys"].append({"id": kid, "binding": b, "installed": bool(b),
                               "in_array": (GNOME_PREFIX + "khaled-ocr-" + kid + "/") in paths})
        st["system_used"] = "gnome"
        st["ok"] = all(k["installed"] for k in st["keys"])
        return st
    if system == "mate" or (system == "none" and has_schema(MATE_SCHEMA)):
        for kid, name, cmd, want, alt, _w in active_keys():
            p = "%s:%s/%s/" % (MATE_SCHEMA, MATE_DIR, kid)
            b = (gs_get(p, "binding") or "").strip().strip("'")
            st["keys"].append({"id": kid, "binding": b, "installed": bool(b)})
        st["system_used"] = "mate"
        st["ok"] = all(k["installed"] for k in st["keys"])
        return st
    for name, path in (("labwc", LABWC_CFG), ("sway", SWAY_CFG)):
        try:
            text = open(path, encoding="utf-8").read()
        except Exception:
            continue
        st["system_used"] = name
        st["ok"] = MARK_B in text
        st["keys"] = [{"id": k[0], "installed": MARK_B in text} for k in KEYS]
        return st
    st["ok"] = False
    return st


def probe(bin_path=None):
    """Press the translate shortcut for real, but only where a key press can be injected:
    X11 with xdotool and the desktop's own keybinding daemon running. Wayland has no such tool a
    normal program may use. The shortcut is put back exactly as it was, even if this fails."""
    bin_path = bin_path or os.path.expanduser("~/.local/share/khaled-ocr/bin/khaled-ocr")
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ocr_env
        s = ocr_env.session()
    except Exception:
        s = {"type": "x11"}
    if s.get("type") != "x11" or not os.environ.get("DISPLAY"):
        return {"probed": False, "reason": "Wayland ما بيديش برنامج عادي طريقة يدوس اختصار. جرّب بنفسك."}
    if not _which("xdotool"):
        return {"probed": False, "reason": "مفيش أداة تدوس الاختصار في الجلسة دي. جرّب بنفسك."}
    st = status()
    key = next((k for k in st["keys"] if k["id"] == "ocr-translate" and k["binding"]), None)
    if not key:
        return {"probed": False, "reason": "اختصار الترجمة مش مسجل"}
    gnome = has_schema(GNOME_RELOC)
    p = ("%s:%s%s/" % (GNOME_RELOC, GNOME_PREFIX, "khaled-ocr-ocr-translate") if gnome
         else "%s:%s/ocr-translate/" % (MATE_SCHEMA, MATE_DIR))
    field = "command" if gnome else "action"
    flag = os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"),
                        "khaled-ocr", "probe.flag")
    try:
        os.makedirs(os.path.dirname(flag), exist_ok=True)
        os.unlink(flag)
    except OSError:
        pass
    ok = False
    try:
        gs_set(p, field, "touch %s" % flag)
        xk = (key["binding"].replace("<Control>", "ctrl+").replace("<Alt>", "alt+")
              .replace("<Shift>", "shift+").replace("<Super>", "super+"))
        time.sleep(1.2)
        _run(["xdotool", "key", "--clearmodifiers", xk], 10)
        time.sleep(1.5)
        ok = os.path.exists(flag)
    finally:
        gs_set(p, field, "%s translate-last" % bin_path)
        try:
            os.unlink(flag)
        except OSError:
            pass
    return {"probed": True, "ok": ok, "binding": key["binding"]}


def _main(argv):
    a = argv[1:]
    cmd = a[0] if a else "status"
    alt = "--alt-keys" in a or "--alt" in a
    dry = "--dry-run" in a
    env_hint = "auto"
    bin_path = None
    for i, x in enumerate(a):
        if x == "--env" and i + 1 < len(a):
            env_hint = a[i + 1]
        if x == "--bin" and i + 1 < len(a):
            bin_path = a[i + 1]
    if cmd == "install":
        r = install(bin_path, alt, env_hint, dry)
    elif cmd == "remove":
        r = remove(dry, env_hint)
    elif cmd == "status":
        r = status(env_hint)
    elif cmd == "probe":
        r = probe(bin_path)
    else:
        print("الأوامر: install | remove | status | probe   (--alt-keys --env gnome|mate|labwc|sway --bin PATH --dry-run)")
        return 2
    if "--json" in a:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return 0 if r.get("ok", True) else 1
    # human output
    if cmd == "install":
        if not r.get("ok"):
            print("فشل: " + r.get("error", "?"))
            return 1
        print("نظام الاختصارات: %s" % r["system"])
        for k in r["keys"]:
            line = "  %-14s %-22s %s" % (k.get("command", ""), k.get("binding", ""), k.get("note", ""))
            if k.get("error"):
                line += "  خطأ: " + k["error"]
            print(line)
        if r.get("file"):
            print("  كتبت في: %s" % r["file"])
        if r.get("reload"):
            print("  عشان يشتغل: %s" % r["reload"])
        return 0
    if cmd == "remove":
        print("اتشالت الاختصارات من: " + (", ".join(x["system"] for x in r["removed"]) or "مفيش حاجة كانت متسجلة"))
        for x in r["removed"]:
            if x.get("reload"):
                print("  %s: %s" % (x["file"], x["reload"]))
        return 0
    if cmd == "probe":
        print(r.get("reason") or ("الضغطة وصلت والاختصار شغال" if r.get("ok")
                                  else "الضغطة ما وصلتش (ده بيحصل لو سطح المكتب مش شغال في الجلسة دي). جرّب بنفسك."))
        return 0
    print("نظام الاختصارات: %s" % (r.get("system_used") or r.get("system")))
    for k in r["keys"]:
        print("  %-16s %s" % (k["id"], k.get("binding") or ("مسجل" if k.get("installed") else "مش مسجل")))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv))
