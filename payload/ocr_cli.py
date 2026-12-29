#!/usr/bin/env python3
# -*- coding: utf-8 -*-
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ocr_core as O


def show_window(text, path=None):
    import ocr_gui
    ocr_gui.show(text, path=path)


def pick_file():
    import gi
    gi.require_version("Gtk", "3.0")
    from gi.repository import Gtk
    d = Gtk.FileChooserDialog(title="اختار صورة - Choose an image", action=Gtk.FileChooserAction.OPEN)
    d.add_buttons("إلغاء - Cancel", Gtk.ResponseType.CANCEL, "فتح - Open", Gtk.ResponseType.OK)
    f = Gtk.FileFilter(); f.set_name("صور - Images")
    for e in O.IMG_EXT:
        f.add_pattern("*" + e); f.add_pattern("*" + e.upper())
    d.add_filter(f)
    d.set_current_folder(os.path.expanduser("~/Pictures") if os.path.isdir(os.path.expanduser("~/Pictures")) else os.path.expanduser("~"))
    r = d.run(); p = d.get_filename() if r == Gtk.ResponseType.OK else None
    d.destroy()
    while Gtk.events_pending():
        Gtk.main_iteration()
    return p


def describe(path, kind, lang, gui=True):
    O.speak("بوصف الصورة، استنى شوية" if lang == "ar" else "Describing, please wait")
    r = O.describe_and_speak(path, lang, kind)
    O.cleanup_cache()
    if r["ok"] and gui and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        import ocr_gui
        ocr_gui.show(r["text"], path=path, kind=kind, lang=lang)
    elif not r["ok"] and gui and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        error_window(r.get("error", "فشل الوصف"), path)      # always show something he can read with arrows
    else:
        print(r.get("text") or r.get("error", ""))
    return 0 if r["ok"] else 1


def error_window(msg, path=None):
    import ocr_gui
    ocr_gui.show("حصلت مشكلة:\n" + msg + "\n\nلو المشكلة متكررة اكتب في التيرمنال: khaled-ocr last-error وابعت اللي يظهر.", path=path)


NO_CLIP = "مفيش صورة منسوخة. اضغط Shift+F10 على الصورة واختار Copy Image، أو حدد الملف في Caja واضغط Ctrl+C، وبعدين اضغط الاختصار تاني."


def pick_image(allow_picker=False):
    p = O.clipboard_image_or_file()
    if p:
        return p
    if allow_picker:
        return pick_file()
    O.speak(NO_CLIP)
    return None


def run(path, gui=True):
    r = O.read_image(path)
    O.cleanup_cache()
    if r["ok"] and gui and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        show_window(r["text"], path)
    elif r["ok"]:
        print(r["text"])
    elif gui and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        error_window(r.get("error", "فشلت القراءة"), path)
    else:
        print(r.get("error", ""))
    return 0 if r["ok"] else 1


SHORT_WINDOW_NOTE = "ملحوظة: النافذة لوحدها مش متاحة في الجلسة دي، فقريت الشاشة كلها."   # see ocr_core.window_note()


def doctor():
    """Say clearly which session this is, what works in it, and what does not."""
    import ocr_env as E
    s = E.session()
    print("== الجلسة: %s" % E.summary_ar(s))
    print("   XDG_SESSION_TYPE=%s  XDG_CURRENT_DESKTOP=%s" % (s["xdg_session_type"] or "-", s["raw_desktop"] or "-"))
    print("   WAYLAND_DISPLAY=%s  DISPLAY=%s" % (s["wayland_display"] or "-", s["display"] or "-"))
    print("   النظام: %s" % s["os"])
    print("== الحافظة: %s" % {"wayland": "wl-clipboard (wl-paste / wl-copy)", "x11": "xclip",
                              None: "مفيش أداة حافظة (ثبّت wl-clipboard أو xclip)"}[E.clipboard_kind()])
    print("== النافذة الحالية: %s" % ("متاحة" if E.window_mode_available() else "مش متاحة"))
    if not E.window_mode_available():
        print("   " + E.window_mode_note_ar())
    print("== ترتيب الالتقاط في الجلسة دي: " +
          " -> ".join(E.NAME.get(st["fn"], st["fn"].__name__) for st in E._plan(False)))
    # a real capture, so the answer is what actually happened here and not what should happen
    shot = None
    try:
        shot = O.capture_screen(window=False, allow_ask=False)     # never open a window from doctor
        try:
            from PIL import Image
            sz = "%dx%d" % Image.open(shot).size
        except Exception:
            sz = "%d bytes" % os.path.getsize(shot)
        print("   فحص حقيقي للالتقاط: شغال بالطريقة %s (%s)" % (O.capture_backend(), sz))
    except Exception as e:
        if E.LAST.get("portal_code") == 2 and E.session()["desktop"] == "gnome":
            print("   الالتقاط محتاج موافقتك: GNOME ما بيديش صورة من غير ما تسألك.")
            print("   أول ما تدوس Ctrl+Alt+7 هتفتح شاشة التصوير بتاعة النظام، دوس Enter وهي تاخد الشاشة كلها.")
        else:
            print("   فحص حقيقي للالتقاط: فشل (%s)" % e)
            print("   ده معناه إن الاختصارات هتفتح النافذة بالخطأ. ابعت السطور دي.")
    try:
        import ocr_keys as K
        st = K.status()
        n = sum(1 for k in st["keys"] if k.get("installed"))
        print("== الاختصارات: %s، %d من %d مسجلة%s" % (
            {"gnome": "gsettings (GNOME)", "mate": "MATE", "labwc": "labwc", "sway": "sway"}.get(
                st.get("system_used") or st.get("system"), "مش معروف"), n, len(st["keys"]),
            "" if st.get("ok") else "  (كمّل بالتسجيل: khaled-ocr keys install)"))
    except Exception as e:
        print("== الاختصارات: ما قدرتش أقرأها (%s)" % e)
    print("tesseract:", O._which("tesseract") or "مش موجود")
    print("اللغات:", " ".join(O.langs_available()) or "-")
    print("النطق:", ("spd-say من الـPATH (يتبع محرك الجلسة الحالي: %s)" % (O._which("spd-say") or ""))
          if O._which("spd-say") else ("auto-tts: " + (O._which("auto-tts") or "مش موجود"))
          if O._which("auto-tts") else ("espeak-ng فقط: " + (O._which("espeak-ng") or "مش موجود")))
    if O.proxy_env():
        print("بروكسي في البيئة:", "، ".join(O.proxy_env()))
    print("لغة القراية الذكية:", "عربي دايمًا (المحتوى الأجنبي يترجم)" if O.read_out() == "ar" else "زي ما هو بلا ترجمة")
    if O.read_mode() == "smart":
        print("القراية: ذكية بمزود %s (الصورة بتطلع لسيرفراته)" % O.provider_label())
    elif not O.load_key():
        print("القراية: محلية دلوقتي لأن مفيش مفتاح؛ هتبقى ذكية أول ما تحط مفتاح بـ khaled-ocr set-key")
    else:
        print("القراية: محلية بالاختيار (tesseract، بدون إنترنت)")
    print("المزود:", "%s (%s)" % (O.provider_label(), O.provider_name()))
    print("عنوان الخدمة:", O.provider_base() or "(فاضي)")
    print("الموديل:", "، ".join(O.provider_models()[:3]) or "(فاضي)")
    src, det = O.key_source()
    if not O.load_key():
        print("المفتاح: مش موجود (khaled-ocr set-key)")
    elif src == "env":
        print("المفتاح: موجود، جاي من متغير البيئة %s، بينتهي بـ %s" % (det, O.key_fp()))
    else:
        print("المفتاح: موجود من ملفك %s، بينتهي بـ %s" % (det, O.key_fp()))
    print("مترجم خالد:", "متثبت" if os.path.isdir(O.TR_HOME) else "مش متثبت (زرار الترجمة مش هيشتغل)")
    try:
        if shot:
            txt, L = O.ocr_image(shot)
            ok = len(txt.strip()) >= 3
            print("فحص حقيقي للقراءة (tesseract) على اللي اتلقط من شاشتك:",
                  ("شغال، قرا %d حرف" % len(txt.strip())) if ok else "قرا أقل من 3 حروف (ممكن تكون الشاشة فاضية)")
        else:
            from PIL import Image, ImageDraw, ImageFont
            fp = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf") if os.path.exists(f)), None)
            im = Image.new("RGB", (1400, 260), "white")
            ImageDraw.Draw(im).text((40, 80), "Hello World 2026 screen reader", fill="black",
                                    font=ImageFont.truetype(fp, 72) if fp else None)
            tp = O._tmp_png(); im.save(tp)
            txt, L = O.ocr_image(tp)
            ok = "hello" in txt.lower() and "world" in txt.lower()
            print("فحص حقيقي للقراءة (tesseract):", "شغال" if ok else "ما قدرش يقرا صورة الاختبار: " + repr(txt))
            os.unlink(tp)
    except ImportError:
        print("فحص حقيقي للقراءة: اتخطى (python3-pil مش موجود)")
    except Exception as e:
        print("فحص حقيقي للقراءة: خطأ", e)
    return 0


def keys_cmd(args):
    import ocr_keys as K
    if not args or args[0] not in ("install", "remove", "status", "probe"):
        print("الأوامر: khaled-ocr keys install [--alt-keys] | remove | status | probe")
        return 2
    return K._main(["ocr_keys.py"] + args)


def main(argv):
    O.log("run:", " ".join(argv[1:]))
    try:
        return _main(argv)
    except SystemExit:
        raise
    except BaseException as e:
        import traceback
        tb = traceback.format_exc()
        O.record_error("crash in %s: %s" % (" ".join(argv[1:]), tb))
        msg = "حصلت مشكلة غير متوقعة (%s). اكتب khaled-ocr last-error وابعت اللي يظهر." % type(e).__name__
        O.speak(msg)
        try:
            if "--nogui" not in argv and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
                error_window(msg + "\n\n" + tb[-1500:])
        except Exception:
            pass
        print(msg); return 1


def _main(argv):
    cmd = argv[1] if len(argv) > 1 else "window"
    nogui = "--nogui" in argv
    lang = O.load_conf().get("describe_lang", "ar")
    if "--lang" in argv and argv.index("--lang") + 1 < len(argv):
        lang = argv[argv.index("--lang") + 1]
    if cmd in ("window", "screen", "clip", "file", "describe-image", "describe-window", "describe-screen", "describe-file", "last", "translate-last"):
        O.cancel_all()                      # a new shortcut press cancels and silences the previous reading and its pending request
        O.begin_op()
    if cmd == "window":                     # active window (on GNOME Wayland: the whole screen, said out loud)
        O.speak("بقرا النافذة", False)
        p = O.capture_screen(window=True)
        if O.capture_fell_back():
            O.speak(O.window_note(), False)
        return run(p, not nogui)
    if cmd == "screen":                     # whole screen
        O.speak("بقرا الشاشة كلها", False)
        return run(O.capture_screen(window=False), not nogui)
    if cmd == "clip":                       # clipboard image or copied file, else ask for a file
        p = O.clipboard_image_or_file()
        if not p and "--pick" in argv:
            p = pick_file()
        if not p:
            O.speak(NO_CLIP)
            print(NO_CLIP)
            return 1
        O.speak("بقرا الصورة", False)
        return run(p, not nogui)
    if cmd == "file" and len(argv) > 2:
        return run(argv[2], not nogui)
    if cmd in ("describe-image", "describe-window", "describe-screen", "describe-file"):
        if cmd == "describe-image":
            p = pick_image("--pick" in argv)
            if not p:
                print(NO_CLIP); return 1
            return describe(p, "image", lang, not nogui)
        if cmd == "describe-file" and len(argv) > 2:
            return describe(argv[2], "image", lang, not nogui)
        if cmd == "describe-window":
            p = O.capture_screen(window=True)
            if O.capture_fell_back():
                O.speak(O.window_note(), False)
            return describe(p, "screen", lang, not nogui)
        return describe(O.capture_screen(window=False), "screen", lang, not nogui)
    if cmd in ("set-provider", "provider") and len(argv) > 2:
        name, msg = O.set_provider(argv[2])
        print(msg)
        if not O.load_key():
            O.speak(msg)
        return 0
    if cmd == "set-base" and len(argv) > 2:
        msg = O.set_provider_base(argv[2]); print(msg); return 0
    if cmd == "set-model" and len(argv) > 2:
        msg = O.set_provider_model(argv[2]); print(msg); return 0
    if cmd == "providers":
        cur = O.provider_name()
        for n, sp in O.PROVIDERS.items():
            print("%s%s: %s | %s | موديلات: %s" % ("* " if n == cur else "  ", n, sp["label"], sp["base"],
                                                  "، ".join((O.provider_models() if n == cur else sp["models"])[:3])))
        print("الحالي:", cur, "| المفتاح:", "موجود" if O.load_key() else "مش موجود")
        return 0
    if cmd == "set-key":
        import getpass

        def keep(raw, label=None):
            """One clean key out of whatever got pasted, checked, then spoken back without the key itself."""
            one, n = O.clean_key(raw)
            if not one:
                msg = ("المفتاح فاضي، ما اتحفظش حاجة." if not (raw or "").strip()
                       else "اللي اتكتب مش شكله مفتاح، ما اتحفظش حاجة.")
                print(msg); O.speak(msg, False); return 1
            if not O.key_shape_ok(one, label or O.provider_name()):
                msg = ("المفتاح شكله مش مظبوط: لازم يبدأ بـ AIza ويكون 39 حرف. ما اتحفظش حاجة."
                       if (label or O.provider_name()) == "gemini" else
                       "المفتاح شكله مش مظبوط (قصير أو فيه مسافات). ما اتحفظش حاجة.")
                print(msg); O.speak(msg, False); return 1
            O.save_key(one, label)
            msg = ("لقطت %d مفاتيح، هستخدم الأول (بينتهي بـ %s)." % (n, O.key_fp(one))) if n > 1 else \
                  ("اتحفظ في ملف خاص بيك بس (بينتهي بـ %s)." % O.key_fp(one))
            print(msg); O.speak(msg, False)
            return 0

        if O.provider_name() != "gemini":
            k = getpass.getpass("اكتب مفتاح %s (مش هيظهر وانت بتكتب): " % O.provider_label())
            return keep(k)
        if os.path.exists(O.DTA_KEY) and sys.stdin.isatty():
            a = input("لقيت مفتاح جوجل بتاع Documents To Audio على جهازك. تستخدمه هنا كمان؟ اكتب y للموافقة: ").strip().lower()
            if a == "y":
                return keep(open(O.DTA_KEY, encoding="utf-8").read())
        k = getpass.getpass("اكتب مفتاح جوجل Gemini (مش هيظهر وانت بكتبه، ولو لصقت أكتر من مفتاح هستخدم الأول): ")
        return keep(k)
    if cmd == "set-engine" and len(argv) > 2 and argv[2] in ("tesseract", "gemini"):
        c = O.load_conf(); c["ocr_engine"] = argv[2]; O.save_conf(c); print("محرك القراءة الافتراضي:", argv[2]); return 0
    if cmd == "set-thinking" and len(argv) > 2 and argv[2] in ("off", "low", "medium", "high"):
        c = O.load_conf()
        if argv[2] == "off":
            c.pop("thinking", None)
        else:
            c["thinking"] = argv[2]
        O.save_conf(c); print("مستوى التفكير للوصف والأسئلة:", argv[2], "(أعلى = أدق وأبطأ)"); return 0
    if cmd == "last-error":
        try:
            print(open(O.ERR_FILE, encoding="utf-8").read())
        except Exception:
            print("مفيش أخطاء متسجلة.")
        try:
            tl = [l.strip() for l in open(O.LOG_FILE, encoding="utf-8") if "tts attempt" in l][-8:]
        except Exception:
            tl = []
        print("--- آخر محاولات الصوت الذكي (المفتاح بآخر 4 حروف بس) ---")
        print("\n".join(tl) or "مفيش محاولات صوت ذكي متسجلة.")
        if any("status=429" in l for l in tl):
            print("ملحوظة بصراحة: حد الصوت الذكي المجاني عند جوجل صغير جدًا، وبيتحسب على المشروع (project) مش على المفتاح. لو المفتاح الجديد من نفس مشروع جوجل القديم هيطلع نفس الحد. السطور اللي فوق فيها نوع الحد (quota=...PerMinute أو PerDay) وكام ثانية تستنى (retry_after). PerMinute بيتجدد بعد دقيقة، PerDay بيتجدد تاني يوم. مفتاح من مشروع جديد أو حساب مدفوع بيشيل المشكلة. ده تفسيري من الرسالة، مش مؤكد من جوجل.")
        print("--- آخر سطور السجل (%s) ---" % O.LOG_FILE)
        try:
            print("".join(open(O.LOG_FILE, encoding="utf-8").readlines()[-40:]))
        except Exception:
            print("(السجل فاضي)")
        print("--- صحة النماذج ---"); print(O.health_report())
        return 0
    if cmd == "log-path":
        print(O.LOG_FILE); return 0
    if cmd == "ai-speak":                    # internal: detached helper that plays the Gemini voice
        O.run_ai_speak(sys.stdin.read()); return 0
    if cmd == "ai-speak-stream":             # internal: same, chunks arrive while the vision model is still writing
        O.run_ai_chunks(O._stdin_chunks()); return 0
    if cmd == "set-speed" and len(argv) > 2 and argv[2] in ("fast", "quality"):
        cf = O.load_conf(); cf["speed"] = argv[2]; O.save_conf(cf)
        print("سرعة قراءة الصور (OCR):", "سريعة (نموذج أسرع وتفكير قليل وصورة أصغر)" if argv[2] == "fast" else "أعلى جودة (أقوى نموذج وتفكير عادي)", "- وصف الصور بيفضل بأعلى جودة في الحالتين")
        return 0
    if cmd == "capture-check":               # diagnose what the window/screen shortcuts really capture
        import time as _t, shutil as _sh
        print("عندك 5 ثواني: افتح النافذة اللي عايز تجرب عليها (مثلا Pluma) واضغط عليها...")
        _t.sleep(5)
        home = os.path.expanduser("~")
        for nm, win in (("window", True), ("screen", False)):
            try:
                p = O.capture_screen(window=win)
                dst = os.path.join(home, "khaled-ocr-capture-%s.png" % nm)
                _sh.copyfile(p, dst)
                try:
                    from PIL import Image
                    im = Image.open(dst); sz = "%dx%d" % im.size
                except Exception:
                    sz = "؟"
                print("%s: اتحفظت في %s حجمها %s، الطريقة: %s%s" % (
                    nm, dst, sz, O.capture_backend(),
                    ("، النافذة: %s" % O.ACTIVE_INFO.get("name")) if win else ""))
                if win and O.capture_fell_back():
                    print("   (النافذة لوحدها مش متاحة في الجلسة دي، فاتاخدت الشاشة كلها)")
                t, L = O.ocr_image(dst)
                print("   اللي اتقرا (أول 200 حرف): %s" % " ".join(t.split())[:200])
            except Exception as e:
                print("%s: فشل (%s)" % (nm, e))
        print("لو القراءة غلط، ابعت الملفين دول (فيهم اللي البرنامج شافه فعلًا) وكمان: khaled-ocr timing")
        return 0
    if cmd == "set-read" and len(argv) > 2:
        mode, msg = O.set_read_mode(argv[2])
        O.speak(msg); print(msg)
        return 0 if mode == ("smart" if argv[2] in ("smart", "ai", "gemini") else "local") else 1
    if cmd == "toggle-read":
        mode, msg = O.toggle_read()
        O.speak(msg); print(msg); return 0
    if cmd == "compare":
        if len(argv) > 2:
            path = argv[2]
        else:
            O.speak("بصور الشاشة عشان أقارن", False)
            path = O.capture_screen(window=False)
        O.compare_read(path)
        print("المسار:", path)
        return 0
    if cmd == "toggle-voice":
        new, msg = O.toggle_voice(); O.speak(msg); print(msg); return 0
    if cmd == "reset-health":
        try: os.remove(O.HEALTH_FILE)
        except Exception: pass
        print("اتمسح سجل النماذج."); return 0
    if cmd == "timing":
        try:
            ls = [l for l in open(O.LOG_FILE, encoding="utf-8") if "timing:" in l][-12:]
            print("".join(ls) or "مفيش قياسات لسه.")
        except Exception:
            print("مفيش قياسات لسه.")
        print("صحة النماذج:"); print(O.health_report())
        return 0
    if cmd == "set-voice" and len(argv) > 2 and argv[2] in ("ai", "local"):
        cf = O.load_conf(); cf["voice"] = argv[2]; O.save_conf(cf)
        print("الصوت:", "ذكاء اصطناعي (جوجل %s، النص بيتبعت للإنترنت، والصوت العادي احتياطي لو الحد خلص)" % O.tts_voice() if argv[2] == "ai" else "عادي محلي (Auto TTS)")
        if argv[2] == "ai" and not O.load_key():
            print("تنبيه: محتاج مفتاح: khaled-ocr set-key")
        return 0
    if cmd == "set-voice-name" and len(argv) > 2:
        import re as _re
        if not _re.fullmatch(r"[A-Za-z]{3,20}", argv[2]):
            print("اسم الصوت لازم حروف إنجليزية بس، مثلا Sadachbia أو Kore"); return 1
        cf = O.load_conf(); cf["gemini_voice"] = argv[2]; O.save_conf(cf); print("اسم صوت جوجل:", argv[2]); return 0
    if cmd == "set-lang" and len(argv) > 2 and argv[2] in ("ar", "en"):
        c = O.load_conf(); c["describe_lang"] = argv[2]; O.save_conf(c); print("لغة الوصف الافتراضية:", argv[2]); return 0
    if cmd == "net":
        print(O.net_report())
        return 0
    if cmd == "settings":
        import ocr_settings
        ocr_settings.show()
        return 0
    if cmd == "set-output" and len(argv) > 2:
        want = "same" if argv[2] in ("same", "as-is", "asis", "original") else "ar"
        c = O.load_conf(); c["read_out"] = want; O.save_conf(c)
        msg = ("القراية الذكية هتترجم أي محتوى مش عربي للعربي." if want == "ar"
               else "القراية الذكية هترجع النص زي ما هو، من غير ترجمة.")
        print(msg); O.speak(msg); return 0
    if cmd == "last-image":
        p = O.last_image()
        print(p or "مفيش صورة محفوظة")
        return 0 if p else 1
    if cmd == "ask":
        q = " ".join(argv[2:]).strip()
        if not q:
            p = O.last_image()
            if not p:
                msg = "مفيش صورة محفوظة. اقرا صورة أو خد لقطة شاشة الأول، وبعدها اسأل."
                O.speak(msg); print(msg); return 1
            import ocr_gui
            ocr_gui.show("", path=p, kind="ask")
            return 0
        try:
            a = O.ask_last(q)
        except O.OcrError as e:
            O.speak(O.scrub(e)); print(O.scrub(e)); return 1
        except Exception:
            msg = "ما قدرتش أسأل عن الصورة. اتأكد من الإنترنت والمفتاح."
            O.speak(msg); print(msg); return 1
        print(a)
        O.stop_speech(); O.speak(a, ai=True)
        return 0
    if cmd == "last":
        t = O.load_last()
        if not t:
            O.speak("مفيش نص متقرا قبل كده"); return 1
        O.stop_speech(); O.speak(t, ai=True); print(t); return 0
    if cmd == "translate-last":
        t = O.load_last()
        if not t:
            O.speak("مفيش نص متقرا قبل كده"); return 1
        try:
            res, dst = O.translate_text(t)
        except Exception as e:
            O.speak(str(e) if isinstance(e, O.OcrError) else "فشلت الترجمة. اتأكد من الإنترنت"); return 1
        try:
            sys.path.insert(0, O.TR_HOME); import td_core as T; T.speak(res, dst)
        except Exception:
            O.speak(res)
        print(res); return 0
    if cmd == "doctor":
        return doctor()
    if cmd == "keys":                        # re-install / remove / show the seven shortcuts in this session
        return keys_cmd(argv[2:])
    if cmd == "capture-debug":               # what each door to the screen really answers on this machine
        import ocr_env as E
        d = E.diagnose()
        print("الجلسة:", d["session"])
        print("البوابة (version / AvailableTargets):", d["portal_props"])
        print("org.gnome.Shell.Screenshot:", d["shell_dbus"])
        print("البوابة من غير موافقة:", d["portal_silent"])
        print("grim:", d["grim"] or "مش متثبت", "| wayland-info:", d["wayland_info"] or "مش متثبت")
        print("الترتيب اللي البرنامج بيجربه:",
              " -> ".join(E.NAME.get(st["fn"], st["fn"].__name__) for st in E._plan(False)))
        return 0
    print("الأوامر: window | screen | clip | file PATH | describe-image | describe-window | describe-screen | describe-file PATH | last | translate-last | set-key | set-lang ar|en | set-engine tesseract|gemini | set-speed fast|quality | timing | capture-check | last-error | log-path | set-voice ai|local | toggle-voice | set-voice-name NAME | set-thinking off|low|medium|high | keys install|remove|status|probe | set-read smart|local | toggle-read | compare |\n      set-provider NAME | set-base URL | set-model NAME | providers | capture-debug | doctor   (--nogui لطباعة النص بس)")
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
