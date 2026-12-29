import os, sys, json, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import gi
gi.require_version("Gtk", "3.0"); gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib
import ocr_gui as G
def pump(n):
    t = time.time()
    while time.time() - t < n:
        while Gtk.events_pending(): Gtk.main_iteration()
        time.sleep(0.02)
def nm(f):
    x = f
    while x is not None and not x.get_accessible().get_name(): x = x.get_parent()
    return (x or f).get_accessible().get_name()
out = {}
for label, kw in (("ocr", dict(path="/tmp/cap_win.png")), ("describe", dict(path="/tmp/cap_win.png", kind="image", lang="ar"))):
    w = G.Win("مرحبا بكم في مصر\nHello world", **kw); w.present(); pump(0.6)
    names = [nm(w.get_focus())]
    for _ in range(12):
        w.child_focus(Gtk.DirectionType.TAB_FORWARD); pump(0.05)
        n = nm(w.get_focus())
        if n == names[0]: break
        names.append(n)
    out[label] = names
    if label == "ocr":
        gw = w.get_window(); Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height()).savev("/tmp/ocr_win.png", "png", [], [])
    w.destroy(); pump(0.1)
print(json.dumps(out, ensure_ascii=False, indent=1))
