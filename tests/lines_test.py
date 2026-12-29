"""Reading order and accuracy on a screen-shaped picture: the engine must find the lines, keep them in
reading order, and get the Arabic right. Also checks that a single-line crop still takes the old path."""
import os, sys, tempfile
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "payload"))
os.environ.setdefault("OCR_TESSDATA", "/tmp/tessbest")
os.environ.setdefault("OCR_CACHE", tempfile.mkdtemp(prefix="ko-lines-"))
import ocr_core as O
import ocr_lines as L

NASKH = "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf"
DEJAVU = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BODY = ["الحمد لله رب العالمين والصلاة والسلام على أشرف المرسلين",
        "خطبة الجمعة: فضل الصدق وأثره في حياة الفرد والمجتمع",
        "قال الله تعالى: يا أيها الذين آمنوا اتقوا الله وكونوا مع الصادقين"]
SIDE = ["المجلدات", "المستندات", "التنزيلات"]
res = []


def ck(name, cond, extra=""):
    res.append(bool(cond))
    print(("OK   " if cond else "FAIL ") + name, extra)


def build(path, px=14, dark=False):
    W, H = 900, 420
    bg, fg = ("#1f1f1f", "#e8e8e8") if dark else ("#ffffff", "#1a1a1a")
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    f_body = ImageFont.truetype(NASKH, px)
    f_side = ImageFont.truetype(NASKH, px)
    f_menu = ImageFont.truetype(DEJAVU, px)
    d.text((10, 8), "File Edit View", fill=fg, font=f_menu)
    y = 50
    for line in BODY:
        d.text((W - 250, y), line, fill=fg, font=f_body, direction="rtl", anchor="ra")
        y += px + 14
    y = 50
    for s in SIDE:
        d.text((W - 14, y), s, fill=fg, font=f_side, direction="rtl", anchor="ra")
        y += px + 14
    im.save(path)
    return " ".join(["File Edit View"] + BODY + SIDE)


def norm(s):
    MAP = {"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ؤ": "و", "ئ": "ي", "ة": "ه"}
    s = "".join(MAP.get(c, c) for c in (s or ""))
    s = "".join(c if c.isalnum() or c.isspace() else " " for c in s)
    return " ".join(s.split())


def lev(a, b):
    if a == b:
        return 0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


tmp = tempfile.mkdtemp(prefix="ko-lineimg-")
for px in (12, 14):
    for dark in (False, True):
        p = os.path.join(tmp, "s_%d_%s.png" % (px, "dark" if dark else "light"))
        truth = build(p, px, dark)
        txt, blocks = L.read(p, extra_env={"TESSDATA_PREFIX": os.environ["OCR_TESSDATA"]})
        got = norm(txt)
        want = norm(truth)
        c = lev(want, got) / max(1, len(want))
        lines = [x for x in txt.splitlines() if x.strip()]
        ck("%dpx %s: finds every line" % (px, "dark" if dark else "light"), len(lines) >= 6, len(lines))
        ck("%dpx %s: character accuracy" % (px, "dark" if dark else "light"), c < 0.12, "CER %.1f%%" % (100 * c))
        first = norm(lines[0]) if lines else ""
        ck("%dpx %s: the menu line comes first" % (px, "dark" if dark else "light"), "File" in lines[0] if lines else False,
           lines[0][:40] if lines else "")
        ck("%dpx %s: the body keeps its order" % (px, "dark" if dark else "light"),
           got.find(norm("الحمد لله")) < got.find(norm("خطبة الجمعة")) < got.find(norm("قال الله")), "")

# a single line crop must not go through the line reader
one = os.path.join(tmp, "one.png")
im = Image.new("RGB", (700, 60), "white")
ImageDraw.Draw(im).text((10, 10), "تم حفظ التغييرات بنجاح", fill="black", font=ImageFont.truetype(NASKH, 16), direction="rtl")
im.save(one)
txt, blocks = L.read(one, extra_env={"TESSDATA_PREFIX": os.environ["OCR_TESSDATA"]})
ck("a single-line picture reports few blocks (so the old path is used)", len(blocks) < 3, len(blocks))
whole, lang = O.ocr_image(one)
ck("the whole-image path still reads it", "حفظ" in whole, whole[:60])

print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
