"""링크 미리 보기(12-07 묶음 B) — 대화에 나온 http(s) 주소의 제목·설명·대표 그림을 읽어 온다.

화면(ui.html)이 토큰 있는 POST /api/linkpreview {url} 로 묻는다. 브라우저는 다른 사이트를 못 읽어(CORS) 메신저 서버가 대신 읽는다.
허브(8610)·메신저 자신·회사 안 서버를 건드리지 않게 — 이름을 풀어 사설·루프백·링크로컬 주소면 읽지 않는다(넘겨주기도 매번 검사).
읽는 건 html 앞 400KB 까지, 6시간 기억."""
import html
import ipaddress
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlparse

MAX_BYTES = 400 * 1024
TIMEOUT = 6
CACHE_SEC = 6 * 3600
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 DnC-LinkPreview"

_cache, _lock = {}, threading.Lock()


def _public(host):
    """이름이 가리키는 주소가 모두 공개 주소일 때만 True."""
    try:
        infos = socket.getaddrinfo(host, None)
    except (OSError, UnicodeError):
        return False
    if not infos:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
        except ValueError:
            return False
        if not ip.is_global or ip.is_multicast:
            return False
    return True


def check_url(url):
    u = urlparse(str(url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("http(s) 주소만 미리 볼 수 있습니다")
    if u.username or u.password:
        raise ValueError("아이디가 든 주소는 미리 보지 않습니다")
    if not _public(u.hostname):
        raise ValueError("회사 안·이 PC 주소는 미리 보지 않습니다")
    return u.geturl()


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)                              # 넘겨주는 곳도 공개 주소여야
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_Redirect)


def _meta(doc, *names):
    for n in names:
        for pat in (r'<meta[^>]+(?:property|name)\s*=\s*["\']%s["\'][^>]*content\s*=\s*["\']([^"\']*)["\']' % re.escape(n),
                    r'<meta[^>]+content\s*=\s*["\']([^"\']*)["\'][^>]*(?:property|name)\s*=\s*["\']%s["\']' % re.escape(n)):
            m = re.search(pat, doc, re.I)
            if m and m.group(1).strip():
                return html.unescape(m.group(1)).strip()
    return ""


def _decode(raw, ctype):
    m = re.search(r"charset=([\w\-]+)", ctype or "", re.I) or re.search(rb'<meta[^>]+charset=["\']?([\w\-]+)', raw[:4096], re.I)
    cs = m.group(1) if m else "utf-8"
    cs = cs.decode("ascii", "ignore") if isinstance(cs, bytes) else cs
    for c in (cs, "utf-8", "cp949"):
        try:
            return raw.decode(c)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", "replace")


def fetch(url):
    url = check_url(url)
    now = time.time()
    with _lock:
        hit = _cache.get(url)
        if hit and now - hit[0] < CACHE_SEC:
            return hit[1]
    out = {"url": url, "title": "", "desc": "", "image": "", "site": urlparse(url).hostname or ""}
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.5", "Accept-Language": "ko,en;q=0.8"})
    try:
        with _opener.open(req, timeout=TIMEOUT) as r:
            ctype = r.headers.get("Content-Type", "")
            final = r.geturl()
            if "html" in ctype.lower():
                doc = _decode(r.read(MAX_BYTES), ctype)
                t = re.search(r"<title[^>]*>([^<]*)</title>", doc, re.I)
                out["title"] = (_meta(doc, "og:title", "twitter:title") or (html.unescape(t.group(1)).strip() if t else ""))[:200]
                out["desc"] = _meta(doc, "og:description", "twitter:description", "description")[:300]
                out["site"] = (_meta(doc, "og:site_name") or urlparse(final).hostname or out["site"])[:80]
                img = _meta(doc, "og:image", "og:image:url", "twitter:image")
                if img:
                    img = urljoin(final, img)
                    try:
                        out["image"] = check_url(img)[:1000]      # 화면이 저절로 부르는 주소라 회사 안·이 PC 주소면 버린다
                    except ValueError:
                        pass
            elif ctype.lower().startswith("image/"):
                out["image"] = final
    except (urllib.error.URLError, OSError, ValueError) as e:
        out["error"] = str(getattr(e, "reason", e))[:120]
    with _lock:
        if len(_cache) > 500:
            for k in sorted(_cache, key=lambda k: _cache[k][0])[:100]:
                _cache.pop(k, None)
        _cache[url] = (now, out)
    return out
