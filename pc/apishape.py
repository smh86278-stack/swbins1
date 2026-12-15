"""외부 API 응답 모양 지켜보기 (12-15, oasdiff·openapi-diff 에서 기능만) — 몰 API 가 예고 없이 바뀌어 연동이 깨지는 것을 먼저 안다.

작업대의 .http 보내기 · HTTP 가로채기를 지나간 JSON 응답(2xx)에서 「모양」(필드·타입)을 뽑아
주소별로(숫자·uuid 자리는 {id}) 쌓고, 새 응답이 그동안과 다르면 변화로 남긴다:
  · 빠짐(지금까지 늘 있던 필드가 없음)       — 깨짐
  · 타입 바뀜(문자열이던 것이 숫자·null 등)   — 깨짐
  · 새 필드                                   — 알림
값은 남기지 않는다(필드 이름·타입만). OpenAPI(JSON·YAML) 두 판 비교도 여기.
"""
import json
import os
import re
import threading
import time
import urllib.parse

MAX_EP = 400
MAX_EV = 300
DEPTH = 12
NUM = re.compile(r"^(\d+|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}|[0-9a-fA-F]{24,})$")


def jtype(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, int):
        return "integer"
    if isinstance(v, float):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    return "object"


def flatten(v, path="$", out=None, depth=0):
    """값 → {경로: 타입} — 배열 안은 [] 로 합친다($.orders[].id). 같은 경로에 여러 타입이면 집합."""
    out = {} if out is None else out
    t = jtype(v)
    out.setdefault(path, set()).add(t)
    if depth >= DEPTH:
        return out
    if t == "object":
        for k, x in v.items():
            flatten(x, "%s.%s" % (path, k), out, depth + 1)
    elif t == "array":
        for x in v[:50]:
            flatten(x, path + "[]", out, depth + 1)
    return out


def endpoint(method, url):
    """주소 → 묶음 이름 「GET host/v1/orders/{id}」(쿼리 뺌)."""
    u = urllib.parse.urlsplit(str(url or ""))
    parts = [("{id}" if NUM.match(p) else p) for p in (u.path or "/").split("/")]
    return "%s %s%s" % (str(method or "GET").upper(), u.netloc, "/".join(parts) or "/")


def _parent_present(path, seen):
    """이 경로의 부모가 이번 응답에 있었나(배열이 비었거나 부모 객체가 null 이면 자식이 없는 게 당연)."""
    i = max(path.rfind("."), path.rfind("[]"))
    parent = path[:i] if i > 0 else "$"
    if parent.endswith("[]"):
        return parent in seen
    return parent in seen and "object" in seen[parent]


class Shapes:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.d = {"eps": {}, "events": [], "seq": 0}
        try:
            with open(path, encoding="utf-8") as f:
                v = json.load(f)
            if isinstance(v, dict) and isinstance(v.get("eps"), dict):
                self.d = v
        except (OSError, ValueError):
            pass

    def _save(self, force=False):                             # force 는 옛 호출 호환 — 응답이 잦지 않아 늘 바로 쓴다
        tmp = self.path + ".tmp"
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    def observe(self, method, url, status, body, ctype="", source=""):
        """응답 하나 — JSON 2xx 만. 바뀐 것 [{kind, path, was, now}] 를 돌려준다(처음 본 주소면 [])."""
        try:
            status = int(status or 0)
        except ValueError:
            return []
        if not 200 <= status < 300 or not body:
            return []
        if ctype and "json" not in ctype.lower() and not str(body).lstrip()[:1] in ("{", "["):
            return []
        try:
            v = json.loads(body)
        except (ValueError, TypeError):
            return []
        if not isinstance(v, (dict, list)):
            return []
        now = flatten(v)
        key = endpoint(method, url)
        ch = []
        with self.lock:
            ep = self.d["eps"].get(key)
            if ep is None:
                if len(self.d["eps"]) >= MAX_EP:                  # 가장 오래 안 본 것을 버린다
                    old = min(self.d["eps"], key=lambda k: self.d["eps"][k]["last"])
                    del self.d["eps"][old]
                ep = self.d["eps"][key] = {"first": time.time(), "last": 0, "n": 0, "fields": {}, "url": "", "src": ""}
            n0 = ep["n"]
            f = ep["fields"]                                      # 경로 → {"t": [타입], "n": 본 횟수, "since": 처음 본 판}
            if n0:
                for p, info in f.items():
                    if p not in now:
                        if info["n"] >= n0 and n0 >= 1 and _parent_present(p, now):   # 늘 있던 것이 빠짐
                            ch.append({"kind": "removed", "path": p, "was": "/".join(info["t"]), "now": ""})
                    else:
                        new_t = sorted(now[p] - set(info["t"]))
                        if new_t:
                            ch.append({"kind": "type", "path": p, "was": "/".join(info["t"]), "now": "/".join(sorted(now[p]))})
                for p in now:
                    if p not in f and not any(c["path"] == p for c in ch):
                        parent_new = any(p.startswith(q + ".") or p.startswith(q + "[]") for q in now if q not in f and q != p)
                        if not parent_new:
                            ch.append({"kind": "added", "path": p, "was": "", "now": "/".join(sorted(now[p]))})
            for p, ts in now.items():
                info = f.setdefault(p, {"t": [], "n": 0})
                info["t"] = sorted(set(info["t"]) | ts)
                info["n"] += 1
            ep["n"] = n0 + 1
            ep["last"] = time.time()
            ep["url"] = str(url)[:300]
            ep["src"] = source
            if ch:
                self.d["seq"] += 1
                self.d["events"].append({"seq": self.d["seq"], "t": time.time(), "ep": key, "url": str(url)[:300], "src": source, "changes": ch[:80],
                                         "breaking": any(c["kind"] in ("removed", "type") for c in ch)})
                self.d["events"] = self.d["events"][-MAX_EV:]
                ep["changed"] = time.time()
            self._save(force=bool(ch))
        return ch

    def view(self, after=0):
        with self.lock:
            eps = [{"key": k, "n": v["n"], "last": v["last"], "first": v["first"], "url": v.get("url"), "src": v.get("src"),
                    "changed": v.get("changed", 0), "fields": len(v["fields"])} for k, v in self.d["eps"].items()]
            evs = [e for e in self.d["events"] if e["seq"] > after]
        eps.sort(key=lambda x: -x["last"])
        return {"eps": eps, "events": evs, "seq": self.d["seq"]}

    def fields(self, key):
        with self.lock:
            ep = self.d["eps"].get(key)
            if not ep:
                raise ValueError("그 주소 기록이 없습니다")
            return {"key": key, "n": ep["n"], "fields": [{"path": p, "t": i["t"], "n": i["n"]} for p, i in sorted(ep["fields"].items())]}

    def reset(self, key=None):
        """기준 다시 — 그 주소(없으면 전부)를 잊는다. 다음 응답부터 새 기준."""
        with self.lock:
            if key:
                self.d["eps"].pop(key, None)
                self.d["events"] = [e for e in self.d["events"] if e["ep"] != key]
            else:
                self.d = {"eps": {}, "events": [], "seq": self.d["seq"]}
            self._save(force=True)
        return {"ok": True}

    def flush(self):
        with self.lock:
            self._save(force=True)


# ------------------------------------------------------------------ OpenAPI 두 판 비교
def load_spec(text):
    t = str(text or "").lstrip()
    if t.startswith("{"):
        return json.loads(t)
    try:
        import yaml                                               # 있으면(PyYAML) — 없으면 JSON 만
    except ImportError:
        raise ValueError("YAML 을 읽으려면 PyYAML 이 있어야 합니다(pip install --user pyyaml) — JSON 판은 그대로 됩니다")
    v = yaml.safe_load(t)
    if not isinstance(v, dict):
        raise ValueError("OpenAPI 문서가 아닙니다")
    return v


def _ref(spec, node, depth=0):
    while isinstance(node, dict) and "$ref" in node and depth < 20:
        r = str(node["$ref"])
        if not r.startswith("#/"):
            return {}
        cur = spec
        for part in r[2:].split("/"):
            cur = cur.get(part.replace("~1", "/").replace("~0", "~"), {}) if isinstance(cur, dict) else {}
        node, depth = cur, depth + 1
    return node if isinstance(node, dict) else {}


def _schema_fields(spec, sch, path="$", out=None, depth=0):
    """스키마 → {경로: (타입, 필수인가)}."""
    out = {} if out is None else out
    sch = _ref(spec, sch)
    if depth > DEPTH or not sch:
        return out
    for key in ("allOf",):
        for s in sch.get(key) or []:
            _schema_fields(spec, s, path, out, depth + 1)
    t = sch.get("type") or ("object" if "properties" in sch else "array" if "items" in sch else "")
    if isinstance(t, list):
        t = "/".join(sorted(str(x) for x in t))
    if path not in out:
        out[path] = (str(t or "any") + ("/null" if sch.get("nullable") else ""), True)
    req = set(sch.get("required") or [])
    for k, s in (sch.get("properties") or {}).items():
        p = "%s.%s" % (path, k)
        _schema_fields(spec, s, p, out, depth + 1)
        if p in out:
            out[p] = (out[p][0], k in req)
    if sch.get("items"):
        _schema_fields(spec, sch["items"], path + "[]", out, depth + 1)
    return out


def _ops(spec):
    out = {}
    for p, item in (spec.get("paths") or {}).items():
        item = _ref(spec, item)
        for m, op in item.items():
            if m.lower() in ("get", "post", "put", "patch", "delete", "head", "options") and isinstance(op, dict):
                out["%s %s" % (m.upper(), p)] = op
    return out


def _resp_schema(spec, op):
    for code in ("200", "201", "2XX", "default"):
        r = _ref(spec, (op.get("responses") or {}).get(code) or {})
        if not r:
            continue
        if "schema" in r:                                         # Swagger 2
            return r["schema"]
        for ct, c in (r.get("content") or {}).items():
            if "json" in ct and isinstance(c, dict):
                return c.get("schema") or {}
    return {}


def _params(spec, op):
    out = {}
    for p in op.get("parameters") or []:
        p = _ref(spec, p)
        if p.get("name"):
            out["%s:%s" % (p.get("in"), p["name"])] = bool(p.get("required"))
    body = _ref(spec, op.get("requestBody") or {})
    for ct, c in (body.get("content") or {}).items():
        if "json" in ct:
            for path, (t, req) in _schema_fields(spec, c.get("schema") or {}).items():
                if path != "$":
                    out["body:" + path[2:]] = req
    return out


def spec_diff(a_text, b_text):
    """옛 판 a · 새 판 b → [{level: break|warn|info, what, where}] (깨지는 것 먼저)."""
    a, b = load_spec(a_text), load_spec(b_text)
    oa, ob = _ops(a), _ops(b)
    out = []
    for k in sorted(set(oa) - set(ob)):
        out.append({"level": "break", "what": "API 가 없어짐", "where": k})
    for k in sorted(set(ob) - set(oa)):
        out.append({"level": "info", "what": "새 API", "where": k})
    for k in sorted(set(oa) & set(ob)):
        pa, pb = _params(a, oa[k]), _params(b, ob[k])
        for n in sorted(set(pb) - set(pa)):
            if pb[n]:
                out.append({"level": "break", "what": "필수 요청 값이 새로 생김", "where": "%s · %s" % (k, n)})
        for n in sorted(set(pa) & set(pb)):
            if pb[n] and not pa[n]:
                out.append({"level": "break", "what": "선택이던 요청 값이 필수가 됨", "where": "%s · %s" % (k, n)})
        for n in sorted(set(pa) - set(pb)):
            out.append({"level": "warn", "what": "요청 값이 없어짐", "where": "%s · %s" % (k, n)})
        ra, rb = _schema_fields(a, _resp_schema(a, oa[k])), _schema_fields(b, _resp_schema(b, ob[k]))
        for p in sorted(set(ra) - set(rb)):
            out.append({"level": "break", "what": "응답 필드가 없어짐", "where": "%s · %s" % (k, p)})
        for p in sorted(set(ra) & set(rb)):
            if ra[p][0] != rb[p][0] and "any" not in (ra[p][0], rb[p][0]):
                out.append({"level": "break", "what": "응답 필드 타입이 바뀜 %s → %s" % (ra[p][0], rb[p][0]), "where": "%s · %s" % (k, p)})
            elif ra[p][1] and not rb[p][1]:
                out.append({"level": "warn", "what": "응답 필드가 꼭 오지 않게 됨", "where": "%s · %s" % (k, p)})
        for p in sorted(set(rb) - set(ra)):
            out.append({"level": "info", "what": "새 응답 필드", "where": "%s · %s" % (k, p)})
    order = {"break": 0, "warn": 1, "info": 2}
    out.sort(key=lambda x: order[x["level"]])
    return out
