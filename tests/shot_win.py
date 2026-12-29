import gi, sys
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk
w = Gtk.Window(title="test"); w.set_default_size(600, 300); w.move(40, 30)
b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10); b.set_border_width(20); w.add(b)
for t in sys.argv[1:]:
    l = Gtk.Label(); l.set_markup('<span font="20">%s</span>' % t); b.pack_start(l, False, False, 0)
w.connect("destroy", Gtk.main_quit); w.show_all(); Gtk.main()
