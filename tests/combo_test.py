import os, sys, tempfile
T = tempfile.mkdtemp(); os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O, ocr_gui
from gi.repository import GLib, Gtk
w = ocr_gui.Win("x", path="/downloads/ocr/ocr_window.png", kind="image")
print("combo name:", w.vc.get_accessible().get_name(), "| default:", w.vc.get_active_id())
w.vc.set_active_id("ai"); print("saved:", O.load_conf().get("voice"), "| status:", w.status.get_text())
O.save_key("AIza" + "K" * 35); w.vc.set_active_id("local"); w.vc.set_active_id("ai"); print("status with key:", w.status.get_text())
print("saved:", O.load_conf().get("voice"))
