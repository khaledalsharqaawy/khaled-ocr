#!/usr/bin/env python3
"""A fake of the two D-Bus doors a Wayland screenshot goes through, for tests only.

  org.gnome.Shell / /org/gnome/Shell/Screenshot        (Screenshot, ScreenshotWindow)
  org.freedesktop.portal.Desktop / /org/freedesktop/portal/desktop
        org.freedesktop.portal.Screenshot  (Screenshot -> Request handle -> Response signal)
        org.freedesktop.DBus.Properties    (Get "AvailableTargets")

Environment:
  FAKE_PNG     the image handed back (required)
  FAKE_MODE    ok | deny_shell | deny_portal | deny_all | blank
               | refuse_silent (refuse interactive=false, allow interactive=true, like GNOME 49+)
               | cancel_portal (the user presses Escape)
  FAKE_TARGETS AvailableTargets bitmask (0 when unset: no window-only target)
  FAKE_LOG     file that gets one line per call
  FAKE_READY   file created once both names are owned
"""
import os, shutil, sys

import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib

PNG = os.environ["FAKE_PNG"]
MODE = os.environ.get("FAKE_MODE", "ok")
TARGETS = int(os.environ.get("FAKE_TARGETS", "0"))
LOG = os.environ.get("FAKE_LOG")
READY = os.environ.get("FAKE_READY")
SHELL_PATH = "/org/gnome/Shell/Screenshot"
PORTAL_PATH = "/org/freedesktop/portal/desktop"

SHELL_XML = """<node>
 <interface name="org.gnome.Shell.Screenshot">
  <method name="Screenshot">
   <arg type="b" direction="in"/><arg type="b" direction="in"/><arg type="s" direction="in"/>
   <arg type="b" direction="out"/><arg type="s" direction="out"/>
  </method>
  <method name="ScreenshotWindow">
   <arg type="b" direction="in"/><arg type="b" direction="in"/><arg type="b" direction="in"/>
   <arg type="s" direction="in"/><arg type="b" direction="out"/><arg type="s" direction="out"/>
  </method>
 </interface>
</node>"""

PORTAL_XML = """<node>
 <interface name="org.freedesktop.portal.Screenshot">
  <method name="Screenshot">
   <arg type="s" direction="in"/><arg type="a{sv}" direction="in"/><arg type="o" direction="out"/>
  </method>
 </interface>
 <interface name="org.freedesktop.DBus.Properties">
  <method name="Get">
   <arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/>
  </method>
 </interface>
</node>"""


def log(msg):
    if LOG:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(msg + "\n")


def give(dest):
    """Write the fake image where the caller asked for it."""
    d = os.path.dirname(dest)
    if d:
        os.makedirs(d, exist_ok=True)
    if MODE == "blank":
        from PIL import Image
        Image.new("RGB", (400, 300), "white").save(dest)      # flat colour: the program must reject this
    else:
        shutil.copyfile(PNG, dest)


def on_shell(conn, sender, path, iface, method, params, inv):
    log("shell:%s %s" % (method, params.unpack()))
    if MODE in ("deny_shell", "deny_all", "refuse_silent", "cancel_portal", "deny_portal", "slow_interactive"):
        # GNOME 49+ answers this to every program that is not the portal backend
        inv.return_dbus_error("org.freedesktop.DBus.Error.AccessDenied", "Screenshot is not allowed")
        return
    if method == "Screenshot":
        _c, _f, filename = params.unpack()
    else:
        _fr, _c, _f, filename = params.unpack()
    try:
        give(filename)
    except Exception as e:
        inv.return_value(GLib.Variant("(bs)", (False, "")))
        return
    inv.return_value(GLib.Variant("(bs)", (True, filename)))


def on_portal(conn, sender, path, iface, method, params, inv):
    if iface == "org.freedesktop.DBus.Properties":
        prop = params.unpack()[1]
        log("portal:Get %s" % prop)
        if prop == "AvailableTargets":
            inv.return_value(GLib.Variant("(v)", (GLib.Variant("u", TARGETS),)))
        else:
            inv.return_dbus_error("org.freedesktop.DBus.Error.UnknownProperty", prop)
        return
    parent, options = params.unpack()
    inter = options.get("interactive", False)
    inter = inter.get_boolean() if hasattr(inter, "get_boolean") else bool(inter)
    log("portal:Screenshot interactive=%s target=%s" % (inter, options.get("target")))
    if MODE == "refuse_silent" and not inter:
        # what GNOME 49+ does to a silent request from a normal program
        inv.return_value(GLib.Variant("(o)", ("/org/freedesktop/portal/desktop/request/x/y",)))
        GLib.timeout_add(40, lambda: (conn.emit_signal(sender, "/org/freedesktop/portal/desktop/request/x/y",
                                                       "org.freedesktop.portal.Request", "Response",
                                                       GLib.Variant("(ua{sv})", (2, {}))), False)[1])
        return
    if MODE == "slow_interactive" and not inter:
        # the silent request is refused, as GNOME 49+ does; the user then has to be asked
        inv.return_value(GLib.Variant("(o)", ("/org/freedesktop/portal/desktop/request/x/y",)))
        GLib.timeout_add(40, lambda: (conn.emit_signal(sender, "/org/freedesktop/portal/desktop/request/x/y",
                                                       "org.freedesktop.portal.Request", "Response",
                                                       GLib.Variant("(ua{sv})", (2, {}))), False)[1])
        return
    if MODE == "slow_interactive" and inter:
        # the permission window is open and the user has not answered yet
        token2 = options.get("handle_token", "t")
        token2 = token2.get_string() if hasattr(token2, "get_string") else str(token2)
        uniq2 = sender[1:].replace(".", "_") if sender else "0_0"
        handle2 = "/org/freedesktop/portal/desktop/request/%s/%s" % (uniq2, token2)
        inv.return_value(GLib.Variant("(o)", (handle2,)))

        def later():
            conn.emit_signal(sender, handle2, "org.freedesktop.portal.Request", "Response",
                             GLib.Variant("(ua{sv})", (0, {"uri": GLib.Variant("s", "file://" + os.path.abspath(PNG))})))
            return False
        GLib.timeout_add_seconds(25, later)
        return
    if MODE == "cancel_portal":
        inv.return_value(GLib.Variant("(o)", ("/org/freedesktop/portal/desktop/request/x/y",)))
        GLib.timeout_add(40, lambda: (conn.emit_signal(sender, "/org/freedesktop/portal/desktop/request/x/y",
                                                       "org.freedesktop.portal.Request", "Response",
                                                       GLib.Variant("(ua{sv})", (1, {}))), False)[1])
        return
    if MODE in ("deny_portal", "deny_all"):
        inv.return_value(GLib.Variant("(o)", ("/org/freedesktop/portal/desktop/request/x/y",)))
        GLib.timeout_add(50, lambda: (conn.emit_signal(sender, "/org/freedesktop/portal/desktop/request/x/y",
                                                       "org.freedesktop.portal.Request", "Response",
                                                       GLib.Variant("(ua{sv})", (2, {}))), False)[1])
        return
    token = options.get("handle_token", "t")
    token = token.get_string() if hasattr(token, "get_string") else str(token)
    uniq = sender[1:].replace(".", "_") if sender else "0_0"
    handle = "/org/freedesktop/portal/desktop/request/%s/%s" % (uniq, token)
    inv.return_value(GLib.Variant("(o)", (handle,)))

    def answer():
        uri = "file://" + os.path.abspath(PNG)
        conn.emit_signal(sender, handle, "org.freedesktop.portal.Request", "Response",
                         GLib.Variant("(ua{sv})", (0, {"uri": GLib.Variant("s", uri)})))
        return False
    GLib.timeout_add(60, answer)


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    sh = Gio.DBusNodeInfo.new_for_xml(SHELL_XML)
    po = Gio.DBusNodeInfo.new_for_xml(PORTAL_XML)
    bus.register_object(SHELL_PATH, sh.interfaces[0], on_shell, None, None)
    bus.register_object(PORTAL_PATH, po.interfaces[0], on_portal, None, None)
    bus.register_object(PORTAL_PATH, po.interfaces[1], on_portal, None, None)
    loop = GLib.MainLoop()

    def owned(conn, name):
        if name == "org.freedesktop.portal.Desktop" and READY:
            open(READY, "w").close()

    Gio.bus_own_name_on_connection(bus, "org.gnome.Shell", Gio.BusNameOwnerFlags.NONE, owned, None)
    Gio.bus_own_name_on_connection(bus, "org.freedesktop.portal.Desktop", Gio.BusNameOwnerFlags.NONE, owned, None)
    loop.run()


if __name__ == "__main__":
    main()
