"""The shortcuts in every keybinding system, against a REAL gsettings binary and REAL compiled schemas.

GSettings is pointed at a schema directory this test builds (GSETTINGS_SCHEMA_DIR) and the keyfile backend,
so nothing here can touch the machine's own settings. Checks: registration, conflict fallback, --alt-keys,
re-install without duplicates, removal, MATE, and the labwc / sway config blocks (XML must stay valid).
"""
import json, os, shutil, subprocess, sys, tempfile, xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.path.join(HERE, "..", "payload")
KEYS_PY = os.path.join(PAYLOAD, "ocr_keys.py")
res = []


def ck(name, cond, extra=""):
    res.append(bool(cond))
    print(("OK   " if cond else "FAIL ") + name, extra)


GNOME_XML = """<?xml version="1.0" encoding="UTF-8"?>
<schemalist>
  <schema id="org.gnome.settings-daemon.plugins.media-keys" path="/org/gnome/settings-daemon/plugins/media-keys/">
    <key name="custom-keybindings" type="as"><default>[]</default></key>
    <key name="screensaver" type="s"><default>'&lt;Super&gt;l'</default></key>
  </schema>
  <schema id="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding">
    <key name="name" type="s"><default>''</default></key>
    <key name="command" type="s"><default>''</default></key>
    <key name="binding" type="s"><default>''</default></key>
  </schema>
  <schema id="org.gnome.desktop.wm.keybindings" path="/org/gnome/desktop/wm/keybindings/">
    <key name="switch-to-workspace-5" type="as"><default>['&lt;Control&gt;&lt;Alt&gt;5']</default></key>
    <key name="close" type="as"><default>['&lt;Super&gt;q']</default></key>
  </schema>
  <schema id="org.gnome.mutter.keybindings" path="/org/gnome/mutter/keybindings/">
    <key name="toggle-tiled-left" type="as"><default>['&lt;Super&gt;Left']</default></key>
  </schema>
  <schema id="org.gnome.shell.keybindings" path="/org/gnome/shell/keybindings/">
    <key name="show-screenshot-ui" type="as"><default>['Print']</default></key>
  </schema>
</schemalist>
"""

MATE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<schemalist>
  <schema id="org.mate.control-center.keybinding">
    <key name="name" type="s"><default>''</default></key>
    <key name="action" type="s"><default>''</default></key>
    <key name="binding" type="s"><default>''</default></key>
  </schema>
  <schema id="org.mate.Marco.global-keybindings" path="/org/mate/marco/global-keybindings/">
    <key name="run-command-terminal" type="s"><default>'&lt;Control&gt;&lt;Alt&gt;t'</default></key>
    <key name="panel-main-menu" type="s"><default>'&lt;Control&gt;&lt;Alt&gt;8'</default></key>
  </schema>
  <schema id="org.mate.Marco.window-keybindings" path="/org/mate/marco/window-keybindings/">
    <key name="activate-window-menu" type="s"><default>'&lt;Alt&gt;space'</default></key>
  </schema>
  <schema id="org.mate.SettingsDaemon.plugins.media-keys" path="/org/mate/settings-daemon/plugins/media-keys/">
    <key name="screensaver" type="s"><default>'&lt;Control&gt;&lt;Alt&gt;l'</default></key>
  </schema>
  <schema id="org.mate.interface" path="/org/mate/interface/">
    <key name="accessibility" type="b"><default>false</default></key>
  </schema>
</schemalist>
"""


def build_schemas(xml, name):
    d = tempfile.mkdtemp(prefix="ko-schema-%s-" % name)
    with open(os.path.join(d, "khaled-test.gschema.xml"), "w", encoding="utf-8") as f:
        f.write(xml)
    r = subprocess.run(["glib-compile-schemas", "--strict", d], capture_output=True, text=True)
    if r.returncode != 0:
        print("schema build failed:", r.stderr)
        sys.exit(2)
    return d


def env_for(schema_dir, desktop, session_type, home):
    e = dict(os.environ)
    e.update(GSETTINGS_SCHEMA_DIR=schema_dir, GSETTINGS_BACKEND="keyfile", XDG_CONFIG_HOME=home,
             XDG_CURRENT_DESKTOP=desktop, XDG_SESSION_TYPE=session_type, HOME=home)
    e.pop("WAYLAND_DISPLAY", None)
    if session_type == "x11":
        e["DISPLAY"] = ":99"
    else:
        e["WAYLAND_DISPLAY"] = "wayland-0"
    return e


def gs(env, *args):
    r = subprocess.run(["gsettings"] + list(args), capture_output=True, text=True, env=env)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def run_keys(env, *args):
    r = subprocess.run([sys.executable, KEYS_PY] + list(args), capture_output=True, text=True, env=env)
    try:
        return r.returncode, json.loads(r.stdout)
    except Exception:
        print("   keys.py output:", r.stdout[-600:], r.stderr[-600:])
        return r.returncode, {}


# ------------------------------------------------------------------ GNOME
sd = build_schemas(GNOME_XML, "gnome")
home = tempfile.mkdtemp(prefix="ko-home-")
env = env_for(sd, "ubuntu:GNOME", "wayland", home)
BIN = "/opt/khaled-ocr/bin/khaled-ocr"

# a user-set shortcut that clashes with Ctrl+Alt+7 (the screen shortcut)
gs(env, "set", "org.gnome.settings-daemon.plugins.media-keys", "screensaver", "<Control><Alt>7")

rc, out = run_keys(env, "install", "--bin", BIN, "--json")
ck("install returns ok", out.get("ok") is True and out.get("system") == "gnome", out.get("error"))
b = {k["id"]: k for k in out.get("keys", [])}
ck("only the shortcuts that are not duplicates are registered (6 on Wayland)",
   len(b) == 6 and "ocr-window" not in b and "ocr-desc-window" not in b, list(b))
ck("and it says which ones it left out", len(out.get("skipped", [])) == 2, out.get("skipped"))
ck("Ctrl+Alt+5 is left free (no window shortcut on Wayland)", "ocr-window" not in b)
ck("screen: Ctrl+Alt+7 is taken by the user's own binding -> Super+Alt",
   b.get("ocr-screen", {}).get("binding") == "<Super><Alt>7", b.get("ocr-screen"))
ck("translate keeps Ctrl+Alt+8", b.get("ocr-translate", {}).get("binding") == "<Control><Alt>8", b.get("ocr-translate"))
ck("Shift+5 is left free too", "ocr-desc-window" not in b)

rc, arr, _ = gs(env, "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings")
ck("the paths are in the gsettings array", arr.count("khaled-ocr-") == 6, arr[:120])
rc, cmd, _ = gs(env, "get",
                "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:"
                "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/khaled-ocr-ocr-screen/",
                "command")
ck("the command points at the program with its argument", BIN + " screen" in cmd, cmd)
rc, nm, _ = gs(env, "get",
               "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:"
               "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/khaled-ocr-ocr-screen/", "name")
ck("each shortcut has a readable name", "قارئ الصور" in nm, nm)

rc, st = run_keys(env, "status", "--json")
ck("status reads all of them back", st.get("ok") is True and sum(1 for k in st["keys"] if k["installed"]) == 6,
   [k for k in st.get("keys", []) if not k.get("installed")])

rc, out2 = run_keys(env, "install", "--bin", BIN, "--json")
rc, arr2, _ = gs(env, "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings")
ck("re-install does not duplicate the entries", arr2.count("khaled-ocr-") == 6, arr2.count("khaled-ocr-"))

# an older install left a window shortcut behind: the new install must clear it, not just ignore it
gs(env, "set", "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:"
   "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/khaled-ocr-ocr-window/",
   "binding", "<Control><Alt>5")
rc, arrx, _ = gs(env, "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings")
if "ocr-window" not in arrx:
    arrx = arrx.replace("]", ",'/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/khaled-ocr-ocr-window/']") \
        if arrx not in ("@as []", "[]") else "['/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/khaled-ocr-ocr-window/']"
    gs(env, "set", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings", arrx)
rc, out_old = run_keys(env, "install", "--bin", BIN, "--json")
rc, arr_after, _ = gs(env, "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings")
rc, bind_old, _ = gs(env, "get", "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:"
                     "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/khaled-ocr-ocr-window/",
                     "binding")
ck("a stale window shortcut from an older install is removed from the session",
   "ocr-window" not in arr_after and bind_old.strip() in ("''", ""), (arr_after[:80], bind_old))

rc, out3 = run_keys(env, "install", "--bin", BIN, "--alt-keys", "--json")
b3 = {k["id"]: k for k in out3.get("keys", [])}
ck("--alt-keys moves every shortcut to Super+Alt",
   all(v["binding"].startswith("<Super><Alt>") for v in b3.values()) and len(b3) == 6, [v["binding"] for v in b3.values()])

rc, rem = run_keys(env, "remove", "--json")
rc, arr3, _ = gs(env, "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings")
ck("remove takes our paths out of the array", "khaled-ocr" not in arr3, arr3)
rc, bind, _ = gs(env, "get",
                 "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:"
                 "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/khaled-ocr-ocr-screen/", "binding")
ck("remove resets the shortcut itself", bind.strip() in ("''", ""), bind)
rc, st2 = run_keys(env, "status", "--json")
ck("status after remove says nothing is registered", not st2.get("ok"), st2.get("keys"))

# ------------------------------------------------------------------ MATE
sd2 = build_schemas(MATE_XML, "mate")
home2 = tempfile.mkdtemp(prefix="ko-home2-")
env2 = env_for(sd2, "MATE", "x11", home2)
rc, out = run_keys(env2, "install", "--bin", BIN, "--json")
ck("MATE: install ok", out.get("ok") is True and out.get("system") == "mate", out.get("error"))
b = {k["id"]: k for k in out.get("keys", [])}
ck("MATE: registered", len(b) == 8)
ck("MATE: Ctrl+Alt+8 taken by panel-main-menu -> Super+Alt",
   b.get("ocr-translate", {}).get("binding") == "<Super><Alt>8", b.get("ocr-translate"))
ck("MATE: window keeps Ctrl+Alt+5", b.get("ocr-window", {}).get("binding") == "<Control><Alt>5", b.get("ocr-window"))
rc, act, _ = gs(env2, "get", "org.mate.control-center.keybinding:/org/mate/desktop/keybindings/ocr-window/", "action")
ck("MATE: action points at the program", BIN + " window" in act, act)
rc, st = run_keys(env2, "status", "--json")
ck("MATE: status sees all of them", st.get("ok") is True and st.get("system_used") == "mate", st.get("system_used"))
run_keys(env2, "remove", "--json")
rc, bind, _ = gs(env2, "get", "org.mate.control-center.keybinding:/org/mate/desktop/keybindings/ocr-window/", "binding")
ck("MATE: remove clears the shortcut", bind.strip() in ("''", ""), bind)

# ------------------------------------------------------------------ labwc rc.xml
lw = tempfile.mkdtemp(prefix="ko-labwc-")
os.makedirs(os.path.join(lw, ".config/labwc"))
open(os.path.join(lw, ".config/labwc/rc.xml"), "w").write(
    '<?xml version="1.0"?>\n<labwc_config>\n  <core><gap>4</gap></core>\n'
    '  <keyboard>\n    <keybind key="W-Return"><action name="Execute"><command>foot</command></action></keybind>\n'
    '  </keyboard>\n</labwc_config>\n')
env3 = env_for(sd, "labwc", "wayland", lw)
rc, out = run_keys(env3, "install", "--bin", BIN, "--env", "labwc", "--json")
ck("labwc: install ok", out.get("ok") is True, out.get("error"))
txt = open(os.path.join(lw, ".config/labwc/rc.xml")).read()
ck("labwc: C-A-5 written for the window shortcut", 'key="C-A-5"' in txt, [l for l in txt.splitlines() if "C-A" in l][:2])
ck("labwc: Ctrl+Alt+Shift keeps all three modifiers", 'key="C-S-A-5"' in txt, [l for l in txt.splitlines() if "C-S-A" in l][:1])
tree_ok = True
try:
    ET.fromstring(txt)
except Exception as e:
    tree_ok = False
    print("   xml error:", e)
ck("labwc: rc.xml is still valid XML", tree_ok)
ck("labwc: the user's own keybind survives", "foot" in txt)
ck("labwc: a backup was kept", os.path.exists(os.path.join(lw, ".config/labwc/rc.xml.bak-khaled-ocr")))
rc, out = run_keys(env3, "install", "--bin", BIN, "--env", "labwc", "--alt-keys", "--json")
txt_alt = open(os.path.join(lw, ".config/labwc/rc.xml")).read()
ck("labwc: --alt-keys uses the W- modifier for Super", 'key="A-W-5"' in txt_alt, [l for l in txt_alt.splitlines() if "A-W" in l][:1])
ck("labwc: --alt-keys does not leave the old block behind", txt_alt.count("khaled-ocr begin") == 1, txt_alt.count("khaled-ocr begin"))
run_keys(env3, "remove", "--json")
txt2 = open(os.path.join(lw, ".config/labwc/rc.xml")).read()
ck("labwc: remove strips our block only", "khaled-ocr" not in txt2 and "foot" in txt2, txt2.count("\n"))
try:
    ET.fromstring(txt2)
    ok = True
except Exception:
    ok = False
ck("labwc: still valid XML after removal", ok)

# ------------------------------------------------------------------ sway config
sw = tempfile.mkdtemp(prefix="ko-sway-")
os.makedirs(os.path.join(sw, ".config/sway"))
open(os.path.join(sw, ".config/sway/config"), "w").write("set $mod Mod4\nbindsym $mod+Return exec foot\n")
env4 = env_for(sd, "sway", "wayland", sw)
rc, out = run_keys(env4, "install", "--bin", BIN, "--env", "sway", "--json")
ck("sway: install ok", out.get("ok") is True, out.get("error"))
txt = open(os.path.join(sw, ".config/sway/config")).read()
ck("sway: bindsym written with Mod4 for Super", "bindsym --to-code Ctrl+Alt+5 exec" in txt, txt.splitlines()[-3:])
ck("sway: the user's own binding survives", "foot" in txt)
run_keys(env4, "remove", "--json")
txt2 = open(os.path.join(sw, ".config/sway/config")).read()
ck("sway: remove strips our block only", "khaled-ocr" not in txt2 and "foot" in txt2, txt2.splitlines())

print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
