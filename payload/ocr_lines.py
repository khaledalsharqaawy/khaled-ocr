#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ocr_lines: read a screen the way a person reads it.

Handing the whole screenshot to tesseract and trusting its page segmentation is what made Arabic screen
reading bad: the reading order came out scrambled and small text was fed to the recogniser at a size it
hates. Character recognition was never the weak part.

  1. flip a dark theme so the letters are dark on white
  2. cut the page into column strips on the gutters (runs of columns with no ink at all)
  3. inside a strip, cut the rows into single lines: each strip has its own line grid, so a sidebar can
     no longer pull the main text out of order
  4. split a line into blocks on wide gaps
  5. OCR each line alone, about 40 px tall, psm 7, with quiet space around it

Projections are computed with PIL's own resize (a box filter down to one row or one column), so this
needs nothing beyond Pillow.
"""
import os, re, subprocess, sys

AR_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
LINE_TARGET = 46          # text height in px as handed to tesseract
GUTTER_MIN = 22           # px of empty columns that count as a gutter


def _pil():
    from PIL import Image, ImageOps, ImageFilter
    return Image, ImageOps, ImageFilter


def load_gray(path, invert_dark=True):
    """Grayscale, and a dark theme flipped so the letters are dark on white (what tesseract expects).
    The decision does not guess from brightness: ink is whichever side of the threshold holds fewer
    pixels, so a dark theme with a bright accent, or a light theme with a big picture, both come out right."""
    Image, ImageOps, _ = _pil()
    im = Image.open(path).convert("RGB")
    g = im.convert("L")
    return g


def otsu(hist):
    total = sum(hist)
    if not total:
        return 128
    sum_all = sum(i * n for i, n in enumerate(hist))
    sum_b = w_b = 0
    best, best_t = -1.0, 128
    for t in range(256):
        w_b += hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        sum_b += t * hist[t]
        m_b = sum_b / w_b
        m_f = (sum_all - sum_b) / w_f
        var = w_b * w_f * (m_b - m_f) ** 2
        if var > best:
            best, best_t = var, t
    return best_t


def _runs(flags, min_len=1, max_gap=0):
    out, start, gap = [], None, 0
    for i, v in enumerate(flags):
        if v:
            if start is None:
                start = i
            gap = 0
        elif start is not None:
            gap += 1
            if gap > max_gap:
                if i - gap - start + 1 >= min_len:
                    out.append((start, i - gap + 1))
                start, gap = None, 0
    if start is not None:
        end = len(flags) - gap
        if end - start >= min_len:
            out.append((start, end))
    return out


def _ink(gray, box, dilate=2):
    """Where the text is, independent of which side is the background.

    Edges rather than brightness: a screen can hold a light title bar over a dark page, so 'dark means
    ink' is wrong for half of it. Text strokes are the only thing with strong local contrast. The result
    is dilated so an outline becomes a solid stroke of the line's real height."""
    Image, _, ImageFilter = _pil()
    crop = gray.crop(box)
    edges = crop.filter(ImageFilter.FIND_EDGES)
    t = max(18, int(otsu(edges.histogram()) * 0.5))
    m = edges.point(lambda v: 255 if v > t else 0)
    for _ in range(max(0, dilate)):
        m = m.filter(ImageFilter.MaxFilter(3))
    return m


def _ink_solid(gray, box):
    """Ink inside one line, decided by that line's own polarity (light-on-dark or dark-on-light)."""
    Image, _, _ = _pil()
    crop = gray.crop(box)
    hist = crop.histogram()
    t = otsu(hist)
    if sum(hist[:t]) > sum(hist[t:]):
        crop = crop.point(lambda v: 255 if v > t else 0)      # dark background: bright pixels are the letters
    else:
        crop = crop.point(lambda v: 255 if v < t else 0)
    return crop


def row_profile(mask):
    """How much ink each row holds, as a list of 0..255 means."""
    if mask.height == 0:
        return []
    small = mask.resize((1, mask.height), 1)      # 1 = BOX
    return list(small.tobytes())


def col_profile(mask):
    if mask.width == 0:
        return []
    small = mask.resize((mask.width, 1), 1)
    return list(small.tobytes())


def _strips(mask, W):
    cols = col_profile(mask)
    gutters = _runs([c == 0 for c in cols], min_len=GUTTER_MIN, max_gap=0)
    if not gutters:
        return [(0, W)]
    out, cur = [], 0
    for (g0, g1) in gutters:
        if g0 > cur:
            out.append((cur, g0))
        cur = g1
    if cur < W:
        out.append((cur, W))
    return [s for s in out if s[1] - s[0] > 3]


def find_blocks(gray):
    """Text blocks as rectangles: columns first, then single lines inside each column."""
    W, H = gray.size
    if W < 8 or H < 8:
        return []
    mask = _ink(gray, (0, 0, W, H))
    blocks = []
    for (sx0, sx1) in _strips(mask, W):
        strip = mask.crop((sx0, 0, sx1, H))
        rows = row_profile(strip)
        if not rows or not max(rows):
            continue
        thr = max(2, int(max(rows) * 0.06))
        bands = _runs([v > thr for v in rows], min_len=4, max_gap=1)
        heights = sorted(b[1] - b[0] for b in bands) or [1]
        med = heights[len(heights) // 2]
        split = []
        for (y0, y1) in bands:
            if y1 - y0 > med * 1.9 and y1 - y0 > 14:
                inner = rows[y0:y1]
                cut = min(range(2, len(inner) - 2), key=lambda i: inner[i]) if len(inner) > 5 else None
                if cut:
                    split += [(y0, y0 + cut), (y0 + cut, y1)]
                    continue
            split.append((y0, y1))
        for (y0, y1) in split:
            h = y1 - y0
            if h < 5:
                continue
            line = _ink_solid(gray, (sx0, y0, sx1, y1))
            cols = col_profile(line)
            segs = _runs([c > 0 for c in cols], min_len=2, max_gap=max(4, h // 3))
            merged = []
            for s in segs:
                if merged and s[0] - merged[-1][1] < max(8, int(h * 0.9)):
                    merged[-1] = (merged[-1][0], s[1])
                else:
                    merged.append((s[0], s[1]))
            for (x0, x1) in merged:
                if x1 - x0 >= 4:
                    blocks.append({"x0": sx0 + x0, "x1": sx0 + x1, "y0": y0, "y1": y1})
    return blocks


def group_columns(blocks):
    """Blocks sharing a vertical strip are one column; columns are read top first, then widest first."""
    cols = []
    for b in sorted(blocks, key=lambda b: (b["y0"], b["x0"])):
        placed = False
        for c in cols:
            overlap = min(c["x1"], b["x1"]) - max(c["x0"], b["x0"])
            narrow = min(c["x1"] - c["x0"], b["x1"] - b["x0"]) or 1
            if overlap > 0.45 * narrow:
                c["x0"] = min(c["x0"], b["x0"])
                c["x1"] = max(c["x1"], b["x1"])
                c["y1"] = max(c["y1"], b["y1"])
                c["blocks"].append(b)
                placed = True
                break
        if not placed:
            cols.append({"x0": b["x0"], "x1": b["x1"], "y0": b["y0"], "y1": b["y1"], "blocks": [b]})
    cols.sort(key=lambda c: (c["y0"] // 50, -(c["x1"] - c["x0"]), -c["x1"]))
    out = []
    for c in cols:
        out.extend(sorted(c["blocks"], key=lambda b: (b["y0"], -b["x1"])))
    return out


def ocr_block(gray, b, lang="ara+eng", tesseract="tesseract", extra_env=None, psm=7, binar=False):
    Image, ImageOps, _ = _pil()
    h = max(1, b["y1"] - b["y0"])
    pad = max(3, int(h * 0.35))
    crop = gray.crop((max(0, b["x0"] - pad), max(0, b["y0"] - pad),
                      min(gray.width, b["x1"] + pad), min(gray.height, b["y1"] + pad)))
    hist = crop.histogram()
    th = otsu(hist)
    if sum(hist[:th]) > sum(hist[th:]):        # this line sits on a dark background
        crop = ImageOps.invert(crop)
    if binar:
        t = otsu(crop.histogram())
        crop = crop.point(lambda v: 0 if v < t else 255)
    # scale by the text height, not by the padded crop: 14 px text padded to a 27 px crop was being
    # handed to tesseract untouched, which is exactly the size it reads worst
    f = max(1, min(4, int(round(float(LINE_TARGET) / float(h)))))
    if f > 1:
        crop = crop.resize((crop.width * f, crop.height * f), Image.LANCZOS)
    crop = ImageOps.expand(crop, border=max(6, crop.height // 2), fill=255)   # quiet space around the line
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix="ko-line-", suffix=".png")
    os.close(fd)
    crop.save(tmp)
    env = dict(os.environ)
    if extra_env:
        env.update(extra_env)
    try:
        r = subprocess.run([tesseract, tmp, "stdout", "-l", lang, "--psm", str(psm)],
                           capture_output=True, text=True, env=env, timeout=60)
        return " ".join(r.stdout.split())
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def read(path, lang="ara+eng", tesseract="tesseract", extra_env=None, binar=False, workers=4):
    """Returns (text with one line per block, blocks). Lines are recognised in parallel."""
    gray = load_gray(path)
    blocks = group_columns(find_blocks(gray))
    if not blocks:
        return "", []
    texts = [None] * len(blocks)
    if workers > 1 and len(blocks) > 2:
        try:
            import concurrent.futures
            with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(blocks))) as ex:
                futs = {ex.submit(ocr_block, gray, b, lang, tesseract, extra_env, 7, binar): i
                        for i, b in enumerate(blocks)}
                for fu, i in futs.items():
                    try:
                        texts[i] = fu.result()
                    except Exception:
                        texts[i] = ""
        except Exception:
            texts = [None] * len(blocks)
    if any(t is None for t in texts):
        for i, b in enumerate(blocks):
            if texts[i] is None:
                try:
                    texts[i] = ocr_block(gray, b, lang=lang, tesseract=tesseract, extra_env=extra_env, binar=binar)
                except Exception:
                    texts[i] = ""
    lines = [t for t in texts if t]
    return "\n".join(lines), blocks


if __name__ == "__main__":
    p = sys.argv[1]
    env = {"TESSDATA_PREFIX": os.environ.get("OCR_TESSDATA", "/tmp/tessbest")}
    txt, blocks = read(p, extra_env=env, binar="--binar" in sys.argv)
    print("%d blocks" % len(blocks), file=sys.stderr)
    print(txt)
