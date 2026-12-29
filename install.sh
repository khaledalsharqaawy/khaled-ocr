#!/usr/bin/env bash
# قارئ الصور (Khaled OCR): قراءة النص من الشاشة أو النافذة أو أي صورة (عربي وإنجليزي)، ووصف الصور والشاشة.
# نسخة واحدة بتشتغل على: X11+MATE، X11+GNOME، Wayland+GNOME، Wayland+wlroots (labwc/sway).
#   تثبيت:  bash install.sh          فحص:  bash install.sh --status          إزالة كاملة:  bash install.sh --uninstall
#   --alt-keys : استخدم Super+Alt بدل Ctrl+Alt        --no-apt : من غير تركيب حزم
#   --prune    : شيل xdotool/xclip اللي البرنامج بقى مش محتاجهم (اختياري)
# مبيغيّرش أوركا ولا Auto TTS ولا speech-dispatcher ولا أي صوت، ولا مترجم خالد.
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KO_HOME="${KO_HOME:-$HOME/.local/share/khaled-ocr}"
CONF_DIR="${OCR_CONF:-${XDG_CONFIG_HOME:-$HOME/.config}/khaled-ocr}"
CACHE="${OCR_CACHE:-${XDG_CACHE_HOME:-$HOME/.cache}/khaled-ocr}"
LINK="${KO_LINK:-$HOME/.local/bin/khaled-ocr}"
DESKTOP="${XDG_DATA_HOME:-$HOME/.local/share}/applications/khaled-ocr.desktop"

say()  { printf '%s\n' "$*"; }
step() { printf '\n== %s\n' "$*"; }
FRESH=0; ALT=0; SKIP_APT=0; PRUNE=0; PURGE=0; UNINSTALL=0; BAK=""
APT_BASE="tesseract-ocr tesseract-ocr-ara tesseract-ocr-eng python3-gi gir1.2-gtk-3.0 python3-pil espeak-ng libglib2.0-bin x11-utils"

fail() {
  printf '\nخطأ: %s\n' "$*" >&2
  if [ "$FRESH" -eq 0 ] && [ -n "$BAK" ] && [ -d "$BAK" ]; then
    say "هرجّع النسخة اللي كانت شغالة..." >&2; rm -rf "$KO_HOME/bin" && mv "$BAK" "$KO_HOME/bin"
  fi
  if [ "$FRESH" -eq 1 ]; then say "هشيل اللي اتثبت في المحاولة دي..." >&2; remove_all quiet; fi
  printf 'أوركا وAuto TTS وأصواتك ما اتلمسوش. ابعت لي الرسالة اللي فوق.\n' >&2
  exit 1
}

# ---------------------------------------------------------------- الجلسة
detect_session() {
  python3 - "$HERE/payload" <<'PY'
import json, sys
sys.path.insert(0, sys.argv[1])
try:
    import ocr_env as E
    r = E.backend_report()
    s = r["session"]
    print("S_TYPE=%s" % s["type"])
    print("S_DESK=%s" % s["desktop"])
    print("S_SUMMARY_AR=%r" % E.summary_ar(s))
    print("S_OS=%r" % s["os"])
    print("S_CLIP=%s" % (r["clipboard"] or "none"))
    print("S_WINDOW=%d" % (1 if r["window_mode"] else 0))
    print("S_NOTE=%r" % E.window_mode_note_ar())
    print("S_CHAIN=%r" % " -> ".join(r["chain"]))
except Exception as e:
    print("S_TYPE=unknown"); print("S_DESK=other"); print("S_SUMMARY_AR='?'"); print("S_OS='?'")
    print("S_CLIP=none"); print("S_WINDOW=0"); print("S_NOTE=%r" % ("ما قدرتش أقرأ الجلسة: %s" % e)); print("S_CHAIN='?'")
PY
}
eval "$(detect_session)"

apt_missing() { for p in "$@"; do dpkg -s "$p" >/dev/null 2>&1 || printf '%s ' "$p"; done; }

apt_install() {   # $@ = packages
  [ "$#" -eq 0 ] && return 0
  say "هيركّب:$*"
  say "هيطلب كلمة سر المستخدم (sudo). وانت بتكتبها مش هتسمع حروف، ده طبيعي. دوس Enter في الآخر."
  sudo apt-get install -y "$@" || fail "فشل تثبيت الحزم. تأكد من الإنترنت وأعد المحاولة."
}

# ---------------------------------------------------------------- الإزالة
remove_all() {
  pkill -u "$(id -u)" -f "ocr_gui.py" >/dev/null 2>&1
  pkill -u "$(id -u)" -f "ocr_cli.py" >/dev/null 2>&1
  if [ -f "$KO_HOME/bin/ocr_keys.py" ]; then
    /usr/bin/python3 "$KO_HOME/bin/ocr_keys.py" remove >/dev/null 2>&1
  elif [ -f "$HERE/payload/ocr_keys.py" ]; then
    /usr/bin/python3 "$HERE/payload/ocr_keys.py" remove >/dev/null 2>&1
  fi
  rm -f "$LINK" "$DESKTOP"; rmdir "$(dirname "$LINK")" >/dev/null 2>&1
  rm -rf "$KO_HOME" "$CACHE"
  if [ "${PURGE:-0}" -eq 1 ]; then
    rm -rf "$CONF_DIR"
    [ -n "${1:-}" ] || say "تم حذف: البرنامج، الاختصارات من أي بيئة اتسجلت فيها، ملف قائمة البرامج، الإعدادات والمفاتيح اللي حفظتها، والملفات المؤقتة."
  else
    [ -n "${1:-}" ] || { say "تم حذف: البرنامج، الاختصارات من أي بيئة اتسجلت فيها، ملف قائمة البرامج، والملفات المؤقتة."
      say "فضلت إعداداتك ومفاتيحك في: $CONF_DIR (عشان متحتاجش تكتب المفتاح تاني لو رجعت تسطّب)."
      say "لو عايز تحذفها هي كمان: bash install.sh --uninstall --purge"; }
  fi
}

do_status() {
  say "الجلسة: $S_SUMMARY_AR"
  say "النظام: $S_OS"
  say "المجلد: $KO_HOME $( [ -x "$KO_HOME/bin/khaled-ocr" ] && echo '(متثبت)' || echo '(مش متثبت)')"
  say "ترتيب الالتقاط: $S_CHAIN"
  if [ "$S_WINDOW" -eq 1 ]; then say "النافذة الحالية: متاحة"; else say "النافذة الحالية: مش متاحة. $S_NOTE"; fi
  if [ -f "$KO_HOME/bin/ocr_keys.py" ]; then
    say "الاختصارات:"
    /usr/bin/python3 "$KO_HOME/bin/ocr_keys.py" status 2>&1 | sed 's/^/  /'
  fi
  [ -x "$KO_HOME/bin/khaled-ocr" ] && "$KO_HOME/bin/khaled-ocr" doctor
  exit 0
}

for a in "$@"; do
  case "$a" in
    --uninstall) UNINSTALL=1 ;;
    --status) do_status ;;
    --alt-keys) ALT=1 ;;
    --no-apt) SKIP_APT=1 ;;
    --prune) PRUNE=1 ;;
    --purge) PURGE=1 ;;
    *) say "أمر غير معروف: $a"; say "الأوامر: (بدون شيء) | --status | --uninstall [--purge] | --alt-keys | --no-apt | --prune"; exit 2 ;;
  esac
done
[ -n "${KO_SKIP_APT:-}" ] && SKIP_APT=1
if [ "$UNINSTALL" -eq 1 ]; then
  step "إزالة"
  [ "$PURGE" -eq 1 ] && say "هحذف كمان الإعدادات والمفاتيح."
  remove_all
  step "خلصنا."
  exit 0
fi

[ "$(id -u)" -eq 0 ] && { say "ما تشغلش المثبّت بـ sudo. شغّله بحسابك العادي."; exit 1; }
command -v python3 >/dev/null 2>&1 || { say "python3 غير مثبت"; exit 1; }
for f in payload/ocr_core.py payload/ocr_gui.py payload/ocr_cli.py payload/ocr_env.py payload/ocr_keys.py payload/ocr_lines.py payload/ocr_settings.py payload/khaled-ocr; do
  [ -f "$HERE/$f" ] || { say "ملف ناقص: $f"; exit 1; }
done
[ -d "$KO_HOME" ] || FRESH=1

step "0. الجلسة اللي أنا شغال فيها"
say "  $S_SUMMARY_AR"
say "  النظام: $S_OS"
say "  التقاط الشاشة: $S_CHAIN"
if [ "$S_WINDOW" -eq 1 ]; then
  say "  النافذة الحالية: متاحة"
else
  say "  النافذة الحالية: مش متاحة هنا."
  say "  $S_NOTE"
fi
say "  (ده اللي هظبط عليه كل حاجة تحت. لو الجلسة اتغيرت بعدين، شغّل install.sh تاني أو: khaled-ocr keys install)"

step "1. الحزم (apt)"
PKGS="$APT_BASE"
case "$S_TYPE:$S_DESK" in
  wayland:gnome)  PKGS="$PKGS wl-clipboard gnome-screenshot xdg-desktop-portal xdg-desktop-portal-gnome" ;;
  wayland:wlroots) PKGS="$PKGS wl-clipboard grim" ;;
  wayland:*)      PKGS="$PKGS wl-clipboard gnome-screenshot grim" ;;
  x11:*)          PKGS="$PKGS xclip" ;;
  *)              say "مفيش جلسة رسومية معروفة، فهثبت الأساسيات بس." ;;
esac
if [ "$SKIP_APT" -eq 0 ]; then
  MISSING="$(apt_missing $PKGS)"
  if [ -n "$MISSING" ]; then apt_install $MISSING; else say "كل الحزم اللي محتاجها موجودة."; fi
  # الأدوات اللي بتخلي البرنامج يعرف مكان النافذة على X11
  if [ "$S_TYPE" = "x11" ]; then
    for p in x11-utils; do dpkg -s "$p" >/dev/null 2>&1 || apt_install "$p"; done
  fi
else say "تخطيت apt."; fi

step "2. تركيب البرنامج"
if [ "$FRESH" -eq 0 ] && [ -d "$KO_HOME/bin" ]; then BAK="$KO_HOME/bin.prev"; rm -rf "$BAK"; cp -a "$KO_HOME/bin" "$BAK"; fi
mkdir -p "$KO_HOME/bin" "$CONF_DIR" "$CACHE" || fail "ما قدرتش أعمل المجلدات"
cp "$HERE/payload/ocr_core.py" "$HERE/payload/ocr_gui.py" "$HERE/payload/ocr_cli.py" \
   "$HERE/payload/ocr_env.py" "$HERE/payload/ocr_keys.py" "$HERE/payload/ocr_lines.py" \
   "$HERE/payload/ocr_settings.py" "$HERE/payload/khaled-ocr" "$KO_HOME/bin/" \
   || fail "فشل نسخ الملفات"
chmod +x "$KO_HOME/bin/khaled-ocr" "$KO_HOME/bin/ocr_gui.py" "$KO_HOME/bin/ocr_cli.py" "$KO_HOME/bin/ocr_keys.py"
cp "$HERE/install.sh" "$KO_HOME/uninstall.sh"
mkdir -p "$(dirname "$LINK")" && ln -sf "$KO_HOME/bin/khaled-ocr" "$LINK"
mkdir -p "$(dirname "$DESKTOP")"
cat > "$DESKTOP" <<EOT
[Desktop Entry]
Type=Application
Name=Khaled OCR
Name[ar]=قارئ الصور
Comment=Read text from the screen or images, and describe images
Comment[ar]=قراءة النص من الشاشة والصور ووصف الصور
Exec=$KO_HOME/bin/khaled-ocr clip
Icon=camera-photo
Categories=Utility;Accessibility;
Terminal=false
EOT

step "2ب. نماذج القراءة الدقيقة للعربي والإنجليزي (tessdata_best، حوالي 28 ميجا، مرة واحدة)"
TD="$KO_HOME/tessdata"; mkdir -p "$TD"
for L in ara eng; do
  if [ "$(stat -c %s "$TD/$L.traineddata" 2>/dev/null || echo 0)" -gt 5000000 ]; then continue; fi
  URL="https://github.com/tesseract-ocr/tessdata_best/raw/main/$L.traineddata"; TMPF="$TD/$L.part"
  if command -v curl >/dev/null 2>&1; then curl -fsSL --max-time 300 -o "$TMPF" "$URL" 2>/dev/null
  elif command -v wget >/dev/null 2>&1; then wget -q -T 60 -O "$TMPF" "$URL" 2>/dev/null; fi
  if [ "$(stat -c %s "$TMPF" 2>/dev/null || echo 0)" -gt 5000000 ]; then mv -f "$TMPF" "$TD/$L.traineddata"; else rm -f "$TMPF"; fi
done
if [ "$(stat -c %s "$TD/ara.traineddata" 2>/dev/null || echo 0)" -gt 5000000 ] && [ "$(stat -c %s "$TD/eng.traineddata" 2>/dev/null || echo 0)" -gt 5000000 ] \
   && TESSDATA_PREFIX="$TD" tesseract --list-langs 2>/dev/null | grep -qx ara; then say "النماذج الدقيقة اتركبت، والقراءة المحلية هتستخدمها."
else rm -f "$TD"/*.part; say "ما قدرتش أنزل النماذج الدقيقة (النت أو المساحة). البرنامج شغال بالنماذج العادية، وتقدر تشغل install.sh تاني بعدين."; fi

step "3. الاختصارات"
KEY_JSON="$("$KO_HOME/bin/khaled-ocr" keys install $([ "$ALT" -eq 1 ] && echo --alt-keys) 2>&1)"
KEY_SUMMARY="$(printf '%s' "$KEY_JSON" | /usr/bin/python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(1)
ks = d.get("keys") or []
ok = [k for k in ks if k.get("ok", True)]
print("اتسجل %d اختصار:" % len(ok))
for k in ok:
    print("  %s  %s" % (k.get("binding", ""), k.get("id", "").replace("ocr-", "")))
for k in ks:
    if k.get("note"):
        print("تنبيه: %s" % k["note"])
sk = d.get("skipped") or []
if sk:
    print("ما اتسجلش: %s" % "، ".join(sk))
    print("السبب: الجلسة دي ما بتسمحش لبرنامج عادي يلتقط نافذة واحدة، فكان هيبقى تكرار لاختصار الشاشة. الأمران موجودان من الطرفية لو احتجتهما.")
' 2>/dev/null)"
say "${KEY_SUMMARY:-$KEY_JSON}"
case "$KEY_JSON" in
  *"فشل"*) fail "ما قدرتش أسجل الاختصارات. الرسالة فوق." ;;
esac

step "4. فحص ذاتي (بيجرّب التقاط حقيقي وقراءة حقيقية)"
export OCR_CONF="$CONF_DIR" OCR_CACHE="$CACHE"
"$KO_HOME/bin/khaled-ocr" doctor 2>&1 | head -30
mkdir -p "$CONF_DIR"
if [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; then
  timeout 30 /usr/bin/python3 "$KO_HOME/bin/ocr_gui.py" --smoke </dev/null 2>/dev/null | grep -q '"ok": true' && say "النافذة اتفتحت واتقفلت سليمة." || say "تنبيه: فحص النافذة ما نجحش. شغّل: khaled-ocr window وشوف الخطأ."
else say "(مفيش شاشة في الجلسة دي، فتخطيت فحص النافذة.)"; fi

step "5. تجربة الاختصار"
PROBE="$(/usr/bin/python3 "$KO_HOME/bin/ocr_keys.py" probe --bin "$KO_HOME/bin/khaled-ocr" 2>&1)"
say "$PROBE"

if [ "$PRUNE" -eq 1 ] && [ "$SKIP_APT" -eq 0 ]; then
  step "6. تنضيف الأدوات اللي مش محتاجها"
  DROP="xdotool"
  [ "$S_TYPE" = "wayland" ] && DROP="$DROP xclip"
  TO_DROP=""
  for p in $DROP; do dpkg -s "$p" >/dev/null 2>&1 && TO_DROP="$TO_DROP $p"; done
  if [ -n "$TO_DROP" ]; then
    say "هشيل:$TO_DROP  (البرنامج بقى مش بيستخدمهم)"
    sudo apt-get remove -y $TO_DROP || say "تنبيه: ما قدرتش أشيلهم، ومش مشكلة، البرنامج مش محتاجهم."
  else say "مفيش حاجة محتاجة تشيل."; fi
fi

[ -n "$BAK" ] && rm -rf "$BAK"
# مفيش أي عملية تفضل شغالة من المثبّت
pkill -P $$ -x -f "espeak-ng|auto-tts|td_gui|khaled-ocr|ocr_gui.py" >/dev/null 2>&1
TT="$(ps -o tty= -p $$ 2>/dev/null | tr -d ' ')"
if [ -n "$TT" ] && [ "$TT" != "?" ]; then
  OTHERS="$(ps -t "$TT" -o pid=,ppid=,stat=,comm=,args= 2>/dev/null | awk -v me=$$ -v par=$PPID '$1!=me && $1!=par && $4!="ps" && $4!="awk" && $4!="sh" && $4!="grep" && $4!="pgrep" && $4!="sleep" {print}' | grep -v -E ' (bash|-bash)( |$)' )"
  if [ -n "$OTHERS" ]; then
    mkdir -p "$CACHE"; printf '%s\n' "$OTHERS" > "$CACHE/installer-leftover.txt"
    say "تنبيه: لسه فيه عمليات على التيرمنال ده (دي اللي بتخلي رسالة الإغلاق تظهر). ابعتلي السطور دي:"
    printf '%s\n' "$OTHERS"
  else
    say "تأكدت: مفيش أي عملية من المثبّت لسه شغالة على التيرمنال."
  fi
fi

step "تم التثبيت: قارئ الصور"
say "الجلسة: $S_SUMMARY_AR"
say "الاختصارات (عامة في النظام، زي ما هي على كل البيئات):"
say "  قراءة النص (بدون إنترنت، tesseract):"
say "    Ctrl+Alt+5  النافذة الحالية      Ctrl+Alt+6  صورة من الحافظة أو ملف      Ctrl+Alt+7  الشاشة كلها"
say "    Ctrl+Alt+8  يترجم آخر نص اتقرا (بمترجم خالد لو متثبت)"
say "  وصف الصور (إنترنت + مفتاح جوجل Gemini بتاعك):"
say "    Ctrl+Alt+Shift+5  وصف النافذة      Ctrl+Alt+Shift+6  وصف صورة      Ctrl+Alt+Shift+7  وصف الشاشة"
if [ "$S_WINDOW" -eq 0 ]; then
  say ""
  say "ملحوظة مهمة: $S_NOTE"
fi
if [ "$S_TYPE" = "wayland" ] && [ "$S_DESK" = "gnome" ]; then
  say ""
  say "على GNOME: أول مرة تدوس Ctrl+Alt+7 (أو Shift+5/6/7 للوصف) هتفتح شاشة تصوير النظام."
  say "دوس Enter وهي تاخد الشاشة كلها، أو اختار النافذة بالسهم، ولو مش عايز اضغط Escape. بعد كده عادي."
  say "لو حصلت مشكلة: khaled-ocr capture-debug وابعت اللي بيظهر."
fi
say ""
say "لصورة في ملف: حدد الملف في مدير الملفات واضغط Ctrl+C ثم الاختصار. وفي المتصفح: على الصورة Shift+F10 ثم نسخ الصورة."
say "مفتاح الوصف: khaled-ocr set-key (بتكتبه مش هيظهر، وبيتحفظ على جهازك بس)."
say "فحص: khaled-ocr doctor      حالة: bash install.sh --status      إزالة كاملة: bash install.sh --uninstall"
say "لو الاختصار متعارض مع اختصار تاني في سطح المكتب، المثبّت بيقولك ويستخدم Super+Alt بدله."
exit 0
