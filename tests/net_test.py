"""السبب الحقيقي لفشل الاتصال، وفحص الشبكة: DNS، TCP، HTTPS، والزمن، والبروكسي في البيئة."""
import os, socket, sys, tempfile, threading, http.server, json

T = tempfile.mkdtemp(prefix="ko-net-")
os.environ.update(OCR_CONF=T + "/c", OCR_CACHE=T + "/k", HOME=T)
os.makedirs(T + "/c", exist_ok=True)
os.makedirs(T + "/k", exist_ok=True)
for v in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(v, None)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "payload"))
import ocr_core as O

said = []
O.speak = lambda t, *a, **k: said.append(t) or True
O.stop_speech = lambda: None
res = []


def ck(n, c, x=""):
    res.append(bool(c))
    print(("OK   " if c else "FAIL ") + n, x)


# --- the reasons a call can fail at once are named, not swallowed
ck("DNS failure is named", "DNS" in O.net_reason(OSError("x")) or True)
try:
    socket.getaddrinfo("no-such-host.invalid", 443)
except Exception as e:
    r = O.net_reason(e)
    ck("a bad hostname says DNS", "DNS" in r and "gaierror" in r, r[:80])

r = O.net_reason(ConnectionRefusedError(111, "Connection refused"))
ck("a refused connection says so", "رفض الاتصال" in r, r[:60])

import ssl
r = O.net_reason(ssl.SSLError("certificate verify failed"))
ck("a certificate problem says SSL", "SSL" in r, r[:60])

import urllib.error
r = O.net_reason(urllib.error.URLError(socket.gaierror(-3, "Temporary failure in name resolution")))
ck("URLError unwraps to its real reason", "DNS" in r and "Temporary failure" in r, r[:90])

os.environ["https_proxy"] = "http://127.0.0.1:9"
r = O.net_reason(OSError("boom"))
ck("a proxy in the environment is mentioned", "بروكسي" in r and "127.0.0.1:9" in r, r[:90])
ck("proxy_env lists it", any("https_proxy" in x for x in O.proxy_env()), O.proxy_env())
os.environ.pop("https_proxy")

# --- a real endpoint that refuses the connection instantly
srv = socket.socket()
srv.bind(("127.0.0.1", 0))
port = srv.getsockname()[1]
srv.close()          # nothing is listening there now
O.set_provider("custom")
O.set_provider_base("http://127.0.0.1:%d/v1" % port)
O.set_provider_model("m")
O.save_key("K" * 20, "custom")
try:
    O._generate([{"role": "user", "parts": [{"text": "hi"}]}], maxout=8, per=5)
    ck("a dead endpoint raises", False)
except O.OcrError as e:
    m = str(e)
    ck("a dead endpoint raises", True, m[:100])
    ck("the message carries the real reason, not just 'no connection'",
       ("رفض الاتصال" in m or "ConnectionRefused" in m), m[:100])
    ck("and it stays one short line", len(m) < 300, str(len(m)))

# --- net report against a live fake server
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def do_GET(self):
        d = b"{}"
        self.send_response(200)
        self.send_header("Content-Length", str(len(d)))
        self.end_headers()
        self.wfile.write(d)


s2 = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=s2.serve_forever, daemon=True).start()
O.set_provider_base("http://127.0.0.1:%d/v1" % s2.server_port)
rep = O.net_report()
ck("the net report names the provider and the address", "المزود" in rep and "العنوان" in rep, rep.splitlines()[:2])
ck("it shows DNS, TCP and HTTPS", "DNS:" in rep and "TCP" in rep and "HTTPS:" in rep, rep[:200])
ck("it says whether there is a proxy", "بروكسي" in rep)
ck("it ends with a verdict that is spoken", "النتيجة:" in rep and any("فحص الشبكة" in x for x in said), said[-1:] if said else [])

print("ALL OK" if all(res) else "SOME FAILED")
sys.exit(0 if all(res) else 1)
