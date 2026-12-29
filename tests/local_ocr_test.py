"""Local Arabic OCR: light/dark/small Pluma-like screenshots must read the Arabic text. Needs the tessdata_best files (OCR_TESSDATA or /tmp/tessbest)."""
import os, sys, time
D = os.environ.get("OCR_TESSDATA") or "/tmp/tessbest"
os.environ["OCR_TESSDATA"] = D; os.environ.setdefault("OCR_CACHE", "/tmp/oc-local-test")
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "..", "payload"))
import ocr_core as O
if not O.use_best_tessdata():
    print("SKIP: no tessdata_best in", D); sys.exit(0)
need = ["الحمد لله رب العالمين", "اتقوا الله", "فضل الصدق", "وكونوا مع الصادقين", "Hello world"]
res = []
for f in ("light14", "light18", "dark16", "small12"):
    t0 = time.time(); t, L = O.ocr_image(os.path.join(here, "img", f + ".png")); flat = " ".join(t.split())
    miss = [n for n in need if n not in flat]
    print(("OK   " if not miss else "FAIL ") + f, "%.1fs" % (time.time() - t0), "missing:", miss); res.append(not miss)
print("ALL OK" if all(res) else "SOME FAILED")
