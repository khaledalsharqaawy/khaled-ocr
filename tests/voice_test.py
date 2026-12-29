"""AI voice (Gemini TTS) + default AI OCR, against a fake Gemini server, fake paplay and fake auto-tts."""
import base64, json, os, stat, sys, tempfile, threading, http.server, time
T = tempfile.mkdtemp(); os.makedirs(T + "/bin"); os.makedirs(T + "/k")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
os.environ["PATH"] = T + "/bin:" + os.environ["PATH"]
def script(name, body):
    open(T + "/bin/" + name, "w").write("#!/bin/bash\n" + body); os.chmod(T + "/bin/" + name, 0o755)
script("paplay", 'echo "PLAY $* bytes=$(wc -c)" >> %s/k/played.txt\n' % T)
script("auto-tts", '[ "$1" = speak ] && echo "LOCAL: $(cat)" >> %s/k/local.txt\n' % T)
state = {"tts_calls": [], "fail_after": None, "ocr_fail": False}
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        m = self.path.split("/models/")[1].split(":")[0]
        gc = body["generationConfig"]
        if gc.get("responseModalities") == ["AUDIO"]:
            n = len(state["tts_calls"]); state["tts_calls"].append((m, gc["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"], body["contents"][0]["parts"][0]["text"]))
            if m == "gemini-3.8-flash-tts" and state["fail_after"] is None: c, o = 429, {"error": {"message": "quota"}}
            elif state["fail_after"] is not None and n >= state["fail_after"]: c, o = 429, {"error": {"message": "quota"}}
            else: c, o = 200, {"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "audio/L16;codec=pcm;rate=24000", "data": base64.b64encode(b"\x01\x00" * 1000).decode()}}]}}]}
        else:
            if state["ocr_fail"]: c, o = 503, {"error": {"message": "busy"}}
            else: c, o = 200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "مرحبا بكم في مصر\nHello world"}]}}]}
        d = json.dumps(o).encode(); self.send_response(c); self.send_header("Content-Length", str(len(d))); self.end_headers(); self.wfile.write(d)
srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["OCR_GEMINI_BASE"] = "http://127.0.0.1:%d/v1beta" % srv.server_port
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O
O.GEMINI_BASE = os.environ["OCR_GEMINI_BASE"]
rd = lambda f: open(T + "/k/" + f).read() if os.path.exists(T + "/k/" + f) else ""
img = sys.argv[1]
# 1. default engine follows the key
assert O.default_engine() == "tesseract"; O.save_key("AIza" + "K" * 35); assert O.default_engine() == "tesseract"   # a key never switches to AI by itself
O.save_conf({"ocr_engine": "gemini"}); assert O.default_engine() == "gemini"; O.save_conf({})
print("default engine: tesseract without key, gemini with key, explicit setting wins: OK")
# 2. AI OCR default, then failure -> tesseract with the reason shown
r = O.read_image(img, do_speak=False, engine="gemini")
assert r["engine"] == "gemini" and r["raw"].startswith("مرحبا بكم في مصر") and "القراءة بالذكاء الاصطناعي" in r["text"], r
print("AI OCR default:", r["text"].splitlines()[0], "|", r["text"].splitlines()[-1][:70])
state["ocr_fail"] = True
r = O.read_image(img, do_speak=False, engine="gemini")
assert r["engine"] == "tesseract" and "فشلت" in r["text"] and "503" in r["text"], r
print("fallback note:", r["text"].splitlines()[-1][:140]); state["ocr_fail"] = False
# 3. AI voice: chunks, model fallback on 429, voice name, prefetch + sequential playback
text = " ".join("جملة رقم %d فيها كلام عربي كتير عشان الطول. Sentence %d in English." % (i, i) for i in range(30))
O.save_conf({"voice": "ai"})
state["tts_calls"].clear()
assert O.run_ai_speak(text) is None
calls = state["tts_calls"]; played = rd("played.txt").splitlines()
assert calls[0][0] == "gemini-3.8-flash-tts" and all(c[0] == "gemini-3.8-flash-lite-tts" for c in calls[1:]), calls
assert all(c[1] == "Sadachbia" for c in calls) and len(played) == len([c for c in calls if c[0] != "gemini-3.8-flash-tts"]), (len(played), len(calls))
assert "".join(c[2] for c in calls if c[0] != "gemini-3.8-flash-tts").replace(" ", "") == text.replace(" ", "")
assert "bytes=2000" in played[0] and "--rate=24000" in played[0]
print("AI voice: %d chunks, nothing dropped, model fallback, voice Sadachbia, played %d: OK" % (len(calls), len(played)))
# 4. quota runs out mid-way -> local voice reads the REST
open(T + "/k/played.txt", "w").close(); state["tts_calls"].clear(); state["fail_after"] = 2
err = O.run_ai_speak(text)
loc = rd("local.txt"); assert "الحد المجاني" in loc and "بالصوت العادي" in loc, (err, loc[:200])   # quota: notice once, every later chunk read locally
done = "".join(c[2] for c in state["tts_calls"][:2]); rest = loc.split("بالصوت العادي.", 1)[1].replace("LOCAL: ", "")
assert (done + " " + rest.strip()).replace(" ", "").replace("\n", "") == text.replace(" ", ""), "dropped text on fallback"
print("quota fallback: notice + rest read locally, nothing dropped: OK ->", err)
# 5. speak(ai=True) via the detached helper, local when voice=local, notices always local
try: os.remove(O.HEALTH_FILE)      # quota marks from step 4 would (rightly) skip the models for 30 minutes
except OSError: pass
O._TTS_DEAD.clear()
state["fail_after"] = None; state["tts_calls"].clear(); open(T + "/k/played.txt", "w").close(); open(T + "/k/local.txt", "w").close()
O.speak("جملة قصيرة. Short one.", wait=True, ai=True)
assert state["tts_calls"] and rd("played.txt") and not rd("local.txt"), (state["tts_calls"], rd("local.txt"))
O.speak("إشعار", wait=True)                       # notice: local
assert "إشعار" in rd("local.txt")
O.save_conf({"voice": "local"}); n = len(state["tts_calls"]); O.speak("نص", wait=True, ai=True)
assert len(state["tts_calls"]) == n
print("speak(): helper process plays Gemini voice, notices and voice=local use Auto TTS: OK")
# 6. stop kills the helper
script("paplay", 'sleep 30\n'); O.save_conf({"voice": "ai"}); O.speak("جملة. Another.", ai=True); time.sleep(2.0)
pid = int(open(O.AI_PID).read()); os.kill(pid, 0)
O.stop_speech(); time.sleep(0.5)
try: os.kill(pid, 0); print("FAIL still alive")
except ProcessLookupError: print("stop_speech kills the AI voice helper: OK")
import subprocess; print("leftover paplay:", subprocess.run(["pgrep", "-f", "sleep 30"], capture_output=True).stdout.decode().strip() or "none")
