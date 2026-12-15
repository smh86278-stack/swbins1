"""작업대 미리 보기 브라우저 칸 (12-15, Vibe Kanban·cmux 에서 기능만) — 이 PC 의 개발 서버를 작업대 탭 안에서 보고 요소를 골라 claude 로.

다른 포트의 페이지는 작업대가 들여다볼 수 없어서, 127.0.0.1 에만 뜨는 작은 프록시를 하나 띄운다:
  프록시 → 대상(localhost 의 개발 서버)로 그대로 넘기고, HTML 응답에는 「고르기」 스크립트를 넣는다(postMessage 로 부모에게).
  X-Frame-Options·CSP frame-ancestors 는 빼서 칸 안에 보이게, 대상 주소가 든 Location·HTML 은 프록시 주소로 바꾼다.
대상은 localhost·127.0.0.1·[::1] 만(남의 서버를 대신 부르지 않게), 허브(8610·8611)·메신저 포트는 막는다.
"""
import http.server
import re
import socketserver
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

LOCAL = {"localhost", "127.0.0.1", "::1", "[::1]"}
BLOCK = {8610, 8611}
MAX = 30 * 1024 * 1024
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade",
       "content-length", "content-encoding"}

# 고르기 스크립트 — 글은 ASCII 만(문서 인코딩이 EUC-KR 이어도 바이트로 그대로 넣을 수 있게)
PICKER = rb"""<script data-dnc-picker>(function(){var P=window.parent;if(!P||P===window)return;var on=false,box=null;
function q(s){return window.CSS&&CSS.escape?CSS.escape(s):s.replace(/[^\w-]/g,'\\$&')}
function sel(e){var p=[];while(e&&e.nodeType===1&&e!==document.body&&e!==document.documentElement&&p.length<7){var s=e.tagName.toLowerCase();if(e.id){p.unshift(s+'#'+q(e.id));break}
var c=(typeof e.className==='string'?e.className.trim().split(/\s+/):[]).filter(function(x){return x&&x.indexOf(':')<0}).slice(0,2);if(c.length)s+='.'+c.map(q).join('.');
var par=e.parentElement;if(par){var sib=[].filter.call(par.children,function(x){return x.tagName===e.tagName});if(sib.length>1)s+=':nth-of-type('+(sib.indexOf(e)+1)+')'}p.unshift(s);e=par}return p.join(' > ')}
function hl(e){if(!box){box=document.createElement('div');box.style.cssText='position:fixed;pointer-events:none;z-index:2147483647;border:2px solid #e0a92e;background:rgba(224,169,46,.18)';document.documentElement.appendChild(box)}
var r=e.getBoundingClientRect();box.style.left=r.left+'px';box.style.top=r.top+'px';box.style.width=r.width+'px';box.style.height=r.height+'px';box.style.display='block'}
document.addEventListener('mouseover',function(v){if(on)hl(v.target)},true);
document.addEventListener('click',function(v){if(!on)return;v.preventDefault();v.stopPropagation();var e=v.target,r=e.getBoundingClientRect(),cs=getComputedStyle(e);on=false;if(box)box.style.display='none';
P.postMessage({dncPick:1,url:location.href,selector:sel(e),html:e.outerHTML.slice(0,3000),text:(e.innerText||'').slice(0,400),size:[Math.round(r.width),Math.round(r.height)],
style:{color:cs.color,background:cs.backgroundColor,font:cs.fontWeight+' '+cs.fontSize+' '+cs.fontFamily,margin:cs.margin,padding:cs.padding,display:cs.display}},'*')},true);
document.addEventListener('keydown',function(v){if(on&&v.key==='Escape'){on=false;if(box)box.style.display='none';P.postMessage({dncPickOff:1},'*')}},true);
window.addEventListener('message',function(v){if(v.source!==P||!v.data)return;if('dncPickOn' in v.data){on=!!v.data.dncPickOn;if(!on&&box)box.style.display='none'}if(v.data.dncBack)history.back();if(v.data.dncFwd)history.forward()});
P.postMessage({dncNav:1,url:location.href,title:document.title},'*')})();</script>"""


def check_target(url):
    """http(s)://localhost:포트/… 만 — (scheme, host, port, 앞부분)."""
    u = urllib.parse.urlsplit(str(url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("주소는 http://127.0.0.1:포트 처럼")
    if u.hostname.lower() not in LOCAL:
        raise ValueError("이 PC 의 개발 서버(localhost·127.0.0.1)만 열 수 있습니다")
    port = u.port or (443 if u.scheme == "https" else 80)
    if port in BLOCK:
        raise ValueError("허브 포트는 열 수 없습니다")
    return u.scheme, u.hostname, port, "%s://%s:%d" % (u.scheme, u.hostname if ":" not in u.hostname else "[%s]" % u.hostname, port)


def inject(body, ctype, target_origin, proxy_origin):
    """HTML 이면 대상 주소 → 프록시 주소, 고르기 스크립트를 </head> 앞(없으면 맨 앞)에."""
    if "html" not in (ctype or "").lower():
        return body
    for a in {target_origin, target_origin.replace("127.0.0.1", "localhost"), target_origin.replace("localhost", "127.0.0.1")}:
        body = body.replace(a.encode("ascii"), proxy_origin.encode("ascii"))
    m = re.search(rb"</head\s*>", body, re.I) or re.search(rb"<body[^>]*>", body, re.I)
    if m:
        i = m.start() if m.group(0).lower().startswith(b"</head") else m.end()
        return body[:i] + PICKER + body[i:]
    return PICKER + body


class Preview:
    def __init__(self, block=()):
        self.block = set(BLOCK) | set(block)
        self.srv = None
        self.port = 0
        self.target = ""
        self.last = 0.0
        self.lock = threading.Lock()

    def info(self):
        return {"on": bool(self.srv), "proxy": "http://127.0.0.1:%d" % self.port if self.srv else "", "target": self.target}

    def start(self, url):
        port, origin = check_target(url)[2:]
        if port in self.block or (self.srv and port == self.port):
            raise ValueError("그 포트는 열 수 없습니다")
        with self.lock:
            self.target = origin
            self.last = time.time()
            if not self.srv:
                self._serve()
        u = urllib.parse.urlsplit(url)
        path = (u.path or "/") + ("?" + u.query if u.query else "")
        return dict(self.info(), url="http://127.0.0.1:%d%s" % (self.port, path))

    def stop(self):
        s, self.srv = self.srv, None
        if s:
            s.shutdown()
            s.server_close()
        return self.info()

    def _serve(self):
        pv = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):  # noqa: A002 — 조용히
                pass

            def _any(self):
                try:
                    pv.handle(self)
                except (ConnectionError, OSError):
                    pass
            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = _any

        class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        srv = S(("127.0.0.1", 0), H)                       # 이 PC 에서만, 빈 포트
        self.port = srv.server_address[1]
        self.srv = srv
        threading.Thread(target=srv.serve_forever, daemon=True, name="webprev").start()
        threading.Thread(target=self._idle, args=(srv,), daemon=True).start()

    def _idle(self, srv, limit=3600):
        while self.srv is srv:                             # 한 시간 아무도 안 보면 끈다
            time.sleep(30)
            if time.time() - self.last > limit and self.srv is srv:
                self.stop()

    def handle(self, h):
        self.last = time.time()
        target, me = self.target, "http://127.0.0.1:%d" % self.port
        n = int(h.headers.get("Content-Length") or 0)
        data = h.rfile.read(min(n, MAX)) if n > 0 else None
        hd = {}
        for k, v in h.headers.items():
            kl = k.lower()
            if kl in HOP or kl == "host" or kl == "accept-encoding":
                continue
            if kl in ("origin", "referer"):
                v = v.replace(me, target)
            hd[k] = v
        hd["Accept-Encoding"] = "identity"
        rq = urllib.request.Request(target + h.path, data=data, method=h.command, headers=hd)
        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(rq, timeout=60) as r:
                status, rh, body = r.status, list(r.getheaders()), r.read(MAX)
        except urllib.error.HTTPError as e:
            status, rh, body = e.code, list(e.headers.items()), e.read(MAX)
        except (OSError, ValueError) as e:
            status, rh = 502, [("Content-Type", "text/html; charset=utf-8")]
            body = ("<p style='font:14px sans-serif;padding:20px'>개발 서버에 닿지 못했습니다 — %s<br>%s</p>" % (target, str(e).replace("<", "&lt;"))).encode("utf-8")
        ctype = next((v for k, v in rh if k.lower() == "content-type"), "")
        body = inject(body, ctype, target, me) if h.command != "HEAD" else b""
        h.send_response(status)
        for k, v in rh:
            kl = k.lower()
            if kl in HOP or kl == "x-frame-options":
                continue
            if kl == "content-security-policy":
                v = re.sub(r"frame-ancestors[^;]*;?", "", v).strip()
                if not v:
                    continue
            if kl == "location":
                v = v.replace(target, me)
            h.send_header(k, v)
        h.send_header("Content-Length", str(len(body)))
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        if body:
            h.wfile.write(body)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """넘겨주기(3xx)는 브라우저가 따라가게 — Location 만 프록시 주소로 바꿔 돌려준다."""
    def redirect_request(self, *a, **k):
        return None
