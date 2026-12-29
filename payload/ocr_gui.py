#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Result window: read-only text view (arrow keys), plus buttons. Every control has an Arabic+English accessible name."""
import os, sys, threading
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import Gtk, Gdk, GLib, Gio
import ocr_core as O


def name(w, label):
    w.get_accessible().set_name(label)
    return w


def tview(label):
    tv = Gtk.TextView()
    tv.set_editable(False)
    tv.set_cursor_visible(True)
    tv.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
    tv.set_accepts_tab(False)
    name(tv, label)
    sw = Gtk.ScrolledWindow()
    sw.set_min_content_height(200)
    sw.set_shadow_type(Gtk.ShadowType.IN)
    sw.add(tv)
    return tv, sw


from gi.repository import GObject


class QView(Gtk.TextView):
    """Question box: Enter sends at once; Shift+Enter or Ctrl+Enter makes a new line; Tab leaves the box."""
    __gsignals__ = {"activate": (GObject.SignalFlags.RUN_LAST, None, ())}

    def __init__(self):
        super().__init__()
        self.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.set_accepts_tab(False)
        self.connect("key-press-event", self._key)

    def _key(self, w, ev):
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            if ev.state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK):
                self.get_buffer().insert_at_cursor("\n")
            else:
                self.emit("activate")
            return True
        return False

    def get_text(self):
        b = self.get_buffer()
        return b.get_text(b.get_start_iter(), b.get_end_iter(), False)

    def set_text(self, t):
        self.get_buffer().set_text(t)


class Win(Gtk.Window):
    def __init__(self, text, app=None, path=None, kind=None, lang="ar"):
        super().__init__(title=("وصف الصورة - Image description" if kind else "نتيجة قراءة الصورة - OCR result"))
        self.path, self.kind, self.lang = path, kind, lang
        self.set_default_size(820, 860)
        self.text = text
        self.trans = ""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.set_border_width(10)
        self.add(box)
        self.tv, sw = tview("النص المقروء من الصورة، Text read from the image")
        self.tv.get_buffer().set_text(text)
        if kind:
            name(self.tv, "وصف الصورة، Image description")
        box.pack_start(Gtk.Label(label=("الوصف - Description" if kind else "النص المقروء - Text"), xalign=0), False, False, 0)
        box.pack_start(sw, True, True, 0)
        row = Gtk.Box(spacing=6)
        extra = ()
        if not kind and path:
            extra = (("قراءة أدق بالإنترنت - Online OCR", "اقرا بدقة أكبر عن طريق الإنترنت، Read again online with higher accuracy", self.online_ocr),)
        if kind:
            other = "en" if lang == "ar" else "ar"
            extra = (("وصف بالإنجليزي - English" if other == "en" else "وصف بالعربي - Arabic",
                      "اوصف تاني بالإنجليزي، Describe again in English" if other == "en" else "اوصف تاني بالعربي، Describe again in Arabic",
                      lambda *_: self.redescribe(other)),)
        self.local_paused = False
        for label, acc, fn in extra + (("انطق من الأول - Read again", "انطق من الأول، Read again", self.say),
                               ("إيقاف مؤقت وكمّل - Pause/Resume (Ctrl+P)", "إيقاف مؤقت أو كمّل النطق، Pause or resume speech", self.pause),
                               ("إيقاف النطق - Stop (Ctrl+S)", "إيقاف النطق، Stop speaking", self.stop),
                               ("ترجم النص - Translate", "ترجم النص بمترجم خالد، Translate the text", self.translate),
                               ("انسخ - Copy", "انسخ النص، Copy text", self.copy),
                               ("إغلاق - Close", "إغلاق، Close", lambda *_: self.close())):
            b = name(Gtk.Button(label=label), acc)
            b.connect("clicked", fn)
            row.pack_start(b, False, False, 0)
        box.pack_start(row, False, False, 0)
        self.qa = None
        self.ask_mode = (kind == "ask")
        if path:
            box.pack_start(Gtk.Label(label="اسأل عن الصورة - Ask about the image (Enter للإرسال، Shift+Enter سطر جديد)", xalign=0), False, False, 0)
            qrow = Gtk.Box(spacing=6)
            self.q = name(QView(), "اكتب سؤالك عن الصورة ثم Enter للإرسال، وShift+Enter لسطر جديد، Type your question, Enter to send, Shift+Enter for a new line")
            qsw = Gtk.ScrolledWindow()
            qsw.set_min_content_height(70)
            qsw.set_shadow_type(Gtk.ShadowType.IN)
            qsw.add(self.q)
            self.q.connect("activate", self.ask)
            self.askb = name(Gtk.Button(label="اسأل - Ask"), "ارسل السؤال، Send the question")
            self.askb.connect("clicked", self.ask)
            qrow.pack_start(qsw, True, True, 0)
            qrow.pack_start(self.askb, False, False, 0)
            box.pack_start(qrow, False, False, 0)
            self.tv3, sw3 = tview("الأسئلة والأجوبة، Questions and answers")
            sw3.set_min_content_height(260)
            box.pack_start(Gtk.Label(label="الأسئلة والأجوبة - Questions and answers", xalign=0), False, False, 0)
            box.pack_start(sw3, True, True, 0)
        self.tv2, sw2 = tview("الترجمة، Translation")
        box.pack_start(Gtk.Label(label="الترجمة - Translation", xalign=0), False, False, 0)
        box.pack_start(sw2, True, True, 0)
        vrow = Gtk.Box(spacing=6)
        vrow.pack_start(Gtk.Label(label="الصوت (Ctrl+Shift+V يبدّل) - Voice:", xalign=0), False, False, 0)
        self.vc = name(Gtk.ComboBoxText(), "اختيار الصوت: عادي أو ذكاء اصطناعي، Voice choice: local or AI")
        self.vc.append("local", "عادي محلي - Local (Auto TTS)")
        self.vc.append("ai", "ذكاء اصطناعي - AI voice (Gemini)")
        self.vc.set_active_id(O.load_conf().get("voice") if O.load_conf().get("voice") in ("ai", "local") else "local")
        self.vc.connect("changed", self.voice_changed)
        vrow.pack_start(self.vc, False, False, 0)
        box.pack_start(vrow, False, False, 0)
        self.status = name(Gtk.Label(label="", xalign=0), "الحالة، Status")
        box.pack_start(self.status, False, False, 0)
        self.connect("key-press-event", self.on_key)
        self.connect("delete-event", lambda *_: (O.cancel_all(), False)[1])   # closing the window always silences the voice
        self.connect("destroy", lambda *_: (O.cancel_all(), Gtk.main_quit()))
        self.show_all()
        if self.ask_mode:
            self.set_title("اسأل عن آخر صورة - Ask about the last image")
            self.status.set_text("دي آخر صورة اتقريت. اكتب سؤالك ودوس Enter، أو استخدم نفس الشباك لسؤال تاني.")
            self.q.grab_focus()
            O.speak("دي آخر صورة. اكتب سؤالك عن الصورة ودوس Enter، وأنا أقرا الإجابة.", False)
        else:
            self.tv.grab_focus()
        self._note_seen = os.path.getmtime(O.VOICE_NOTE) if os.path.exists(O.VOICE_NOTE) else 0
        GLib.timeout_add(1500, self.poll_note)

    def poll_note(self):
        """If the AI voice fell back to the local one (quota, slow, no player), say why in the status line."""
        try:
            m = os.path.getmtime(O.VOICE_NOTE)
            if m > self._note_seen:
                self._note_seen = m
                self.status.set_text(open(O.VOICE_NOTE, encoding="utf-8").read().strip())
        except OSError:
            pass
        return True

    def cycle_voice(self):
        new, msg = O.toggle_voice()
        self.vc.handler_block_by_func(self.voice_changed)
        self.vc.set_active_id(new)
        self.vc.handler_unblock_by_func(self.voice_changed)
        self.status.set_text(msg)
        O.begin_op(); O.stop_speech(); O.speak(msg)

    def voice_changed(self, *_):
        v = self.vc.get_active_id()
        c = O.load_conf(); c["voice"] = v; O.save_conf(c)
        if v == "ai" and not O.gemini_key():
            self.status.set_text("الصوت الذكي محتاج مفتاح جوجل: khaled-ocr set-key. هيفضل الصوت العادي لحد ما تضيفه.")
        else:
            self.status.set_text("الصوت: " + ("ذكاء اصطناعي. Voice: AI." if v == "ai" else "عادي. Voice: local."))

    def ask(self, *_):
        q = self.q.get_text().strip()
        if not q:
            self.status.set_text("اكتب سؤالك الأول. Type a question first.")
            O.speak("اكتب سؤالك الأول")
            return
        if self.qa is None:
            try:
                self.qa = O.QA(self.path, self.text if self.kind else "")
            except Exception as e:
                self.status.set_text("ما قدرتش أجهز الصورة: %s" % e)
                return
        self.q.set_text("")
        self.askb.set_sensitive(False)
        self.status.set_text("جاري الإجابة... Answering...")
        O.begin_op()
        O.stop_speech()
        O.speak("جاري الإجابة" if O.AR_RE.search(q) else "Answering")

        def work():
            try:
                hb = O.Heartbeat("لسه بجاوب، استنى شوية")
                sp = O.StreamSpeaker(on_first=hb.ev.set) if O.StreamSpeaker.wanted() else None
                try:
                    with hb:
                        a = self.qa.ask(q, on_text=sp.on_text if sp else None)
                finally:
                    if sp:
                        sp.finish()
                self.spoken = bool(sp and sp.spoke)
                GLib.idle_add(self.done_ask, q, a, None)
            except Exception as e:
                GLib.idle_add(self.done_ask, q, "", e)
        threading.Thread(target=work, daemon=True).start()

    def done_ask(self, q, a, err):
        self.askb.set_sensitive(True)
        buf = self.tv3.get_buffer()
        if err:
            msg = O.scrub(err) if isinstance(err, O.OcrError) else "فشلت الإجابة"
            self.status.set_text(msg)
            buf.insert(buf.get_end_iter(), ("\n" if buf.get_char_count() else "") + "السؤال: %s\nخطأ: %s\n" % (q, msg))
            self.q.set_text(q)
            O.stop_speech()
            O.speak(msg)
            self.q.grab_focus()
            return
        start = buf.get_char_count()
        buf.insert(buf.get_end_iter(), ("\n" if start else "") + "السؤال: %s\nالجواب: %s\n" % (q, a))
        it = buf.get_iter_at_offset(start + (1 if start else 0))
        self.tv3.get_buffer().place_cursor(it)
        self.status.set_text("تم. وتقدر تسأل سؤال تاني. Done, you can ask another question.")
        if not getattr(self, "spoken", False):
            O.stop_speech()
            O.speak(a, ai=True)
        self.spoken = False
        self.q.grab_focus()

    def online_ocr(self, *_):
        self.status.set_text("جاري القراءة بالإنترنت... Reading online...")
        O.begin_op()
        O.stop_speech()

        def work():
            try:
                with O.Heartbeat("لسه بقرا، استنى شوية"):
                    t = O.ocr_online(self.path)
                if not t:
                    raise O.OcrError("ما لقيتش نص")
                O.save_last(t)
                GLib.idle_add(self.done_desc, t, self.lang, None)
            except Exception as e:
                GLib.idle_add(self.done_desc, "", self.lang, e)
        threading.Thread(target=work, daemon=True).start()

    def redescribe(self, lang):
        self.status.set_text("جاري الوصف... Describing...")
        O.begin_op()
        O.stop_speech()

        def work():
            try:
                with O.Heartbeat("لسه بوصف، استنى شوية"):
                    t = O.describe_image(self.path, lang, self.kind)
                O.save_last(t)
                GLib.idle_add(self.done_desc, t, lang, None)
            except Exception as e:
                GLib.idle_add(self.done_desc, "", lang, e)
        threading.Thread(target=work, daemon=True).start()

    def done_desc(self, t, lang, err):
        if err:
            msg = O.scrub(err) if isinstance(err, O.OcrError) else "فشل الوصف"
            self.status.set_text(msg)
            self.text = msg
            self.tv.get_buffer().set_text(msg)
            O.speak(msg)
            return
        self.text, self.lang = t, lang
        self.tv.get_buffer().set_text(t)
        self.status.set_text("تم. Done.")
        O.speak(t, ai=True)

    def stop(self, *_):
        self.local_paused = False
        O.stop_speech()
        self.status.set_text("وقفت النطق. Stopped.")

    def pause(self, *_):
        r = O.pause_toggle()                       # AI voice: pauses/resumes exactly where it is
        if r == "paused":
            self.status.set_text("إيقاف مؤقت. اضغط Ctrl+P تاني يكمّل. Paused.")
        elif r == "resumed":
            self.status.set_text("كمّلت. Resumed.")
        elif self.local_paused:                    # local voice cannot resume mid-sentence: continues from the caret line
            self.local_paused = False
            O.begin_op()
            tv = self.tv
            b = tv.get_buffer()
            it = b.get_iter_at_mark(b.get_insert())
            it.set_line_offset(0)
            O.speak(b.get_text(it, b.get_end_iter(), False), ai=True)
            self.status.set_text("كمّلت من السطر اللي عليه المؤشر. Resumed from the caret line.")
        else:
            O.stop_speech()
            self.local_paused = True
            self.status.set_text("إيقاف مؤقت. اضغط Ctrl+P تاني يكمّل من السطر اللي عليه المؤشر. Paused.")

    def on_key(self, w, ev):
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        if ev.keyval == Gdk.KEY_Escape:
            O.cancel_all()
            self.close()
            return True
        if ctrl and (ev.state & Gdk.ModifierType.SHIFT_MASK) and ev.keyval in (Gdk.KEY_v, Gdk.KEY_V):
            self.cycle_voice(); return True
        if ctrl and (ev.state & Gdk.ModifierType.SHIFT_MASK) and ev.keyval in (Gdk.KEY_r, Gdk.KEY_R):
            mode, msg = O.toggle_read()
            self.status.set_text(msg)
            O.speak(msg)
            return True
        if ctrl and ev.keyval in (Gdk.KEY_p, Gdk.KEY_P):
            self.pause(); return True
        if ctrl and ev.keyval in (Gdk.KEY_s, Gdk.KEY_S):
            self.stop(); return True
        f = self.get_focus()
        if ev.keyval == Gdk.KEY_space and isinstance(f, Gtk.TextView) and not f.get_editable():
            self.pause(); return True            # Space in a result text = pause/resume
        return False

    def say(self, *_):
        self.local_paused = False
        O.begin_op()
        O.stop_speech()
        O.speak(self.text, ai=True)

    def copy(self, *_):
        ok = O._env.clipboard_set_text(self.text)
        self.status.set_text("اتنسخ. Copied." if ok else "ما قدرتش أنسخ. Could not copy.")

    def translate(self, *_):
        self.status.set_text("جاري الترجمة... Translating...")

        def work():
            try:
                res, dst = O.translate_text(self.text.split("\n\nمعلومات تقنية:")[0])
                GLib.idle_add(self.done_tr, res, dst, None)
            except Exception as e:
                GLib.idle_add(self.done_tr, "", "", e)
        threading.Thread(target=work, daemon=True).start()

    def done_tr(self, res, dst, err):
        if err:
            msg = O.scrub(err) if isinstance(err, O.OcrError) else "فشلت الترجمة. اتأكد من الإنترنت."
            self.status.set_text(msg)
            O.speak(msg)
            return
        self.tv2.get_buffer().set_text(res)
        self.status.set_text("تمت الترجمة. Done. وبتقدر تسمعها تاني بـ Alt+Ctrl+4 من مترجم خالد.")
        O.stop_speech()
        try:
            sys.path.insert(0, O.TR_HOME)
            import td_core as T
            T.speak(res, dst)
        except Exception:
            O.speak(res)


def show(text, path=None, kind=None, lang="ar"):
    Win(text, path=path, kind=kind, lang=lang)
    Gtk.main()


def smoke():
    import json
    w = Win("test نص تجريبي")
    GLib.timeout_add(300, Gtk.main_quit)
    Gtk.main()
    print(json.dumps({"ok": True, "title": w.get_title()}))


if __name__ == "__main__":
    if "--smoke" in sys.argv:
        smoke()
    else:
        show(sys.stdin.read())
