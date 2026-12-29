"""شاشة الإعدادات: المزود والمفتاح والموديل ولغة القراءة وطريقة القراءة، مع تجربة المفتاح.

كل عنصر ليه اسم مقروء لأوركا، والتنقل بالـTab بالترتيب من فوق لتحت، وكل نتيجة بتتنطق.
بتستخدم نفس ملف الإعدادات ونفس منطق المفاتيح اللي في ocr_core، مش مسار جديد.
"""
import os
import threading

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, GLib

import ocr_core as O

PROVIDER_ROWS = [
    ("gemini", "جوجل Gemini"),
    ("openai", "OpenAI"),
    ("openrouter", "OpenRouter"),
    ("groq", "Groq"),
    ("ollama", "Ollama على الجهاز"),
    ("custom", "مزود آخر متوافق مع OpenAI"),
]


def _label(text, widget=None, mnemonic=None):
    lab = Gtk.Label(xalign=0.0)
    if mnemonic:
        lab.set_markup("<u>%s</u>%s" % (mnemonic, text))
        lab.set_use_underline(True)
    else:
        lab.set_text(text)
    if widget is not None:
        lab.set_mnemonic_widget(widget)
        if mnemonic:
            try:
                widget.set_use_underline(True)
            except Exception:
                pass
    return lab


def _acc(widget, name, desc=""):
    """The name and description Orca reads for this control."""
    try:
        a = widget.get_accessible()
        a.set_name(name)
        if desc:
            a.set_description(desc)
    except Exception:
        pass
    return widget


def _tiny_png():
    """A small white picture, so the test sends exactly what a real reading sends."""
    from PIL import Image
    import io, base64
    im = Image.new("RGB", (160, 60), "white")
    b = io.BytesIO()
    im.save(b, "PNG")
    return base64.b64encode(b.getvalue()).decode()


class Settings(Gtk.Window):
    def __init__(self):
        super().__init__(title="إعدادات قارئ الصور - khaled-ocr settings")
        self.set_default_size(760, 620)
        self.set_border_width(12)
        self.busy = False
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.add(self.box)
        head = Gtk.Label(xalign=0.0)
        head.set_markup("<b>الإعدادات - Settings</b>")
        self.box.pack_start(head, False, False, 0)

        grid = Gtk.Grid(column_spacing=12, row_spacing=8)
        self.box.pack_start(grid, False, False, 0)
        r = 0

        # --- provider
        self.prov = Gtk.ComboBoxText()
        for key, label in PROVIDER_ROWS:
            self.prov.append(key, label)
        cur = O.provider_name()
        self.prov.set_active_id(cur if cur in [k for k, _ in PROVIDER_ROWS] else "custom")
        self.prov.set_tooltip_text("المزود الذي يقرأ الصور ويكتب الوصف")
        _acc(self.prov, "المزود", "اختر مزود القراءة الذكية، جوجل Gemini هو الافتراضي")
        lab = _label("المزود", self.prov, "م")
        grid.attach(lab, 0, r, 1, 1)
        grid.attach(self.prov, 1, r, 2, 1)
        r += 1

        # --- base url
        self.base = Gtk.Entry()
        self.base.set_text(O.load_conf().get("provider_base") or O.provider_base())
        self.base.set_hexpand(True)
        self.base.set_tooltip_text("عنوان الخدمة، مثل https://api.openai.com/v1")
        _acc(self.base, "عنوان الخدمة", "عنوان المزود، لازم لأي مزود غير معروف")
        grid.attach(_label("عنوان الخدمة (Base URL)", self.base, "ع"), 0, r, 1, 1)
        grid.attach(self.base, 1, r, 2, 1)
        r += 1

        # --- model
        self.model = Gtk.Entry()
        self.model.set_text(O.load_conf().get("provider_model") or "")
        self.model.set_placeholder_text("اتركه فاضي لاستخدام موديلات المزود الافتراضية: " +
                                        "، ".join(O.provider_models()[:2]))
        self.model.set_hexpand(True)
        _acc(self.model, "الموديل", "اسم الموديل، ولو فاضي يستخدم الافتراضي للمزود")
        grid.attach(_label("الموديل", self.model, "د"), 0, r, 1, 1)
        grid.attach(self.model, 1, r, 2, 1)
        r += 1

        # --- key (never shown on screen, never read aloud)
        self.key = Gtk.Entry()
        self.key.set_visibility(False)
        self.key.set_input_purpose(Gtk.InputPurpose.PASSWORD)
        self.key.set_hexpand(True)
        _acc(self.key, "المفتاح", "مفتاح المزود، مخفي وما بيتقريش على الشاشة، اكتبه مرة واحدة واضغط حفظ")
        grid.attach(_label("المفتاح (مخفي)", self.key, "ف"), 0, r, 1, 1)
        grid.attach(self.key, 1, r, 2, 1)
        r += 1
        self.keynote = Gtk.Label(xalign=0.0)
        self.keynote.set_line_wrap(True)
        _acc(self.keynote, "حالة المفتاح", "يوضح إن كان في مفتاح محفوظ للمزود الحالي")
        grid.attach(self.keynote, 1, r, 2, 1)
        r += 1

        # --- output language
        self.out = Gtk.ComboBoxText()
        self.out.append("ar", "عربي دايمًا (أي محتوى أجنبي يترجم)")
        self.out.append("same", "زي ما هو (من غير ترجمة)")
        self.out.set_active_id(O.read_out())
        _acc(self.out, "لغة القراءة", "عربي دايمًا أو النص زي ما هو")
        grid.attach(_label("لغة القراءة", self.out, "ل"), 0, r, 1, 1)
        grid.attach(self.out, 1, r, 2, 1)
        r += 1

        # --- read mode
        self.mode = Gtk.ComboBoxText()
        self.mode.append("smart", "ذكية (بالمزود والمفتاح)")
        self.mode.append("local", "محلية (على الجهاز، بدون إنترنت)")
        self.mode.set_active_id(O.read_mode())
        _acc(self.mode, "طريقة القراءة", "ذكية أو محلية")
        grid.attach(_label("طريقة القراءة", self.mode, "ق"), 0, r, 1, 1)
        grid.attach(self.mode, 1, r, 2, 1)
        r += 1

        # --- buttons
        row = Gtk.Box(spacing=8)
        self.btest = Gtk.Button(label="تجربة المفتاح - Test")
        self.btest.set_tooltip_text("يبعت طلب صغير ويتأكد إن المفتاح والموديل شغالين")
        _acc(self.btest, "تجربة المفتاح", "يبعت طلب صغير ويقول النتيجة")
        self.btest.connect("clicked", self.on_test)
        self.bsave = Gtk.Button(label="حفظ - Save")
        self.bsave.set_tooltip_text("يحفظ كل اللي في الشاشة")
        _acc(self.bsave, "حفظ", "يحفظ الإعدادات والمفتاح")
        self.bsave.connect("clicked", self.on_save)
        self.bclose = Gtk.Button(label="إغلاق - Close")
        _acc(self.bclose, "إغلاق", "يقفل شاشة الإعدادات")
        self.bclose.connect("clicked", lambda *_: self.close())
        for b in (self.btest, self.bsave, self.bclose):
            row.pack_start(b, False, False, 0)
        self.box.pack_start(row, False, False, 0)

        self.status = Gtk.Label(xalign=0.0)
        self.status.set_line_wrap(True)
        self.status.set_selectable(True)
        _acc(self.status, "الحالة", "نتيجة الحفظ أو التجربة")
        self.box.pack_start(self.status, False, False, 0)

        # Tab order: provider, base, model, key, language, mode, test, save, close
        self.set_focus_chain([self.prov, self.base, self.model, self.key, self.out, self.mode,
                              self.btest, self.bsave, self.bclose])
        self.prov.connect("changed", lambda *_: self.refresh_keynote())
        self.connect("key-press-event", self.on_key)
        self.connect("destroy", lambda *_: Gtk.main_quit())
        self.show_all()
        self.prov.grab_focus()
        self.refresh_keynote()
        GLib.timeout_add(400, self.greet)

    # ---------------- helpers
    def greet(self):
        O.speak("شاشة الإعدادات. المزود الحالي %s. %s" % (self.provider_label_now(), self.keynote.get_text()), False)
        return False

    def provider_label_now(self):
        k = self.prov.get_active_id() or "gemini"
        if k == "custom":
            return "مزود آخر"
        return dict(PROVIDER_ROWS).get(k, k)

    def refresh_keynote(self):
        k = self.prov.get_active_id() or "gemini"
        name = k if k != "custom" else O.provider_name()
        key = O.load_key(name)
        if key:
            src = O.key_source(name)[0]
            self.keynote.set_text("في مفتاح محفوظ لهذا المزود (%s)، بينتهي بـ %s. اكتب مفتاح جديد لو عايز تبدله." % (
                "من متغير بيئة" if src == "env" else "من ملفك", O.key_fp(key)))
        elif k == "ollama":
            self.keynote.set_text("Ollama على الجهاز مش محتاج مفتاح.")
        else:
            self.keynote.set_text("مفيش مفتاح محفوظ لهذا المزود. اكتبه فوق واضغط حفظ.")

    def say(self, msg):
        self.status.set_text(msg)
        O.speak(msg)

    def on_key(self, w, ev):
        from gi.repository import Gdk
        if ev.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and w.get_focus() is self.key:
            self.on_save()
            return True
        return False


    def take_key(self, name):
        """One clean key out of whatever he pasted, checked. Returns (key or '', message or '')."""
        raw = self.key.get_text()
        one, n = O.clean_key(raw)
        if not one:
            return "", "المفتاح فاضي."
        if not O.key_shape_ok(one, name):
            if name == "gemini":
                return "", "المفتاح شكله مش مظبوط: لازم يبدأ بـ AIza ويكون 39 حرف. ما اتحفظش حاجة."
            return "", "المفتاح شكله مش مظبوط (قصير أو فيه مسافات). ما اتحفظش حاجة."
        return one, ("لقطت %d مفاتيح، هستخدم الأول (بينتهي بـ %s)." % (n, O.key_fp(one))) if n > 1 else ""

    def chosen_provider(self):
        k = self.prov.get_active_id() or "gemini"
        return k

    # ---------------- save
    def on_save(self, *_):
        if self.busy:
            return
        k = self.chosen_provider()
        base = self.base.get_text().strip()
        model = self.model.get_text().strip()
        key = self.key.get_text().strip()
        name = k if k != "custom" else (O.provider_name() if O.provider_name() not in
                                        [x for x, _ in PROVIDER_ROWS] else "custom")
        try:
            O.set_provider(name)
            if base:
                O.set_provider_base(base)
            if model:
                O.set_provider_model(model)
            c = O.load_conf()
            c["read_out"] = self.out.get_active_id() or "ar"
            O.save_conf(c)
            if key:
                one, note = self.take_key(name)
                if not one:
                    self.say(note + " الإعدادات التانية اتحفظت، والمفتاح لأ.")
                    return
                O.save_key(one, name)
                self.key.set_text("")
                if note:
                    self.say(note)
            mode = self.mode.get_active_id() or "smart"
            mode_now, msg = O.set_read_mode(mode)
            if mode == "smart" and mode_now != "smart":
                self.say("اتحفظ المزود والإعدادات، بس " + msg)
                return
            self.refresh_keynote()
            self.say("اتحفظ. المزود %s، القراءة %s، ولغة القراءة %s. %s" % (
                O.provider_label(), "ذكية" if mode_now == "smart" else "محلية",
                "عربي" if O.read_out() == "ar" else "زي ما هي", self.keynote.get_text()))
        except Exception as e:
            self.say("ما قدرتش أحفظ: %s" % O.scrub(e))

    # ---------------- test the key with a tiny real request
    def on_test(self, *_):
        if self.busy:
            return
        k = self.chosen_provider()
        base = self.base.get_text().strip()
        model = self.model.get_text().strip()
        key = self.key.get_text().strip()
        self.busy = True
        self.btest.set_sensitive(False)
        self.say("بجرّب المفتاح والموديل، استنى شوية.")

        def work():
            saved = (O.load_conf().copy(),)
            try:
                name = k if k != "custom" else (O.provider_name() if O.provider_name() not in
                                                [x for x, _ in PROVIDER_ROWS] else "custom")
                O.set_provider(name)
                if base:
                    O.set_provider_base(base)
                if model:
                    O.set_provider_model(model)
                if key:
                    one, note = self.take_key(name)
                    if not one:
                        GLib.idle_add(self.done_test, False, note)
                        return
                    O.save_key(one, name)
                if not O.key_needed_ok():
                    GLib.idle_add(self.done_test, False, "مفيش مفتاح للمزود %s. اكتب المفتاح الأول." % O.provider_label())
                    return
                contents = [{"role": "user", "parts": [
                    {"text": "Reply with one word only: OK"},
                    {"inline_data": {"mime_type": "image/png", "data": _tiny_png()}}]}]
                t0 = O.time.time()
                txt, m, tried, fin = O._generate(contents, maxout=16, per=45)
                secs = O.time.time() - t0
                GLib.idle_add(self.done_test, True, "شغال. الموديل %s رد في %.1f ثانية%s." % (
                    m, secs, (" بعد: " + "، ".join(tried)) if tried else ""))
            except Exception as e:
                GLib.idle_add(self.done_test, False, O.scrub(e))

        threading.Thread(target=work, daemon=True).start()

    def done_test(self, ok, msg):
        self.busy = False
        self.btest.set_sensitive(True)
        self.say(("النتيجة: " if ok else "فشلت التجربة: ") + msg)
        return False


def show():
    Settings()
    Gtk.main()
