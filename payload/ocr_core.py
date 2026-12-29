#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Khaled OCR: capture screen / active window / clipboard image / file, OCR with tesseract (ara+eng), speak."""
import base64, json, os, re, shutil, struct, subprocess, sys, threading, time, tempfile, urllib.error, urllib.parse, urllib.request

CONF_DIR = os.environ.get("OCR_CONF") or os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "khaled-ocr")
CACHE_DIR = os.environ.get("OCR_CACHE") or os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "khaled-ocr")
LAST_TXT = os.path.join(CACHE_DIR, "last.txt")
LOG_FILE = os.path.join(CACHE_DIR, "ocr.log")
AR_RE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]")
IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tif", ".tiff", ".webp")
TR_HOME = os.path.expanduser("~/.local/share/khaled-translator/bin")
import ocr_env as _env


def log(*a):
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(time.strftime("%F %T ") + scrub(" ".join(str(x) for x in a)) + "\n")
        if os.path.getsize(LOG_FILE) > 200000:
            os.replace(LOG_FILE, LOG_FILE + ".1")
    except Exception:
        pass


_env.configure(cache_dir=CACHE_DIR, logger=log, notify=lambda m: speak(m, False), cancel_check=lambda: cancelled())

ERR_FILE = os.path.join(CACHE_DIR, "last_error.txt")


def record_error(text):
    """Keeps the last problem in a file he can show: khaled-ocr last-error."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(ERR_FILE, "w", encoding="utf-8") as f:
            f.write(time.strftime("%F %T ") + text + "\n")
    except Exception:
        pass
    log("ERROR", text[:2000])


class Heartbeat(object):
    """While a slow online step runs, say now and then (local voice) that it is still working, so silence never looks like a hang."""
    def __init__(self, msg="لسه شغال، استنى شوية", every=20, first=12):
        self.ev, self.msg, self.every, self.first = threading.Event(), msg, every, first
        self.t = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        w = self.first
        while not self.ev.wait(w):
            speak(self.msg)
            w = self.every

    def __enter__(self):
        self.t.start()
        return self

    def __exit__(self, *a):
        self.ev.set()


def _which(x):
    p = shutil.which(x)
    if p:
        return p
    q = os.path.expanduser("~/.local/bin/" + x)
    return q if os.path.exists(q) else None


def _run(cmd, timeout=10, inp=None):
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout, input=inp, stdin=None if inp else subprocess.DEVNULL)
        return r.returncode, r.stdout, r.stderr
    except Exception as e:
        return 1, b"", str(e).encode()


# ------------------------------------------------------------------ speech (Auto TTS picks the Arabic or English voice by script)
def _runs(text):
    """Split into (lang, text) runs by script; digits and symbols join the neighbouring run (same idea as Auto TTS)."""
    toks = text.split()
    cls = []
    for t in toks:
        cls.append("ar" if AR_RE.search(t) else ("en" if re.search(r"[A-Za-z]", t) else None))
    last = None
    for i, c in enumerate(cls):
        if c is None:
            cls[i] = last
        else:
            last = c
    nxt = None
    for i in range(len(cls) - 1, -1, -1):
        if cls[i] is None:
            cls[i] = nxt
        else:
            nxt = cls[i]
    runs = []
    for t, c in zip(toks, cls):
        c = c or "ar"
        if runs and runs[-1][0] == c:
            runs[-1][1].append(t)
        else:
            runs.append((c, [t]))
    return [(c, " ".join(ts)) for c, ts in runs]


def _speak_espeak_runs(text, wait=False):
    """Fallback voice only (Auto TTS missing): one run after another, each in its own language."""
    script = ("#espeak-runs\nimport subprocess,sys,json\n"
              "for l,t in json.load(sys.stdin):\n"
              " subprocess.run(['timeout','120','espeak-ng','-v',l,'--',t],stdin=subprocess.DEVNULL)\n")
    try:
        p = subprocess.Popen([sys.executable, "-c", script], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        p.stdin.write(json.dumps(_runs(text)).encode("utf-8")); p.stdin.close()
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            with open(AI_PID, "w") as f:
                f.write(str(p.pid))
        except Exception:
            pass
        if wait:
            p.wait()
        return True
    except Exception as e:
        log("espeak runs failed", e)
        return False



# ------------------------------------------------------------------ cancel token: Escape / close / a new shortcut cancels everything in flight, in every process
CANCEL_FILE = os.path.join(CACHE_DIR, "cancel.ts")
VOICE_NOTE = os.path.join(CACHE_DIR, "voice_note.txt")
OP_TOKEN = [""]
_RESP = []                                   # the open Gemini replies of this process, closed on cancel


def _cancel_token():
    try:
        with open(CANCEL_FILE) as f:
            return f.read().strip()
    except Exception:
        return ""


def begin_op():
    """A new operation starts now. Whatever cancel token is on disk at this moment is old news; only a NEW token (written by Escape,
    close, or a new shortcut in any process) cancels it. A token, not a clock, so a VM clock jump or a stale file can never mute speech."""
    OP_TOKEN[0] = _cancel_token()


def cancelled():
    return _cancel_token() != OP_TOKEN[0]


def note_voice(text):
    """Why the voice fell back (quota, slow, no player...): the window shows it in its status line."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(VOICE_NOTE, "w", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass


begin_op()                                   # every process starts with a clean baseline


def cancel_all():
    """Writes the token (other processes see it), closes the in-flight request, then silences every voice."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(CANCEL_FILE, "w") as f:
            f.write("%d-%d" % (os.getpid(), time.time_ns()))
    except Exception:
        pass
    for r in list(_RESP):
        try:
            r.close()
        except Exception:
            pass
    stop_speech()


def speak(text, wait=False, ai=False):
    """ai=True marks real content (a reading, description or answer): it uses the Gemini voice when he chose `set-voice ai`.
    Short notices always use the local Auto TTS voices."""
    text = (text or "").strip()
    if not text:
        return False
    if cancelled():
        log("speak skipped: cancelled by Escape/close/new shortcut")
        return False
    if ai and load_conf().get("voice") == "ai" and gemini_key():
        if tts_all_cooling():
            log("ai voice skipped: every Gemini voice model is in cooldown, using the local voice")
            n = _notice_once()
            if n:
                text = n + ". " + text          # one single utterance, so the daemon never cuts the notice or the text
        elif _speak_ai(text, wait):
            return True
    if _which("spd-say"):
        if _speak_spd(text, wait):
            return True
    tts = _which("auto-tts")
    if tts:
        cmd = ["timeout", "600", tts, "speak"]
    elif _which("espeak-ng"):
        return _speak_espeak_runs(text, wait)
    else:
        return False
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        p.stdin.write(text.encode("utf-8")); p.stdin.close()
        if wait:
            p.wait()
        return True
    except Exception as e:
        log("speak failed", e)
        return False


def _speak_spd(text, wait=False):
    """speech-dispatcher through PATH: the wrapper in /usr/local/bin/spd-say sends it to whatever engine the
    session is using now (Orca's), so the reading comes out in his own voice instead of espeak.
    No -o and no -l: those are what pin it to espeak-ng whatever the desktop is set to."""
    exe = _which("spd-say")
    if not exe:
        return False
    txt = text if not text.lstrip().startswith("-") else " " + text
    cmd = [exe] + (["--wait"] if wait else []) + ["--", txt]
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
        if wait:
            p.wait()
        return True
    except Exception as e:
        log("spd-say failed", e)
        return False


def stop_speech():
    _kill_ai()
    try:
        os.remove(PAUSE_FILE)
    except Exception:
        pass
    spd = _which("spd-say")
    if spd:
        _run([spd, "-C"], 5)
    tts = _which("auto-tts")
    if tts:
        _run([tts, "stop"], 5)
    _run(["pkill", "-u", str(os.getuid()), "-x", "espeak-ng"], 3)


# ------------------------------------------------------------------ optional AI voice (Gemini TTS, same models and voice as Documents To Audio)
GEMINI_TTS_MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts", "gemini-3.1-flash-tts-preview", "gemini-2.5-flash-preview-tts", "gemini-2.5-pro-preview-tts"]
DEFAULT_TTS_VOICE = "Sadachbia"
AI_PID = os.path.join(CACHE_DIR, "ai_speak.pid")


def toggle_voice():
    """Cycles the voice local <-> AI and returns (new, sentence to speak and show). Never switches to AI without a key."""
    c = load_conf()
    cur = c.get("voice") if c.get("voice") in ("ai", "local") else "local"
    new = "local" if cur == "ai" else "ai"
    if new == "ai" and not gemini_key():
        return "local", "الصوت الذكي محتاج مفتاح جوجل. اكتب في التيرمنال: khaled-ocr set-key. لسه الصوت العادي."
    c["voice"] = new
    save_conf(c)
    if new == "ai":
        extra = " بس الحد المجاني بتاعه خلص دلوقتي، فهيقرا بالصوت العادي لحد ما يرجع." if tts_all_cooling() else ""
        return "ai", "الصوت الذكي شغال." + extra
    return "local", "الصوت العادي شغال."


def tts_voice():
    v = str(load_conf().get("gemini_voice") or DEFAULT_TTS_VOICE)
    return v if re.fullmatch(r"[A-Za-z]{3,20}", v) else DEFAULT_TTS_VOICE


def _pcm_from_reply(data, mime):
    rate = 24000
    m = re.search(r"rate=(\d+)", mime or "")
    if m:
        rate = int(m.group(1))
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        pos = 12
        while pos + 8 <= len(data):
            cid, size = data[pos:pos + 4], struct.unpack("<I", data[pos + 4:pos + 8])[0]
            body = pos + 8
            if cid == b"fmt ":
                rate = struct.unpack("<I", data[body + 4:body + 8])[0]
            elif cid == b"data":
                end = body + size if size and body + size <= len(data) else len(data)
                return data[body:end][:(end - body) // 2 * 2], rate
            pos = body + size + (size & 1)
        raise OcrError("ملف الصوت اللي رجع من جوجل ناقص")
    return data[:len(data) // 2 * 2], rate


_TTS_DEAD = set()



KEYISH = re.compile(r"(AIza[0-9A-Za-z_\-]{6,}|sk-[A-Za-z0-9_\-]{8,}|gsk_[A-Za-z0-9]{8,}|[A-Za-z0-9_\-]{32,})")


def mask_key(k):
    k = (k or "").strip()
    return (k[:4] + "…" + k[-4:]) if len(k) >= 12 else "…"


def scrub(text):
    """Any long token that could be a key is masked before it reaches a message, a log or the screen."""
    def rep(m):
        t = m.group(0)
        return mask_key(t) if len(t) >= 12 else t
    try:
        return KEYISH.sub(rep, str(text))
    except Exception:
        return str(text)


def clean_key(text):
    """Whatever got pasted: one usable key and how many were in there. Handles newlines, spaces and quotes."""
    raw = (text or "").replace("\r", "\n").replace("\u00a0", " ")
    parts = []
    for line in raw.split("\n"):
        line = line.strip()
        if line.lower().startswith("export "):
            line = line[7:].strip()
        for piece in line.replace(",", " ").replace(";", " ").split():
            if "=" in piece:                      # KEY=value or a full env line
                piece = piece.rsplit("=", 1)[1]
            piece = piece.strip().strip("'\"`").strip()
            looks_like_var = re.fullmatch(r"[A-Z][A-Z0-9_]*_[A-Z0-9_]+", piece) is not None
            if piece and len(piece) >= 8 and piece.lower() != "export" and not looks_like_var:
                parts.append(piece)
    return (parts[0] if parts else ""), len(parts)


def key_shape_ok(k, name=None):
    """Gemini keys look like AIza + 35 characters. Other providers just need one long token."""
    k = (k or "").strip()
    if not k or " " in k or "\n" in k:
        return False
    if (name or provider_name()) == "gemini":
        return re.fullmatch(r"AIza[0-9A-Za-z_\-]{35}", k) is not None
    return len(k) >= 12


def key_fp(key=None):
    """Last 4 characters only: enough to tell two keys apart in the log, nothing more."""
    k = (key if key is not None else load_key()) or ""
    return "…" + k[-4:] if len(k) >= 8 else "(بدون مفتاح)"


def quota_info(e):
    """Reads Google's error reply: (message, quota ids like ...PerDay/PerMinute, retry delay in seconds or None)."""
    try:
        err = json.loads(e.read().decode("utf-8", "replace")).get("error", {})
    except Exception:
        return "", [], None
    ids, retry = [], None
    for d in err.get("details", []) or []:
        for v in d.get("violations", []) or []:
            ids.append(str(v.get("quotaId") or v.get("quotaMetric") or ""))
        rd = d.get("retryDelay")
        if rd:
            try:
                retry = float(str(rd).rstrip("s"))
            except ValueError:
                pass
    return err.get("message", ""), [i for i in ids if i], retry


def cool_for_429(ids, retry):
    """How long to leave a model alone after a 429: a daily limit = hours, a per-minute limit = a minute or what Google says."""
    j = " ".join(ids).lower()
    if "perday" in j or "daily" in j:
        return 21600
    if retry:
        return int(min(max(retry + 2, 10), 900))
    if "perminute" in j:
        return 70
    return 300                       # unknown kind of limit: look again soon instead of silencing the AI voice for half an hour


def _tts_order(models):
    """Models worth trying now: skip the ones that recently failed (quota, missing, slow); put the one that last worked fast first."""
    base = list(models or GEMINI_TTS_MODELS)
    hd = health_load()
    live = [m for m in base if m not in _TTS_DEAD and not health_dead("tts:" + m, hd)]
    if not live:
        return base[:1]                  # everything looks dead: one try on the first, never loop through all
    good = sorted([m for m in live if (hd.get("tts:" + m) or {}).get("ok_ts") and not (hd.get("tts:" + m) or {}).get("fail")],
                  key=lambda m: hd["tts:" + m].get("avg") or 99)
    return good + [m for m in live if m not in good]


def tts_gemini(text, key, voice, models=None, deadline=8):
    """One chunk -> (pcm16 mono, rate). Tries the TTS models in health order, all inside ONE hard deadline (seconds).
    Raises TtsSlow when the deadline passes, OcrError with the real reason otherwise."""
    last = "صوت جوجل مش متاح"
    t_begin = time.time()
    short429 = False
    if not models and tts_all_cooling():
        e = TtsSlow("الحد المجاني لصوت جوجل خلص"); e.quota = True
        raise e                          # no request at all: this chunk goes to the local voice, later chunks look again
    for m in _tts_order(models):
        left = deadline - (time.time() - t_begin)
        if left < 1.5:
            raise TtsSlow("صوت جوجل بطيء")
        body = {"contents": [{"parts": [{"text": text}]}],
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
        req = urllib.request.Request("%s/models/%s:generateContent" % (GEMINI_BASE, m), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
        t0 = time.time()
        try:
            j = _hard_call(req, left, time.time() + left, None, t0)
        except urllib.error.HTTPError as e:
            msg, ids, retry = quota_info(e)
            cool = cool_for_429(ids, retry) if e.code == 429 else None
            log("tts attempt: model=%s status=%s key=%s took=%.1fs quota=%s retry_after=%s cooldown=%ss msg=%s" % (m, e.code, key_fp(key), time.time() - t0, ",".join(ids) or "-", retry, cool, msg[:300]))
            if e.code in (400, 401, 403) and re.search(r"api.?key|unauthenticated", msg, re.I):
                raise OcrError("مفتاح جوجل مش مقبول")
            if e.code == 429 and cool and cool <= 900:
                short429 = True              # a per-minute style limit: only this chunk goes local, the AI voice tries again soon
            if e.code == 404:
                _TTS_DEAD.add(m)
            health_note("tts:" + m, False, "429" if e.code == 429 else "404" if e.code == 404 else "5xx" if e.code >= 500 else "net", time.time() - t0, cool)
            last = "الحد المجاني لصوت جوجل خلص" if e.code == 429 else ("صوت جوجل مش متاح دلوقتي (%s)" % e.code)
            continue
        except OcrError:
            raise
        except Exception as e:
            slow = "Timeout" in type(e).__name__ or "timed out" in str(e).lower()
            log("gemini tts net", m, type(e).__name__, "after %.1fs" % (time.time() - t0))
            health_note("tts:" + m, False, "timeout" if slow else "net", time.time() - t0)
            if slow:
                raise TtsSlow("صوت جوجل بطيء")
            last = "ما قدرتش أوصل لصوت جوجل. اتأكد من الإنترنت"
            continue
        for cand in j.get("candidates", []) or []:
            if str(cand.get("finishReason") or "").upper() == "MAX_TOKENS":
                last = "جوجل قطعت الصوت"
                continue
            for part in (cand.get("content") or {}).get("parts", []) or []:
                inl = part.get("inlineData") or part.get("inline_data")
                if inl and inl.get("data"):
                    health_note("tts:" + m, True, secs=time.time() - t0)
                    log("tts attempt: model=%s status=200 key=%s took=%.1fs chars=%d" % (m, key_fp(key), time.time() - t0, len(text)))
                    log("timing: tts %s chunk of %d chars in %.1fs" % (m, len(text), time.time() - t0))
                    return _pcm_from_reply(base64.b64decode(inl["data"]), inl.get("mimeType") or inl.get("mime_type") or "")
        last = "جوجل ما رجّعتش صوت"
    if short429 and "الحد المجاني" in last:
        e = TtsSlow(last); e.quota = True
        raise e
    raise OcrError(last)


def _ai_chunks(text, first=140, mx=900):
    sents = [x for x in re.split(r"(?<=[.!?\u061F\u061B;\u2026\n])\s+", text) if x.strip()]
    out, cur = [], ""
    for s_ in sents:
        lim = first if not out else mx
        while len(s_) > lim:                       # a very long line: cut at a space
            cut = s_.rfind(" ", 0, lim)
            cut = cut if cut > lim // 3 else lim
            if cur:
                out.append(cur); cur = ""
                lim = mx
            out.append(s_[:cut].strip()); s_ = s_[cut:].strip(); lim = mx
        if cur and len(cur) + len(s_) + 1 > lim:
            out.append(cur); cur = s_
        else:
            cur = (cur + " " + s_).strip()
    if cur:
        out.append(cur)
    return out


def _player(rate):
    if shutil.which("paplay"):
        return ["paplay", "--raw", "--rate=%d" % rate, "--format=s16le", "--channels=1", "--client-name=khaled-ocr"]
    if shutil.which("pw-play"):
        return ["pw-play", "--rate", str(rate), "--format", "s16", "--channels", "1", "-"]
    if shutil.which("aplay"):
        return ["aplay", "-q", "-t", "raw", "-r", str(rate), "-f", "S16_LE", "-c", "1"]
    return None


def run_ai_speak(text):
    return run_ai_chunks(iter(_ai_chunks(text)))


def run_ai_chunks(gen):
    """Runs in its own detached process. `gen` yields text chunks (all at once, or as they arrive from the vision stream).
    Generates the next chunk's audio while the current one plays. On any failure (quota, net, no player) it says so briefly
    and reads the REST (including chunks not yet arrived) with the local Auto TTS voices. Returns the fallback reason or None."""
    import queue, signal
    st = {"paused": False, "p": None}

    def _pause(*_):
        st["paused"] = True
        try:
            if st["p"] and st["p"].poll() is None:
                st["p"].send_signal(signal.SIGSTOP)
        except Exception:
            pass

    def _resume(*_):
        st["paused"] = False
        try:
            if st["p"] and st["p"].poll() is None:
                st["p"].send_signal(signal.SIGCONT)
        except Exception:
            pass
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGUSR1, _pause)
        signal.signal(signal.SIGUSR2, _resume)
    key, voice = gemini_key(), tts_voice()
    begin_op()
    q = queue.Queue(maxsize=2)
    stop = threading.Event()
    t_start = time.time()

    def producer():
        n = 0
        for c in gen:
            if stop.is_set() or cancelled():
                q.put((None, None, None)); return
            if not c.strip():
                continue
            t0 = time.time()
            try:
                pcm = tts_gemini(c, key, voice)
            except TtsSlow as e:
                quota = getattr(e, "quota", False)
                log("timing: Gemini voice %s for this chunk, reading it with the local voice" % ("in quota cooldown" if quota else "too slow"))
                note_voice("الحد المجاني للصوت الذكي خلص دلوقتي فقريت بالصوت العادي" if quota else "الصوت الذكي اتأخر أكتر من 8 ثواني فقريت جزء بالصوت العادي")
                n += 1
                q.put(("local", "quota" if quota else None, c)); continue
            except OcrError as e:
                q.put((None, str(e), " ".join([c] + [x for x in gen]))); return
            except Exception:
                q.put((None, "فشل صوت جوجل", " ".join([c] + [x for x in gen]))); return
            if n == 0:
                log("timing: first text chunk reached the voice helper at +%.1fs, its audio was ready %.1fs later (Gemini TTS)" % (t0 - t_start, time.time() - t0))
            n += 1
            q.put((pcm, None, c))
        q.put((None, None, None))
    threading.Thread(target=producer, daemon=True).start()
    first_play = True
    while True:
        pcm, err, c = q.get()
        if cancelled():
            stop.set(); return "cancelled"
        if pcm == "local":                          # this chunk was too slow online: local voice reads it, the next ones try AI again
            nt = _notice_once() if err == "quota" else ""
            speak((nt + ". " + c) if nt else c, wait=True)
            continue
        if pcm is None:
            stop.set()
            if err:
                log("ai voice fallback:", err)
                note_voice("الصوت الذكي مش شغال (%s) فقريت بالصوت العادي" % err)
                speak("%s. هكمل بالصوت العادي. %s" % (err, c), wait=True)
            return err
        data, rate = pcm
        cmd = _player(rate)
        if not cmd:
            stop.set()
            note_voice("مفيش برنامج تشغيل صوت للصوت الذكي فقريت بالصوت العادي")
            speak("مفيش برنامج تشغيل صوت. هكمل بالصوت العادي. " + " ".join([c] + [x for x in gen]), wait=True)
            return "no player"
        while st["paused"]:                        # paused between chunks: wait here
            time.sleep(0.2)
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        st["p"] = p
        if first_play:
            first_play = False
            log("timing: first audio started playing at +%.1fs after the voice helper began" % (time.time() - t_start))
        try:
            p.stdin.write(data); p.stdin.close()
        except Exception:
            pass
        p.wait()


def _stdin_chunks():
    """Chunks sent by the streaming reader, separated by the byte 0x1e, until stdin closes."""
    buf = b""
    while True:
        d = os.read(0, 65536)
        if not d:
            break
        buf += d
        while b"\x1e" in buf:
            part, buf = buf.split(b"\x1e", 1)
            yield part.decode("utf-8", "replace")
    if buf.strip():
        yield buf.decode("utf-8", "replace")


class StreamSpeaker(object):
    """Starts the AI voice on the first sentence while the vision model is still writing. on_text(delta) is called by the stream."""
    def __init__(self, on_first=None):
        self.buf, self.p, self.started, self.failed, self.n = "", None, False, False, 0
        self.on_first = on_first

    @staticmethod
    def wanted():
        return load_conf().get("voice") == "ai" and bool(gemini_key()) and not tts_all_cooling()

    def _take(self, final):
        b = self.buf
        if not final:
            head = b.strip().upper()
            if len(head) < 8 or head.startswith("NO_TEXT"):
                return []
        elif b.strip().upper().startswith("NO_TEXT"):
            self.buf = ""
            return []
        out = []
        lim_min = 20 if self.n == 0 else 120
        while True:
            m = None
            for mm in re.finditer(r"[.!?\u061F\u061B;\u2026]\s|\n", b):
                if mm.end() >= lim_min:
                    m = mm
                    break
            if m is None and len(b) > 900:
                cut = b.rfind(" ", 0, 900)
                m = re.compile(".").match(b, cut if cut > 200 else 900)
            if m is None:
                break
            out.append(b[:m.end()]); b = b[m.end():]
            self.n += 1
            lim_min = 120
            if not final:
                break
        self.buf = b
        if final and self.buf.strip():
            out.append(self.buf); self.buf = ""
        return [x for x in out if x.strip()]

    def _send(self, chunk):
        if self.failed or cancelled():
            return
        try:
            if self.p is None:
                stop_speech()
                try:
                    os.remove(PAUSE_FILE)
                except Exception:
                    pass
                os.makedirs(CACHE_DIR, exist_ok=True)
                cli = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocr_cli.py")
                self.p = subprocess.Popen([sys.executable, cli, "ai-speak-stream"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                          stderr=subprocess.DEVNULL, start_new_session=True)
                with open(AI_PID, "w") as f:
                    f.write(str(self.p.pid))
                self.started = True
                log("timing: voice started on the first text chunk (%d chars)" % len(chunk))
                if self.on_first:
                    self.on_first()
            self.p.stdin.write(_strip_md(chunk).encode("utf-8") + b"\x1e"); self.p.stdin.flush()
        except Exception as e:
            log("stream speaker failed", e)
            self.failed = True

    def on_text(self, delta):
        if cancelled():
            raise OcrError("اتلغى")
        self.buf += delta
        for c in self._take(False):
            self._send(c)

    def finish(self):
        for c in self._take(True):
            self._send(c)
        try:
            if self.p:
                self.p.stdin.close()
        except Exception:
            pass

    @property
    def spoke(self):
        return self.started and not self.failed


def _speak_ai(text, wait=False):
    """Detached helper process so the window never blocks; stop_speech kills it."""
    if cancelled():
        return True
    try:
        _kill_ai()
        try:
            os.remove(PAUSE_FILE)
        except Exception:
            pass
        os.makedirs(CACHE_DIR, exist_ok=True)
        cli = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocr_cli.py")
        p = subprocess.Popen([sys.executable, cli, "ai-speak"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        p.stdin.write(text.encode("utf-8")); p.stdin.close()
        with open(AI_PID, "w") as f:
            f.write(str(p.pid))
        if wait:
            p.wait()
        return True
    except Exception as e:
        log("ai speak launch failed", e)
        return False


def ai_helper_pid(only_ai=False):
    """pid of the running AI-voice helper, or None (checks the process really is the helper, so a reused pid is never touched)."""
    try:
        with open(AI_PID) as f:
            pid = int(f.read().strip())
        with open("/proc/%d/cmdline" % pid, "rb") as c:
            cl = c.read()
            if b"ai-speak" not in cl and b"espeak-runs" not in cl:
                return None
        if only_ai and b"ai-speak" not in cl:
            return None
        with open("/proc/%d/stat" % pid) as f:
            if f.read().split(") ")[-1].split()[0] == "Z":
                return None
        return pid
    except Exception:
        return None


def _kill_ai():
    """Stops the helper and its player (same process group), even when they are paused. No leftovers."""
    import signal
    pid = ai_helper_pid()
    if pid:
        for sig in (signal.SIGCONT, signal.SIGTERM):
            try:
                os.killpg(pid, sig)
            except Exception:
                pass
        for _ in range(10):
            time.sleep(0.05)
            if ai_helper_pid() is None:
                break
        else:
            try:
                os.killpg(pid, signal.SIGKILL)
            except Exception:
                pass
    try:
        os.remove(AI_PID)
    except Exception:
        pass


PAUSE_FILE = os.path.join(CACHE_DIR, "ai_paused")


def pause_toggle():
    """AI voice: pause or resume right where it is. Returns 'paused', 'resumed' or None when no AI voice is running."""
    import signal
    pid = ai_helper_pid(True)
    if not pid:
        spd = _which("spd-say")
        if spd:
            try:
                if os.path.exists(PAUSE_FILE):
                    _run([spd, "-R"], 5); os.remove(PAUSE_FILE); return "resumed"
                _run([spd, "-P"], 5)
                open(PAUSE_FILE, "w").close()
                return "paused"
            except Exception:
                return None
        return None
    try:
        if os.path.exists(PAUSE_FILE):
            os.kill(pid, signal.SIGUSR2); os.remove(PAUSE_FILE); return "resumed"
        os.kill(pid, signal.SIGUSR1)
        open(PAUSE_FILE, "w").close()
        return "paused"
    except Exception:
        return None


# ------------------------------------------------------------------ capture (all return a PNG path or raise)
class OcrError(Exception):
    pass


class TtsSlow(OcrError):
    """The Gemini voice did not answer inside the hard deadline: the caller reads this chunk with the local voice and goes on."""


def _tmp_png():
    os.makedirs(CACHE_DIR, exist_ok=True)
    fd, p = tempfile.mkstemp(suffix=".png", prefix="cap-", dir=CACHE_DIR)
    os.close(fd)
    return p


ACTIVE_INFO = {}          # id/name of the window the last capture targeted, when the session tells us


def capture_screen(window=False, allow_ask=True):
    """Screenshot through whichever backend this session offers (see ocr_env). Returns a PNG path."""
    try:
        p = _env.capture(window=window, allow_ask=allow_ask)
    except _env.CaptureError as e:
        raise OcrError(str(e))
    ACTIVE_INFO.clear()
    ACTIVE_INFO.update(_env.LAST.get("active") or {})
    return p


def capture_fell_back():
    """True when a window-only grab was not possible and the whole screen was read instead."""
    return bool(_env.LAST.get("fell_back_to_screen"))


def capture_backend():
    return _env.LAST.get("backend") or "?"


def window_note():
    """The sentence to say when a window-only grab had to become a whole-screen grab."""
    return _env.fallback_note_ar()


def clipboard_targets():
    return _env.clipboard_targets()


def clipboard_image_or_file():
    """A path to an image: a clipboard bitmap, or a file copied in the file manager. None if neither."""
    return _env.clipboard_image_or_file()


# ------------------------------------------------------------------ OCR
def langs_available():
    exe = _which("tesseract")
    if not exe:
        return []
    rc, out, _ = _run([exe, "--list-langs"], 10)
    return [l.strip() for l in out.decode().splitlines()[1:] if l.strip()]


def _prepare(path):
    """Upscale small captures (screen text is tiny) and return a PNG path."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file(path)
        w, h = pb.get_width(), pb.get_height()
        f = 3 if w * h < 700 * 500 else (2 if w * h < 2200 * 1300 else 1)
        if f > 1:
            pb = pb.scale_simple(w * f, h * f, GdkPixbuf.InterpType.HYPER)
        out = _tmp_png()
        pb.savev(out, "png", [], [])
        return out
    except Exception as e:
        log("prepare failed", e)
        return path


def _negate(path):
    out = _tmp_png()
    try:
        from PIL import Image, ImageOps
        im = Image.open(path).convert("RGB")
        ImageOps.invert(im).save(out)
        return out
    except Exception:
        pass
    if _which("convert"):
        rc, _, _ = _run(["convert", path, "-negate", out], 30)
        if rc == 0:
            return out
    return None


def _tess(path, langs, psm):
    exe = _which("tesseract")
    rc, out, err = _run([exe, path, "stdout", "-l", langs, "--psm", str(psm)], 120)
    if rc != 0:
        log("tesseract rc", rc, err[:200])
        raise OcrError("tesseract فشل")
    return out.decode("utf-8", "replace")


def clean(text):
    text = text.replace("\f", "\n")
    text = re.sub(r"[\u200e\u200f\u202a-\u202e]", "", text)
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in text.splitlines()]
    out, blank = [], 0
    for l in lines:
        if not l or not re.search(r"\w", l, re.U):
            blank += 1
            if blank == 1 and out:
                out.append("")
            continue
        blank = 0
        out.append(l)
    return "\n".join(out).strip()


def score(t):
    return len(re.findall(r"\w", t, re.U))


TESS_BEST = (os.environ.get("OCR_TESSDATA") or
             os.path.join(os.environ.get("KO_HOME") or os.path.expanduser("~/.local/share/khaled-ocr"), "tessdata"))


def use_best_tessdata():
    """The installer downloads the 'best' (more accurate, slower) Arabic and English models here. Used when both files are complete."""
    try:
        if all(os.path.getsize(os.path.join(TESS_BEST, l + ".traineddata")) > 5000000 for l in ("ara", "eng")):
            os.environ["TESSDATA_PREFIX"] = TESS_BEST
            return True
    except Exception:
        pass
    return False


def _tess_words(path, langs, psm):
    """Runs tesseract with word confidences. Returns (text rebuilt line by line, score). Score rewards confident words and punishes doubtful ones."""
    import csv, io
    exe = _which("tesseract")
    rc, out, err = _run([exe, path, "stdout", "-l", langs, "--psm", str(psm), "-c", "tessedit_create_tsv=1"], 120)
    if rc != 0:
        log("tesseract rc", rc, err[:200])
        raise OcrError("tesseract فشل")
    lines, tops, score = {}, {}, 0.0
    for c in csv.reader(io.StringIO(out.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        if len(c) < 12 or c[0] != "5" or not c[11].strip():
            continue
        try:
            conf = float(c[10])
        except ValueError:
            continue
        if conf < 0:
            continue
        w = c[11].strip()
        lines.setdefault((c[2], c[3], c[4]), []).append(w)
        tops.setdefault((c[2], c[3], c[4]), []).append(int(c[7]))
        if len(w) >= 2:
            score += conf / 100.0 * len(w) if conf >= 60 else -0.5 * len(w)
    res, prev, ly = [], None, None
    for k in sorted(lines, key=lambda k: min(tops[k])):         # top to bottom, like the eye (tesseract orders by block)
        y = min(tops[k])
        if prev is not None and (k[:2] != prev[:2]) and y - ly > 0:
            res.append("")
        res.append(" ".join(lines[k])); prev, ly = k, y
    return "\n".join(res), score


def _variants(path):
    """Candidate images: original upscaled, and grayscale with auto contrast (dark themes are inverted to dark-on-light)."""
    from PIL import Image, ImageOps
    base = Image.open(path)
    w, h = base.size
    f = 3 if w * h < 700 * 500 else (2 if w * h < 2200 * 1300 else 1)
    while f > 1 and max(w, h) * f > 4200:
        f -= 1
    def sized(im):
        return im.resize((im.width * f, im.height * f), Image.LANCZOS) if f > 1 else im
    g = base.convert("L")
    hist = g.histogram(); mean = sum(i * n for i, n in enumerate(hist)) / float(w * h)
    dark = mean < 110
    if dark:
        g = ImageOps.invert(g)
    g = ImageOps.autocontrast(g, cutoff=1)
    out = []
    for name, im, psm in (("color", base.convert("RGB"), 3), ("gray", g, 3), ("gray-block", g, 6)):
        p = _tmp_png(); sized(im).save(p); out.append((name, p, psm))
    log("ocr: image %dx%d, scale x%d, %s background, %d candidates" % (w, h, f, "dark" if dark else "light", len(out)))
    return out, dark


LINE_MIN_BLOCKS = 3       # 3 lines or more means a screen/document: read it line by line


def ocr_lines_read(path, langs=None):
    """Read a screen the way a person reads it: find the lines, order them, recognise each one alone.
    Returns (text, lang) or (None, None) when the picture is not a multi-line one."""
    best_data = use_best_tessdata()
    try:
        import ocr_lines as L
        t0 = time.time()
        txt, blocks = L.read(path, lang=langs or "ara+eng", tesseract=_which("tesseract"))
        if len(blocks) < LINE_MIN_BLOCKS or not txt.strip():
            log("lines: only %d blocks, using the whole-image path" % len(blocks))
            return None, None
        log("timing: line ocr %.1fs, %d lines, data=%s" % (time.time() - t0, len(blocks),
                                                           "best" if best_data else "standard"))
        LAST_INFO["ocr_local"] = "lines(%d)" % len(blocks)
        return clean(txt), langs or "ara+eng"
    except Exception as e:
        log("line ocr failed", type(e).__name__, e)
        return None, None


def ocr_image(path, langs=None):
    if not _which("tesseract"):
        raise OcrError("tesseract مش متثبت. شغّل المثبّت تاني.")
    t, L2 = ocr_lines_read(path, langs)
    if t is not None:
        return t, L2
    best_data = use_best_tessdata()
    have = langs_available()
    want = [l for l in (langs or "ara+eng").split("+") if l in have]
    if not want:
        raise OcrError("ملفات لغة tesseract ناقصة (ara وeng).")
    L = "+".join(want)
    t0 = time.time()
    try:
        cands, dark = _variants(path)
    except Exception as e:                    # no Pillow: the old simple path
        log("ocr variants failed", type(e).__name__, e)
        prep = _prepare(path)
        return clean(_tess(prep, L, 3)), L
    results = []
    with __import__("concurrent.futures").futures.ThreadPoolExecutor(max_workers=3) as ex:
        futs = [(n, ex.submit(_tess_words, p, L, psm)) for n, p, psm in cands]
        for n, fu in futs:
            try:
                t, sc = fu.result()
                results.append((sc, n, t))
            except OcrError:
                pass
    if not results:
        raise OcrError("tesseract فشل")
    results.sort(key=lambda r: -r[0])
    if results[0][0] < 25:                    # very little found: sparse layout on the best picture, and the opposite polarity
        try:
            from PIL import Image, ImageOps
            alt = _tmp_png(); g = Image.open(cands[1][1]); (g if dark else ImageOps.invert(g.convert("L"))).save(alt)
            for name, p, psm in (("sparse", cands[1][1], 11), ("inverted", alt, 3)):
                t, sc = _tess_words(p, L, psm)
                results.append((sc, name, t))
            results.sort(key=lambda r: -r[0])
        except Exception as e:
            log("ocr extra pass failed", type(e).__name__)
    log("timing: local ocr %.1fs, data=%s, picked %s, scores %s" % (time.time() - t0, "best" if best_data else "standard", results[0][1], ", ".join("%s=%.0f" % (n, sc) for sc, n, _ in results)))
    LAST_INFO["ocr_local"] = results[0][1]
    return clean(results[0][2]), L


LAST_IMAGE_FILE = os.path.join(CONF_DIR, "last-image.json")


def save_last_image(path):
    """Keeps the last picture he read, so he can ask about it again without capturing anything."""
    try:
        ext = os.path.splitext(path)[1].lower() or ".png"
        if ext not in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"):
            ext = ".png"
        os.makedirs(CACHE_DIR, exist_ok=True)
        keep = os.path.join(CACHE_DIR, "last-image" + ext)
        if os.path.abspath(path) != os.path.abspath(keep):
            import shutil
            shutil.copyfile(path, keep)
        with open(LAST_IMAGE_FILE, "w", encoding="utf-8") as f:
            json.dump({"path": keep, "from": path, "ts": time.time()}, f)
        return keep
    except Exception as e:
        log("could not keep the last image:", e)
        return path


def last_image():
    """Path of the last picture, or '' if there is none."""
    try:
        with open(LAST_IMAGE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        p = d.get("path") or ""
        if p and os.path.exists(p):
            return p
    except Exception:
        pass
    return ""


_LAST_QA = {}


def ask_last(question, on_text=None):
    """A question about the last picture, with the earlier questions on it still in context."""
    q = (question or "").strip()
    if not q:
        raise OcrError("اكتب سؤالك الأول عن الصورة")
    path = last_image()
    if not path:
        raise OcrError("مفيش صورة محفوظة. اقرا صورة أو خد لقطة شاشة الأول (Ctrl+Alt+5 أو 6 أو 7)، وبعدها اسأل.")
    if not key_needed_ok():
        raise OcrError("السؤال على الصورة محتاج مفتاح لـ %s. اكتب: khaled-ocr set-key" % provider_label())
    qa = _LAST_QA.get(path)
    if qa is None:
        qa = QA(path)
        _LAST_QA.clear()
        _LAST_QA[path] = qa
    return qa.ask(q, on_text=on_text)


def save_last(text):
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(LAST_TXT, "w", encoding="utf-8") as f:
        f.write(text)


def load_last():
    try:
        with open(LAST_TXT, encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def cleanup_cache(keep=6):
    try:
        fs = sorted((os.path.join(CACHE_DIR, f) for f in os.listdir(CACHE_DIR) if f.startswith("cap-")), key=os.path.getmtime)
        for f in fs[:-keep]:
            os.unlink(f)
    except Exception:
        pass


def default_engine():
    """Smart reading is the default; the local engine is the hidden fallback that only steps in when smart fails."""
    e = load_conf().get("ocr_engine")
    if e in ("gemini", "tesseract"):
        return e
    return "gemini" if key_needed_ok() else "tesseract"


def read_mode():
    """'smart' reads with the Gemini vision model, 'local' reads with tesseract on this machine. Local is the default."""
    return "smart" if default_engine() == "gemini" else "local"


def set_read_mode(mode):
    """Returns (mode_now, message). Smart without a key is refused, with the reason, instead of failing at read time."""
    mode = "smart" if mode in ("smart", "ai", "gemini") else "local"
    if mode == "smart" and not key_needed_ok():
        return read_mode(), ("القراية الذكية محتاجة مفتاح لـ %s. اكتب: khaled-ocr set-key. هفضل على القراية المحلية لحد ما تضيفه."
                             % provider_label())
    c = load_conf()
    c["ocr_engine"] = "gemini" if mode == "smart" else "tesseract"
    save_conf(c)
    if mode == "smart":
        lab = provider_label()
        extra = "" if provider_kind() == "gemini" else " (الصوت مع المزود ده بيبقى الصوت المحلي)"
        return "smart", ("القراية الذكية شغالة بمزود %s: النص بيتقري بموديل رؤية هناك، والصورة بتطلع لسيرفراتهم. "
                         "لو النت قطع أو الحد خلص بيرجع للقراية المحلية لوحده ويقولك.%s" % (lab, extra))
    return "local", "القراية المحلية شغالة: بدون إنترنت، والصورة ما بتطلعش من جهازك."


def toggle_read():
    return set_read_mode("local" if read_mode() == "smart" else "smart")


def compare_read(path, do_print=True):
    """Same picture through both engines, so the difference can be measured instead of guessed."""
    out = {"path": path}
    t0 = time.time()
    try:
        txt, L = ocr_image(path)
        out["local"] = {"ok": True, "text": txt, "secs": round(time.time() - t0, 1), "lang": L}
    except Exception as e:
        out["local"] = {"ok": False, "error": str(e), "secs": round(time.time() - t0, 1)}
    t0 = time.time()
    try:
        txt = ocr_online(path)
        out["smart"] = {"ok": True, "text": txt, "secs": round(time.time() - t0, 1),
                        "model": TIMING.get("model", "?")}
    except Exception as e:
        out["smart"] = {"ok": False, "error": str(e), "secs": round(time.time() - t0, 1)}
    if do_print:
        for k, name in (("local", "المحلي (tesseract)"), ("smart", "الذكي (%s)" % provider_label())):
            r = out[k]
            print("== %s: %s في %.1f ثانية، %d حرف" % (
                name, "شغال" if r.get("ok") else "فشل: " + str(r.get("error"))[:120],
                r.get("secs", 0), len(r.get("text", ""))))
            if r.get("ok"):
                print(r["text"][:1200])
            print()
    return out


FALLBACK_FLAG = os.path.join(CONF_DIR, ".fallback-said")


def _fallback_notice(do_speak):
    """Says the fallback reason aloud once, then stays quiet about it: he should not hear the same line every time."""
    try:
        day = time.strftime("%Y-%m-%d")
        said = open(FALLBACK_FLAG, encoding="utf-8").read().strip() if os.path.exists(FALLBACK_FLAG) else ""
        first = said != day
        if first:
            os.makedirs(CONF_DIR, exist_ok=True)
            open(FALLBACK_FLAG, "w", encoding="utf-8").write(day)
    except Exception:
        first = True
    if first and do_speak:
        speak("القراية الذكية مش شغالة دلوقتي، هقرا محليًا. هقولك تاني لما ترجع.", False)
    return first


NO_KEY_FLAG = os.path.join(CONF_DIR, ".no-key-said")


def _no_key_notice(do_speak):
    """Once: tells him why the reading is local, and what to type. Repeats the next day at most."""
    try:
        day = time.strftime("%Y-%m-%d")
        said = open(NO_KEY_FLAG, encoding="utf-8").read().strip() if os.path.exists(NO_KEY_FLAG) else ""
        if said == day:
            return False
        os.makedirs(CONF_DIR, exist_ok=True)
        open(NO_KEY_FLAG, "w", encoding="utf-8").write(day)
    except Exception:
        pass
    if do_speak:
        speak("مفيش مفتاح للقراية الذكية، فهقرا محليًا دلوقتي. تحط المفتاح مرة واحدة بـ khaled-ocr set-key.", False)
    return True



def proxy_env():
    """The proxy variables a Python program picks up by itself. An unreachable one makes every call fail instantly."""
    out = []
    for k in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "no_proxy", "NO_PROXY"):
        v = (os.environ.get(k) or "").strip()
        if v:
            out.append("%s=%s" % (k, v))
    return out


def net_reason(e):
    """One short line: what actually went wrong, in words he can act on, plus the raw exception name."""
    import socket, ssl
    r = e
    if isinstance(e, urllib.error.URLError) and getattr(e, "reason", None) is not None:
        r = e.reason
    raw = scrub("%s: %s" % (type(r).__name__, str(r)[:110].replace("\n", " ")))
    if isinstance(r, socket.gaierror):
        why = "الاسم مش بيتحل (DNS)"
    elif isinstance(r, ssl.SSLError):
        why = "مشكلة في شهادة الأمان (SSL)"
    elif isinstance(r, ConnectionRefusedError):
        why = "الخادم رفض الاتصال"
    elif isinstance(r, (TimeoutError, socket.timeout)):
        why = "بطيء ومردّش في الوقت"
    elif isinstance(r, ConnectionResetError):
        why = "الاتصال اتقطع"
    elif isinstance(r, OSError) and getattr(r, "errno", None) in (101, 113):
        why = "مفيش طريق للشبكة"
    else:
        why = "خطأ في الاتصال"
    px = proxy_env()
    if px:
        why += " (في بروكسي في البيئة: %s)" % "، ".join(px[:2])
    return "%s [%s]" % (why, raw)


def net_report():
    """A short, honest network check: name, TCP, HTTPS, status and time. Speaks the verdict."""
    import socket, ssl, time as _t
    name, spec = provider()
    base = provider_base()
    host, port, scheme = "", 443, "https"
    try:
        u = urllib.parse.urlsplit(base)
        host = u.hostname or ""
        scheme = (u.scheme or "https").lower()
        port = u.port or (80 if scheme == "http" else 443)
    except Exception:
        pass
    lines = ["المزود: %s" % provider_label(), "العنوان: %s" % (base or "(فاضي)")]
    px = proxy_env()
    lines.append("بروكسي في البيئة: " + ("، ".join(px) if px else "مفيش"))
    verdict = ""
    if not host:
        lines.append("ما قدرتش أقرا اسم الخادم من العنوان")
        verdict = "العنوان غلط"
    else:
        t0 = _t.time()
        try:
            infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
            ips = sorted({i[4][0] for i in infos})
            lines.append("DNS: تمام في %.0f مِلي ثانية، %s" % ((_t.time() - t0) * 1000, "، ".join(ips[:3])))
        except Exception as e:
            lines.append("DNS: فشل — " + net_reason(e))
            verdict = "الاسم مش بيتحل، غالبًا مفيش إنترنت أو DNS واقع"
        if not verdict:
            t0 = _t.time()
            try:
                with socket.create_connection((host, port), timeout=8):
                    lines.append("TCP على %d: تمام في %.0f مِلي ثانية" % (port, (_t.time() - t0) * 1000))
            except Exception as e:
                lines.append("TCP على %d: فشل — %s" % (port, net_reason(e)))
                verdict = "مفيش اتصال بالخادم"
        if not verdict:
            key = load_key()
            if provider_kind() == "gemini":
                url = "%s/models/%s" % (base, (provider_models() or DEFAULT_MODELS)[0])
            else:
                url = base + "/models"
            req = urllib.request.Request(url, headers=({"x-goog-api-key": key} if provider_kind() == "gemini" and key
                                                       else {"Authorization": "Bearer " + key} if key else {}))
            t0 = _t.time()
            try:
                with urllib.request.urlopen(req, timeout=15) as r:
                    lines.append("HTTPS: رد %s في %.1f ثانية" % (r.status, _t.time() - t0))
                    verdict = "الشبكة سليمة" + ("، والمفتاح اترفض" if r.status in (401, 403) else "، والمفتاح شغال")
            except urllib.error.HTTPError as e:
                lines.append("HTTPS: رد %s في %.1f ثانية" % (e.code, _t.time() - t0))
                verdict = {401: "الشبكة سليمة والمفتاح مرفوض", 403: "الشبكة سليمة والمفتاح مش مسموح",
                           404: "الشبكة سليمة والموديل مش موجود", 429: "الشبكة سليمة والحد خلص"}.get(
                    e.code, "الشبكة سليمة والخادم رد %s" % e.code)
            except Exception as e:
                lines.append("HTTPS: فشل — " + net_reason(e))
                verdict = "الشبكة مش مكملة للخادم"
    lines.append("النتيجة: " + verdict)
    txt = "\n".join(lines)
    speak("نتيجة فحص الشبكة: " + verdict, False)
    return txt


def read_image(path, do_speak=True, engine=None):
    try:
        r = _read_image(path, do_speak, engine)
    except Exception as e:                      # never die silently: keep the reason, say it, let the caller show a window
        import traceback
        record_error("read_image failed: " + traceback.format_exc())
        msg = "حصلت مشكلة وأنا بقرا الصورة: %s. اكتب khaled-ocr last-error وابعت اللي يظهر." % type(e).__name__
        if do_speak:
            speak(msg)
        return {"ok": False, "error": msg}
    if not r.get("ok"):
        record_error("read failed: " + str(r.get("error")))
    return r


def _read_image(path, do_speak=True, engine=None):
    """OCR + speak. Gemini vision first when chosen (default with a key), tesseract as the offline fallback. Says which one worked and why not."""
    save_last_image(path)
    engine = engine or default_engine()
    text, L, err, note, streamed = "", "", None, "", False
    first_fallback = False
    if engine == "tesseract" and not key_needed_ok():
        _no_key_notice(do_speak)
    if engine == "gemini":
        try:
            hb = Heartbeat("لسه بقرا بالذكاء الاصطناعي، استنى شوية")
            sp = StreamSpeaker(on_first=hb.ev.set) if (do_speak and StreamSpeaker.wanted()) else None
            try:
                with hb:
                    text, L = ocr_online(path, on_text=sp.on_text if sp else None), "gemini"
            finally:
                if sp:
                    sp.finish()
            streamed = bool(sp and sp.spoke)
            note = "\n\nمعلومات تقنية: القراءة بالذكاء الاصطناعي (%s)%s." % (LAST_INFO.get("model", "gemini"),
                    (" بعد ما نماذج تانية فشلت: " + "، ".join(LAST_INFO.get("tried", []))) if LAST_INFO.get("tried") else "")
            if LAST_INFO.get("truncated"):
                note += " تنبيه: النص اتقطع قبل ما يخلص."
        except OcrError as e:
            err = e
            log("online ocr failed, using tesseract:", e)
    if cancelled():
        return {"ok": False, "error": "اتلغى", "cancelled": True}
    if not text:
        try:
            text, L = ocr_image(path)
        except OcrError as e:
            if do_speak:
                speak(str(e))
            return {"ok": False, "error": str(e) + (" | " + str(err) if err else "")}
        if err is not None:
            note = "\n\nمعلومات تقنية: القراءة بالذكاء الاصطناعي فشلت (%s) فاتقرا بالطريقة العادية من غير نت، ودقتها أقل خصوصًا في العربي." % err
            first_fallback = _fallback_notice(do_speak)
    if not text:
        msg = "ما لقيتش نص في الصورة"
        if do_speak:
            speak(msg)
        return {"ok": False, "error": msg, "text": ""}
    if cancelled():
        return {"ok": False, "error": "اتلغى", "cancelled": True}
    save_last(text)
    shown = text + note
    if do_speak and not streamed:
        stop_speech()
        speak(("لاحظ: القراءة الذكية مش شغالة، قراءة محلية. " if (err is not None and first_fallback) else "") + text, ai=True)
    eng = provider_name() if L == "gemini" else "tesseract"
    return {"ok": True, "text": shown, "raw": text, "langs": L, "engine": eng, "fallback_reason": str(err) if err else ""}


# ------------------------------------------------------------------ optional translation through khaled-translator
def translate_text(text):
    """Uses the installed khaled-translator (its providers and settings). Returns (result, dst) or raises."""
    if not os.path.isdir(TR_HOME):
        raise OcrError("مترجم خالد مش متثبت")
    if TR_HOME not in sys.path:
        sys.path.insert(0, TR_HOME)
    import td_core as T
    conf = T.load_conf()
    text = text.strip()[:6000]
    src = T.detect_lang(text)
    dst = T.quick_target(src, conf)
    res, pid, note = T.translate(text, src, dst, conf.get("provider", "auto"), conf)
    T.save_last({"ok": True, "src": src, "dst": dst, "text": text, "result": res, "provider": pid, "note": note})
    return res, dst


# ------------------------------------------------------------------ image description (Gemini vision, user's own key)
import base64, urllib.request, urllib.error

KEY_FILE = os.path.join(CONF_DIR, "gemini.key")
CONF_FILE = os.path.join(CONF_DIR, "config.json")
DTA_KEY = os.path.expanduser("~/.config/documents-to-audio/gemini.key")
GEMINI_BASE = os.environ.get("OCR_GEMINI_BASE") or "https://generativelanguage.googleapis.com/v1beta"
# free-tier models that accept images (checked on ai.google.dev pricing page); tried in order, next one on 404/429/5xx
DEFAULT_MODELS = ["gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash", "gemini-3-flash-preview", "gemini-4-hydrogen", "gemini-3.1-flash-lite"]   # flash-lite first: the free tier gives it far more requests a day than flash

# ---------- providers: Google Gemini, or anything that speaks the OpenAI chat API ----------
# Each provider: kind (which transport), base URL, default model chain, env vars that may hold the key.
PROVIDERS = {
    "gemini":     {"kind": "gemini", "base": "https://generativelanguage.googleapis.com/v1beta",
                   "models": DEFAULT_MODELS, "env": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
                   "label": "جوجل Gemini"},
    "openai":     {"kind": "openai", "base": "https://api.openai.com/v1",
                   "models": ["gpt-4.1-mini", "gpt-4o-mini", "gpt-4o", "gpt-4.1"],
                   "env": ("OPENAI_API_KEY",), "label": "OpenAI"},
    "openrouter": {"kind": "openai", "base": "https://openrouter.ai/api/v1",
                   "models": ["google/gemini-3.6-flash", "openai/gpt-4o-mini", "qwen/qwen3-vl-235b-a22b-instruct"],
                   "env": ("OPENROUTER_API_KEY",), "label": "OpenRouter"},
    "groq":       {"kind": "openai", "base": "https://api.groq.com/openai/v1",
                   "models": ["meta-llama/llama-4-scout-17b-16e-instruct"],
                   "env": ("GROQ_API_KEY",), "label": "Groq"},
    "ollama":     {"kind": "openai", "base": "http://localhost:11434/v1",
                   "models": ["llava", "llama3.2-vision", "qwen2.5vl"],
                   "env": ("OLLAMA_API_KEY",), "label": "Ollama (على الجهاز)"},
}
DEFAULT_PROVIDER = "gemini"


def provider_name():
    """The chosen provider, lower-case. Default Gemini, so an old install keeps working unchanged."""
    p = (load_conf().get("provider") or DEFAULT_PROVIDER).strip().lower()
    return p if p in PROVIDERS else (p or DEFAULT_PROVIDER)


def provider():
    """(name, spec). An unknown name is treated as a custom OpenAI-compatible endpoint."""
    n = provider_name()
    return n, PROVIDERS.get(n) or {"kind": "openai", "base": "", "models": [], "env": (n.upper().replace("-", "_") + "_API_KEY",), "label": n}


def provider_kind():
    return provider()[1]["kind"]


def provider_base():
    c = load_conf()
    return (c.get("provider_base") or provider()[1]["base"] or "").rstrip("/")


def provider_models():
    """Explicit single model wins, then the configured chain, then the provider defaults."""
    c = load_conf()
    one = (c.get("provider_model") or "").strip()
    if one:
        return [one]
    return c.get("models") or provider()[1]["models"] or []


def provider_label():
    return provider()[1].get("label") or provider_name()


def key_file_for(name):
    return KEY_FILE if name == DEFAULT_PROVIDER else os.path.join(CONF_DIR, "keys", name + ".key")


def key_source(name=None):
    """('file'|'env'|None, detail): where the key in use actually came from, so doctor can say it out loud."""
    name = name or provider_name()
    fp = key_file_for(name)
    try:
        with open(fp, encoding="utf-8") as f:
            if f.read().strip():
                return "file", fp
    except Exception:
        pass
    for v in (PROVIDERS.get(name) or {}).get("env", (name.upper().replace("-", "_") + "_API_KEY",)):
        if (os.environ.get(v) or "").strip():
            return "env", v
    return None, ""


def load_key(name=None):
    """The key for the chosen provider: its own file first, then the provider's environment variables."""
    name = name or provider_name()
    fp = key_file_for(name)
    try:
        with open(fp, encoding="utf-8") as f:
            k, _n = clean_key(f.read())
            if k:
                return k
    except Exception:
        pass
    for v in (PROVIDERS.get(name) or {}).get("env", (name.upper().replace("-", "_") + "_API_KEY",)):
        k = (os.environ.get(v) or "").strip()
        if k:
            return k
    return ""


def key_needed_ok():
    """A key is required everywhere except a model running on this machine (Ollama and the like)."""
    if load_key():
        return True
    b = provider_base()
    return provider_kind() == "openai" and ("localhost" in b or "127.0.0.1" in b or "0.0.0.0" in b)


def gemini_key():
    """The Gemini key on its own: the AI voice only exists at Google, whatever provider reads the screen."""
    return load_key("gemini")


def set_provider(name):
    """Returns (name_now, message). Unknown names are accepted as a custom OpenAI-compatible endpoint."""
    n = (name or "").strip().lower()
    if not n:
        return provider_name(), "اكتب اسم المزود: " + "، ".join(PROVIDERS)
    c = load_conf()
    c["provider"] = n
    c.pop("models", None)
    c.pop("provider_model", None)
    c.pop("provider_base", None)
    save_conf(c)
    reset_health("provider changed to " + n)
    spec = PROVIDERS.get(n)
    if spec is None:
        msg = ("المزود %s متسجل. حط عنوان الخدمة: khaled-ocr set-base https://... ثم المفتاح: khaled-ocr set-key "
               "ثم الموديل: khaled-ocr set-model اسم-الموديل" % n)
    else:
        msg = "المزود بقى %s (%s). الموديلات: %s" % (spec["label"], spec["base"], "، ".join(provider_models()[:3]))
        if not load_key():
            msg += " . ناقص المفتاح: khaled-ocr set-key"
    return n, msg


def set_provider_base(url):
    url = (url or "").strip()
    c = load_conf()
    if url:
        c["provider_base"] = url
    else:
        c.pop("provider_base", None)
    save_conf(c)
    reset_health("base changed")
    return "عنوان الخدمة بقى: " + (provider_base() or "(فاضي)")


def set_provider_model(model):
    model = (model or "").strip()
    c = load_conf()
    if model:
        c["provider_model"] = model
    else:
        c.pop("provider_model", None)
    save_conf(c)
    reset_health("model changed")
    return "الموديل بقى: " + (", ".join(provider_models()[:3]) or "(فاضي)")


def _to_openai_messages(contents, system=None):
    """Gemini-shaped contents in, OpenAI chat messages out: same picture, same words."""
    msgs = []
    if system:
        msgs.append({"role": "system", "content": system})
    for c in contents or []:
        texts, imgs = [], []
        for part in (c.get("parts") or []):
            if part.get("text"):
                texts.append(part["text"])
            d = part.get("inline_data") or part.get("inlineData")
            if d:
                imgs.append({"type": "image_url",
                             "image_url": {"url": "data:%s;base64,%s" % (d.get("mime_type") or d.get("mimeType"), d.get("data"))}})
        if imgs:
            content = [{"type": "text", "text": "\n".join(texts) or "اقرا الصورة"}] + imgs
        else:
            content = "\n".join(texts)
        msgs.append({"role": "assistant" if c.get("role") == "model" else "user", "content": content})
    return msgs


def _generate_openai(contents, system=None, models=None, maxout=8000, on_text=None, per=60):
    """One OpenAI-compatible call with model fallback. Same contract as _generate."""
    name, spec = provider()
    key = load_key()
    base = provider_base()
    if not base:
        raise OcrError("مفيش عنوان خدمة للمزود %s. اكتب: khaled-ocr set-base https://..." % name)
    if not key and "localhost" not in base and "127.0.0.1" not in base:
        raise OcrError("مفيش مفتاح للمزود %s. اكتب: khaled-ocr set-key" % spec.get("label", name))
    order = models or provider_models()
    if not order:
        raise OcrError("مفيش موديل متحدد للمزود %s. اكتب: khaled-ocr set-model اسم-الموديل" % name)
    msgs = _to_openai_messages(contents, system)
    tried, last = [], "فشل القراءة"
    t_end = time.time() + BUDGET
    for m in order:
        if cancelled():
            raise OcrError("اتلغى")
        if time.time() > t_end - 5:
            last = "الخدمة بطيئة أوي دلوقتي والوقت خلص"
            break
        body = {"model": m, "messages": msgs, "temperature": 0.2, "max_tokens": maxout}
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = "Bearer " + key
        if name == "openrouter":
            headers["HTTP-Referer"] = "https://github.com/khaled-ocr"
            headers["X-Title"] = "khaled-ocr"
        req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(), headers=headers)
        t0 = time.time()
        try:
            data = _hard_call(req, per, t_end, None, t0)
        except urllib.error.HTTPError as e:
            try:
                msg = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                msg = ""
            log("provider http: %s model=%s status=%s key=%s took=%.1fs msg=%s" % (name, m, e.code, key_fp(key), time.time() - t0, msg[:200]))
            if e.code in (401, 403):
                raise OcrError("المفتاح مش مقبول عند %s. اتأكد منه: khaled-ocr set-key" % spec.get("label", name))
            tried.append("%s: خطأ %s" % (m, e.code))
            health_note(m, False, "401" if e.code == 401 else "429" if e.code == 429 else "5xx", time.time() - t0)
            if e.code == 429:
                last = "الحد المجاني أو في الدقيقة خلص عند %s. جرّب بعد شوية." % spec.get("label", name)
            elif e.code == 404:
                last = "الموديل %s مش موجود عند %s" % (m, spec.get("label", name))
            else:
                last = "فشل القراءة (خطأ %s)" % e.code
            continue
        except OcrError:
            raise
        except Exception as e:
            slow = "timed out" in str(e).lower() or "Timeout" in type(e).__name__
            why = net_reason(e)
            log("provider net: %s model=%s %s" % (name, m, why))
            tried.append("%s: %s" % (m, why))
            health_note(m, False, "timeout" if slow else "net", time.time() - t0)
            last = ("النموذج بطيء ومردّش في الوقت: " + why) if slow else ("ما قدرتش أوصل لخدمة القراءة. " + why)
            continue
        try:
            txt = (data["choices"][0]["message"].get("content") or "").strip()
            if isinstance(txt, list):
                txt = "".join(x.get("text", "") for x in txt if isinstance(x, dict)).strip()
        except Exception:
            log("provider empty: %s %s" % (name, str(data)[:200]))
            tried.append("%s: ما رجعش كلام" % m)
            health_note(m, False, "empty", time.time() - t0)
            continue
        if txt:
            log("timing: %s/%s answered in %.1fs" % (name, m, time.time() - t0))
            TIMING.update({"model": "%s/%s" % (name, m), "vision_total": time.time() - t0, "ttft": None})
            health_note(m, True, secs=time.time() - t0)
            if on_text:
                try:
                    on_text(txt)
                except Exception:
                    pass
            return _strip_md(txt), "%s/%s" % (name, m), tried, "stop"
        tried.append("%s: رد فاضي" % m)
    log("gemini gave up: " + scrub(" | ".join(tried)))
    raise OcrError(last + (" | جرّبت %d موديل: %s" % (len(tried), tried[0]) if tried else ""))


WEAK_MODELS = ("lite",)
BUDGET = int(os.environ.get("OCR_GEMINI_BUDGET") or 120)   # seconds for all models together, then the offline fallback
LAST_INFO = {}

OCR_PROMPT = ("You are the OCR for a blind user who cannot see the screen or image. Read the ENTIRE image or screen and transcribe EVERY piece of text and EVERY number you can see, "
              "verbatim and in full: titles, menus, tabs, buttons, labels, fields and their values, links, table cells, chart labels, captions, footnotes, small and low-contrast text, text inside pictures. "
              "Keep each piece of text in the language and script it is written in (Arabic stays Arabic, English stays English); never translate, summarise, correct, skip or merge. "
              "Order: top to bottom; for each line follow its natural direction (right to left for Arabic). For tables read row by row, cell by cell. "
              "Put a blank line between separate areas (for example menu bar, main content, side panel, status bar). Write [unclear] where text cannot be read; never guess a number. "
              "Output only the text itself: no explanations, no markdown symbols. If there is truly no text, output exactly: NO_TEXT")
TRANSLATE_RULE = ("LANGUAGE OF THE ANSWER: if the text in the image is already Arabic, transcribe it as it is. "
                  "If it is in any other language, do not give the original: give a faithful Modern Standard Arabic translation of the meaning, "
                  "complete and in full, with nothing deleted, shortened, summarised, merged or explained. Keep numbers, names, codes, dates, prices and units exactly as written. "
                  "Keep [unclear] wherever the text cannot be read, and never guess a number.")
AS_IS_RULE = ("LANGUAGE OF THE ANSWER: return the text exactly as written, in its own language and script, with no translation at all.")


def read_out():
    """'ar' (default): anything not Arabic comes back translated. 'same': the original text, untouched."""
    return "same" if (load_conf().get("read_out") or "ar") == "same" else "ar"


def ocr_prompt(as_is=None):
    if as_is is None:
        as_is = read_out() == "same"
    return OCR_PROMPT + "\n\n" + (AS_IS_RULE if as_is else TRANSLATE_RULE)


AS_IS_WORDS = ("زي ما هي", "زي ما هو", "زي ماهي", "من غير ترجمة", "بدون ترجمة", "ما تترجمش", "مش عايز ترجمة",
               "as is", "as-is", "no translation", "don't translate", "dont translate", "original text")


def wants_as_is(text):
    t = (text or "").lower()
    return any(w in t for w in AS_IS_WORDS)


_AR_RULES = """أنت بتوصف لشخص كفيف بيعتمد على كلامك بس، فالدقة والتفصيل أهم من الاختصار. اكتب بالعربي المبسط. اتبع الشكل ده بالظبط وبالترتيب:


الوصف:
- جملة أو جملتين عن الصورة ككل: نوعها (صورة، تقرير، جدول، نتيجة تحليل، رسم بياني، نموذج، شاشة...) والمكان أو الموضوع.
- بعدها كل عنصر ظاهر بالترتيب من فوق لتحت ومن اليمين لليسار لو النص عربي: الأشخاص (ملامح، ملابس، وضعية)، الأشياء، الألوان، الأماكن، الجداول (عدد الأعمدة والصفوف وعناوينها)، الرسوم البيانية (النوع، المحاور، الاتجاه، القيم)، الأزرار والحقول والقوائم لو شاشة، العنصر اللي عليه التركيز لو واضح.

النص الظاهر:
- اكتب كل النص والأرقام الظاهرة في الصورة حرفيًا من غير ما تختصر أو تحذف أو تلخّص أو تصحّح: كل سطر، كل خلية جدول، كل رقم مع وحدته والمدى الطبيعي أو علامة (مرتفع/منخفض) لو مكتوبة، التواريخ، الأسماء، العناوين، الهوامش. في الجداول اقرأ كل صف كامل: اسم البند ثم القيمة ثم الوحدة ثم المدى الطبيعي. حافظ على لغة النص الأصلية (عربي أو إنجليزي).
- لو جزء مش واضح اكتب [غير واضح] مكانه. متخمّنش رقم.
- لو مفيش أي نص اكتب: لا يوجد نص ظاهر.

ممنوع تألف أي حاجة مش ظاهرة. لو مش متأكد قول إنك مش متأكد. من غير نجوم ولا رموز تنسيق. استخدم العنوانين "الوصف:" و"النص الظاهر:" كل واحد في سطر لوحده."""
_EN_RULES = """You are describing for a blind person who depends only on your words, so completeness and accuracy matter more than brevity. Use exactly this structure, in order:

Description:
- One or two sentences on the whole image: its type (photo, report, table, lab result, chart, form, screen...) and subject.
- Then every visible element in reading order, top to bottom (right to left for Arabic text): people (features, clothes, posture), objects, colours, places, tables (number of columns and rows and their headings), charts (type, axes, trend, values), buttons, fields and menus on a screen, and the focused element if clear.

Visible text:
- Transcribe ALL text and numbers visible, verbatim, with nothing summarised, skipped, merged or corrected: every line, every table cell, every number with its unit and reference range or high/low flag if shown, dates, names, headings, footnotes. For tables read each row in full: item, value, unit, reference range. Keep the original language of the text.
- Write [unclear] where something cannot be read. Never guess a number.
- If there is no text write: No visible text.

Never invent anything. Say when unsure. No markdown symbols or asterisks. Use the two headings "Description:" and "Visible text:" each on its own line."""
_SCREEN_AR = "\n\nالصورة دي لقطة شاشة كمبيوتر: في الوصف اذكر اسم البرنامج أو الموقع وكل العناصر التفاعلية (أزرار، قوائم، حقول، روابط، تبويبات) وحالتها."
_SCREEN_EN = "\n\nThis is a computer screenshot: in the description name the application or site and every interactive element (buttons, menus, fields, links, tabs) with its state."
PROMPTS = {
    ("ar", "image"): _AR_RULES,
    ("ar", "screen"): _AR_RULES + _SCREEN_AR,
    ("en", "image"): _EN_RULES,
    ("en", "screen"): _EN_RULES + _SCREEN_EN,
}


def load_conf():
    try:
        with open(CONF_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_conf(c):
    os.makedirs(CONF_DIR, exist_ok=True)
    with open(CONF_FILE, "w", encoding="utf-8") as f:
        json.dump(c, f, ensure_ascii=False, indent=1)


def save_key(k, name=None):
    """Stored only on this machine, mode 0600, one file per provider. Never printed, never in the zip."""
    name = name or provider_name()
    fp = key_file_for(name)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    os.chmod(CONF_DIR, 0o700)
    try:
        os.chmod(os.path.dirname(fp), 0o700)
    except Exception:
        pass
    one, n = clean_key(k)
    if not one:
        raise OcrError("المفتاح فاضي. اكتبه تاني.")
    tmp = fp + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(one + "\n")
    os.replace(tmp, fp)
    k = one
    os.chmod(fp, 0o600)
    reset_health("key saved for %s %s (%d in the input, kept the first)" % (name, key_fp(k), n))


def reset_health(why=""):
    """A new key: forget which models were dead or in cooldown and the once-only quota notice, so nothing stale mutes the new key."""
    for f in (HEALTH_FILE, NOTICE_FILE, VOICE_NOTE):
        try:
            os.remove(f)
        except OSError:
            pass
    _TTS_DEAD.clear()
    log("health cleared (%s)" % why)


def encode_image(path, maxside=1600, quality=92):
    """JPEG, longest side <= maxside, as base64. Smaller upload and faster answer."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf
        pb = GdkPixbuf.Pixbuf.new_from_file(path)
        w, h = pb.get_width(), pb.get_height()
        m = max(w, h)
        if m > maxside:
            f = maxside / float(m)
            pb = pb.scale_simple(max(1, int(w * f)), max(1, int(h * f)), GdkPixbuf.InterpType.BILINEAR)
        if pb.get_has_alpha():
            pb = pb.composite_color_simple(pb.get_width(), pb.get_height(), GdkPixbuf.InterpType.NEAREST, 255, 8, 0xFFFFFF, 0xFFFFFF)
        ok, buf = pb.save_to_bufferv("jpeg", ["quality"], [str(quality)])
        if ok:
            return base64.b64encode(buf).decode(), "image/jpeg"
    except Exception as e:
        log("encode via gdk failed", e)
    with open(path, "rb") as f:
        data = f.read()
    mime = "image/png" if path.lower().endswith(".png") else "image/jpeg"
    if len(data) > 15 * 1024 * 1024:
        raise OcrError("الصورة كبيرة أوي")
    return base64.b64encode(data).decode(), mime


def _strip_md(t):
    t = re.sub(r"(?m)^\s*#{1,6}\s*", "", t)
    t = re.sub(r"(?m)^\s*[\*\-•]\s+", "", t)
    t = t.replace("**", "").replace("__", "").replace("`", "")
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def _footer(model, tried, truncated):
    f = "\n\nمعلومات تقنية: النموذج المستخدم %s" % model
    if TIMING.get("vision_total") is not None:
        f += " (رد في %.1f ثانية%s)" % (TIMING["vision_total"], "، أول كلام بعد %.1f" % TIMING["ttft"] if TIMING.get("ttft") is not None else "")
    f += "."
    if tried:
        f += " نماذج أقوى اتجرّبت قبله وما نفعتش: %s." % "، ".join(tried)
    if any(w in model for w in WEAK_MODELS):
        f += " تنبيه: ده نموذج أخف وممكن يكون أقل دقة، خصوصًا في الأرقام. راجع الأرقام المهمة."
    if truncated:
        f += " تنبيه: الوصف اتقطع قبل ما يخلص."
    return f


TIMING = {}


def _hard_call(req, per, t_end, on_text, t0):
    """One HTTP call with a HARD deadline (urllib's timeout is per socket read, so a slow trickle can run for minutes).
    No answer text within `per` seconds, or more than 3x `per` in total, -> the call is abandoned and its socket closed.
    If text already arrived, the partial text is returned (STREAM_BROKEN). Cancel (Escape) also abandons it at once."""
    st = {"full": "", "text_at": None, "abort": False, "resp": None}
    box = {}
    sock_to = max(3, min(per, t_end - time.time()))

    def worker():
        try:
            with urllib.request.urlopen(req, timeout=sock_to) as r:
                st["resp"] = r
                _RESP.append(r)
                try:
                    if on_text:
                        box["data"] = _read_sse(r, on_text, t0, st)
                    else:
                        box["data"] = json.loads(r.read().decode("utf-8", "replace"))
                finally:
                    if r in _RESP:
                        _RESP.remove(r)
        except BaseException as e:
            box["err"] = e
    th = threading.Thread(target=worker, daemon=True)
    th.start()
    while th.is_alive():
        th.join(0.2)
        el = time.time() - t0
        late = (st["text_at"] is None and el > per) or el > min(per * 3, max(10, t_end - t0))
        if cancelled() or late:
            st["abort"] = True
            try:
                if st["resp"] is not None:
                    st["resp"].close()
            except Exception:
                pass
            if cancelled():
                raise OcrError("اتلغى")
            log("timing: hard deadline hit after %.0fs (limit %ds, text so far %d chars)" % (el, per, len(st["full"])))
            if st["full"]:
                return {"candidates": [{"finishReason": "STREAM_BROKEN", "content": {"parts": [{"text": st["full"]}]}}], "_ttft": st["text_at"]}
            raise TimeoutError("timed out")
    if "err" in box:
        raise box["err"]
    return box["data"]


def _read_sse(r, on_text, t0, st=None):
    """Reads a streamGenerateContent SSE reply, calls on_text(delta) for every piece of answer text. Returns a normal reply dict.
    If the stream breaks after some text arrived, the partial text is returned (finishReason STREAM_BROKEN)."""
    full, fin, pf, ttft = "", "", None, None
    try:
        for raw in r:
            if st is not None and st["abort"]:
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            try:
                obj = json.loads(line[5:])
            except ValueError:
                continue
            pf = obj.get("promptFeedback") or pf
            for cand in obj.get("candidates", []) or []:
                fin = cand.get("finishReason") or fin
                d = "".join(p.get("text", "") for p in (cand.get("content") or {}).get("parts", []) if not p.get("thought"))
                if d:
                    if ttft is None:
                        ttft = time.time() - t0
                    full += d
                    if st is not None:
                        st["full"], st["text_at"] = full, ttft
                    try:
                        on_text(d)
                    except Exception as e:
                        log("on_text failed", e)
    except Exception as e:
        if cancelled():
            raise OcrError("اتلغى")
        if not full:
            raise
        log("stream broke after %d chars: %s" % (len(full), type(e).__name__))
        fin = "STREAM_BROKEN"
    out = {"candidates": [{"finishReason": fin, "content": {"parts": [{"text": full}]}}] if full else [], "_ttft": ttft}
    if pf:
        out["promptFeedback"] = pf
    return out


HEALTH_FILE = os.path.join(CACHE_DIR, "model_health.json")
COOLDOWN = {"429": 1800, "404": 21600, "timeout": 600, "5xx": 300, "net": 120, "empty": 300}


def health_load():
    try:
        with open(HEALTH_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def health_note(model, ok, kind=None, secs=None, cool=None):
    """Remembers per model: last failure kind and time, average seconds of good answers."""
    try:
        d = health_load()
        h = d.setdefault(model, {})
        if ok:
            n = int(h.get("n", 0))
            h["avg"] = round(((h.get("avg") or 0) * n + secs) / (n + 1), 1)
            h["n"] = min(n + 1, 20)
            h["ok_ts"] = time.time()
            h.pop("fail", None); h.pop("cool", None)
        else:
            h["fail"] = kind
            h["fail_ts"] = time.time()
            h["fail_secs"] = round(secs, 1) if secs is not None else None
            h["cool"] = cool     # how long the failed attempt itself took
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(HEALTH_FILE, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


def health_dead(model, d=None):
    h = (d if d is not None else health_load()).get(model) or {}
    k = h.get("fail")
    return bool(k) and time.time() - h.get("fail_ts", 0) < (h.get("cool") or COOLDOWN.get(k, 300))


def _ago(sec):
    sec = int(sec)
    return "%d ثانية" % sec if sec < 90 else ("%d دقيقة" % (sec // 60) if sec < 5400 else "%d ساعة" % (sec // 3600))


def health_report():
    d = health_load()
    if not d:
        return "مفيش سجل لصحة النماذج لسه."
    out = []
    for m, h in sorted(d.items()):
        if h.get("ok_ts") and not h.get("fail"):
            st = "شغال، متوسط الرد %s ثانية" % h.get("avg")
        else:
            st = "آخر محاولة فشلت (%s) من %s (يعني من زمان، مش المدة)" % (h.get("fail"), _ago(time.time() - h.get("fail_ts", 0)))
            if h.get("fail_secs") is not None:
                st += "، والمحاولة نفسها خدت %s ثانية" % h.get("fail_secs")
            if health_dead(m, d):
                st += "، ومتخطي دلوقتي"
        out.append("%s: %s" % (m, st))
    return "\n".join(out)


def tts_all_cooling():
    """True when every Gemini voice model recently failed (quota, missing, slow): AI voice is skipped at once, no waiting."""
    hd = health_load()
    return all(health_dead("tts:" + m, hd) for m in GEMINI_TTS_MODELS)


NOTICE_FILE = os.path.join(CACHE_DIR, "voice_notice.ts")


def _notice_once():
    """Spoken once per half hour: the AI voice is paused because the free quota ran out. The reading itself goes on with the local voice."""
    try:
        if time.time() - os.path.getmtime(NOTICE_FILE) < 1800:
            return ""
    except OSError:
        pass
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        open(NOTICE_FILE, "w").close()
    except OSError:
        pass
    msg = "الصوت الذكي واقف دلوقتي لأن الحد المجاني خلص، هقرا بالصوت العادي"
    note_voice(msg)
    return msg


def _generate(contents, system=None, models=None, maxout=32000, on_text=None, think=None, per=60):
    """One Gemini call with model fallback. Returns (text, model, tried, finishReason). Raises OcrError with the real reason."""
    if provider_kind() != "gemini":
        return _generate_openai(contents, system=system, models=models, maxout=min(maxout, 8000),
                                on_text=on_text, per=per)
    key = gemini_key()
    if not key:
        raise OcrError("مفيش مفتاح لـ %s. اكتب في التيرمنال: khaled-ocr set-key" % provider_label())
    conf = load_conf()
    order = models or conf.get("models") or DEFAULT_MODELS
    think = think or conf.get("thinking")  # "high" / "medium" / "low" / None
    last = "فشل الوصف"
    tried = []
    t_end = time.time() + BUDGET
    hd = health_load()
    live = [x for x in order if not health_dead(x, hd)]
    skipped = [x for x in order if x not in live]
    if skipped:
        log("timing: skipping recently failed models:", ", ".join(skipped))
    order = live or order            # if every model looks dead, try them anyway
    if not live:
        skipped = []
    for m in order:
        if cancelled():
            raise OcrError("اتلغى")
        if time.time() > t_end - 5:
            tried.append("%s: الوقت خلص" % m)
            last = "الخدمة بطيئة أوي دلوقتي والوقت خلص"
            break
        for use_think in ((True, False) if think else (False,)):
            gc = {"temperature": 0.2, "maxOutputTokens": maxout}
            if use_think:
                gc["thinkingConfig"] = {"thinkingLevel": think}
            payload = {"contents": contents, "generationConfig": gc}
            if system:
                payload["systemInstruction"] = {"parts": [{"text": system}]}
            endpoint = ":streamGenerateContent?alt=sse" if on_text else ":generateContent"
            req = urllib.request.Request("%s/models/%s%s" % (GEMINI_BASE, m, endpoint), data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json", "x-goog-api-key": key})
            try:
                t0 = time.time()
                data = _hard_call(req, per, t_end, on_text, t0)
                if cancelled():
                    raise OcrError("اتلغى")
                log("timing: %s answered in %.1fs total%s" % (m, time.time() - t0, " (first text after %.1fs)" % data["_ttft"] if data.get("_ttft") is not None else ""))
                TIMING.update({"model": m, "vision_total": time.time() - t0, "ttft": data.get("_ttft")})
                health_note(m, True, secs=time.time() - t0)
            except urllib.error.HTTPError as e:
                msg, qids, qretry = quota_info(e)
                log("gemini http: model=%s status=%s key=%s took=%.1fs quota=%s retry_after=%s msg=%s" % (m, e.code, key_fp(key), time.time() - t0, ",".join(qids) or "-", qretry, msg[:300]))
                if use_think and e.code == 400:
                    continue  # this model does not take the thinking setting: retry it plainly
                if e.code in (400, 401, 403) and re.search(r"api.?key|unauthenticated|API_KEY", msg, re.I):
                    raise OcrError("مفتاح جوجل مش مقبول. اتأكد منه: khaled-ocr set-key")
                tried.append("%s: خطأ %s بعد %.0f ث" % (m, e.code, time.time() - t0))
                health_note(m, False, "429" if e.code == 429 else "404" if e.code == 404 else "5xx" if e.code >= 500 else "net", time.time() - t0,
                            cool_for_429(qids, qretry) if e.code == 429 else None)
                if e.code == 429:
                    last = "الحد المجاني اليومي أو في الدقيقة خلص. جرّب بعد شوية."
                elif e.code in (404, 500, 503):
                    last = "نموذج الوصف مش متاح دلوقتي"
                else:
                    last = "فشل الوصف (خطأ %s)" % e.code
                break
            except OcrError:
                raise
            except Exception as e:
                if cancelled():
                    raise OcrError("اتلغى")
                log("gemini net", m, type(e).__name__)
                slow = "timed out" in str(e).lower() or "Timeout" in type(e).__name__
                why = net_reason(e)
                tried.append("%s: %s بعد %.0f ث" % (m, why, time.time() - t0))
                health_note(m, False, "timeout" if slow else "net", time.time() - t0)
                last = ("النموذج بطيء ومردّش في الوقت: " + why) if slow else ("ما قدرتش أوصل لخدمة القراءة. " + why)
                break
            try:
                cand = data["candidates"][0]
                txt = "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought")).strip()
            except Exception:
                br = (data.get("promptFeedback") or {}).get("blockReason")
                last = "الخدمة رفضت وصف الصورة دي" if br else "ما رجعش وصف"
                log("gemini empty", m, str(data)[:200])
                tried.append("%s: ما رجعش وصف" % m)
                health_note(m, False, "empty", time.time() - t0)
                break
            if txt:
                return _strip_md(txt), m, tried, str(cand.get("finishReason", ""))
            tried.append("%s: رد فاضي" % m)
            break
    raise OcrError(last + (" (اتجرّب: " + "، ".join(tried) + ")" if tried else ""))


FAST_OCR_MODELS = ["gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-3.8-flash"]   # 3.5-flash-lite first: its free daily limit is much higher than flash (about 500 vs 20), so the day does not end early; 3.6 next, then 3.8 for quality; 3.8 once hung 380 s


def describe_image(path, lang="ar", kind="image", models=None, on_text=None):
    """Returns the description text. Raises OcrError with a plain Arabic message.
    kind 'ocr' uses the speed settings (fast models, low thinking, smaller upload); descriptions always keep full quality."""
    if not key_needed_ok():
        raise OcrError("مفيش مفتاح لـ %s. اكتب في التيرمنال: khaled-ocr set-key" % provider_label())
    lang = lang if lang in ("ar", "en") else "ar"
    conf = load_conf()
    fast = kind == "ocr" and conf.get("speed", "fast") == "fast"
    t0 = time.time()
    b64, mime = encode_image(path, 2000 if fast else 2600, 85 if fast else 92)
    t_enc = time.time() - t0
    prompt = ocr_prompt() if kind == "ocr" else PROMPTS[(lang, kind)]
    contents = [{"role": "user", "parts": [{"text": prompt}, {"inline_data": {"mime_type": mime, "data": b64}}]}]
    if models is None and fast:
        models = (conf.get("ocr_models") or FAST_OCR_MODELS) if provider_kind() == "gemini" else None
    LAST_INFO.clear()
    TIMING.clear()
    log("timing: image prepared for upload in %.1fs (%d KB)" % (t_enc, len(b64) * 3 // 4 // 1024))
    out, m, tried, fin = _generate(contents, models=models, on_text=on_text, think="low" if fast and not conf.get("thinking") else None, per=25 if kind == "ocr" else 60)
    LAST_INFO.update({"model": m, "tried": tried, "truncated": fin == "MAX_TOKENS" or fin == "STREAM_BROKEN"})
    if kind != "ocr":
        out += _footer(m, tried, fin == "MAX_TOKENS" or fin == "STREAM_BROKEN")
    return out


QA_SYSTEM = ("You are helping a blind person who cannot see the image or screen. The image is attached in the first message and you already described it. "
             "Answer the user's questions about THIS image accurately and completely. "
             "LANGUAGE RULES, follow strictly: (1) If he asks for a language, for example 'اقرا لي بالعربي', 'بالعربي', 'in Arabic', 'اقرا لي بالإنجليزي', 'بالانجليزي', 'in English', "
             "write the whole answer in that language: translate faithfully when the source text is in the other language, and keep that language for his next answers until he asks for another. "
             "(2) Otherwise reply in the language of his latest question (simple Egyptian-friendly Arabic if he writes Arabic, English if he writes English). "
             "(3) The spoken voice reads exactly your text, so never mix languages in a sentence beyond unavoidable names, codes and units. "
             "When he asks to read something (a table, a line, numbers), read it in full and verbatim, in order, never summarise or skip. "
             "If something is not visible or unclear say so, never guess a number. "
             "Plain text only, no markdown symbols or asterisks. Keep numbers with their units.")


class QA:
    """Follow-up questions on one image. Keeps the image and the whole conversation."""
    def __init__(self, path, first_text=""):
        self.b64, self.mime = encode_image(path, 2600)
        self.turns = []
        first = first_text.split("\n\nمعلومات تقنية:")[0].strip()
        self.first = first

    def ask(self, question, models=None, on_text=None):
        q = (question or "").strip()
        if not q:
            raise OcrError("اكتب سؤالك الأول")
        contents = [{"role": "user", "parts": [{"text": "Here is the image. Describe it."}, {"inline_data": {"mime_type": self.mime, "data": self.b64}}]}]
        if self.first:
            contents.append({"role": "model", "parts": [{"text": self.first}]})
        for role, t in self.turns:
            contents.append({"role": role, "parts": [{"text": t}]})
        directive = ""
        if wants_as_is(q):
            directive = ("Answer with the original text exactly as written, in its own language, with no translation. ")
        elif any(w in q.lower() for w in ("بالعربي", "بالعربى", "عربي", "in arabic")):
            directive = "Answer in Arabic, translating the meaning faithfully and completely. "
        contents.append({"role": "user", "parts": [{"text": directive + q}]})
        out, m, tried, fin = _generate(contents, system=QA_SYSTEM,
                                       models=models or load_conf().get("qa_models") or (FAST_OCR_MODELS if provider_kind() == "gemini" else None),
                                       on_text=on_text, per=30)
        self.turns += [("user", q), ("model", out)]
        if len(self.turns) > 40:
            self.turns = self.turns[-40:]
        LAST_INFO.clear()
        LAST_INFO.update({"model": m, "tried": tried, "truncated": fin == "MAX_TOKENS"})
        note = ""
        if tried or fin == "MAX_TOKENS" or any(w in m for w in WEAK_MODELS):
            note = _footer(m, tried, fin == "MAX_TOKENS")
        return out + note


def ocr_online(path, on_text=None):
    t = describe_image(path, "ar", "ocr", on_text=on_text)
    return "" if t.strip() == "NO_TEXT" else t


def describe_and_speak(path, lang="ar", kind="image", do_speak=True):
    try:
        hb = Heartbeat("لسه بوصف الصورة، استنى شوية")
        sp = StreamSpeaker(on_first=hb.ev.set) if (do_speak and StreamSpeaker.wanted()) else None
        try:
            with hb:
                text = describe_image(path, lang, kind, on_text=sp.on_text if sp else None)
        finally:
            if sp:
                sp.finish()
    except OcrError as e:
        if cancelled():
            return {"ok": False, "error": "اتلغى", "cancelled": True}
        record_error("describe failed: " + str(e))
        if do_speak:
            speak(str(e))
        return {"ok": False, "error": str(e)}
    except Exception as e:
        import traceback
        record_error("describe crashed: " + traceback.format_exc())
        msg = "حصلت مشكلة وأنا بوصف الصورة: %s. اكتب khaled-ocr last-error وابعت اللي يظهر." % type(e).__name__
        if do_speak:
            speak(msg)
        return {"ok": False, "error": msg}
    save_last(text)
    if do_speak and not (sp and sp.spoke):
        stop_speech()
        speak(text, ai=True)
    return {"ok": True, "text": text, "lang": lang, "kind": kind}
