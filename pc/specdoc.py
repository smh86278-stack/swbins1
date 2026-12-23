"""작업대 스펙 3단 문서 (12-15 4차 ⑨) — 요구 → 설계 → 할 일. 단계마다 claude 가 초안을 쓰고(읽기 도구만) 사람이 고치고 확인해야 다음으로 간다.

저장: <작업 폴더>/.claude/specs/<이름>/requirements.md · design.md · tasks.md + spec.json(제목·바라는 것·확인한 내용의 지문).
확인한 뒤 앞 문서가 바뀌면 「앞 문서가 바뀜」 으로 알린다. 파일은 서버가 쓴다 — claude 는 글만 낸다.
"""
import hashlib
import json
import os
import re
import time

DIR = ".claude/specs"
STAGES = ("requirements", "design", "tasks")
NAME = {"requirements": "요구", "design": "설계", "tasks": "할 일"}
TASK = re.compile(r"^(?:[-*+]|\d+[.)])\s+(?:\[([ xX])\]\s+)?(?:\*\*)?(?:(\d+)[.)]\s+)?(.+?)\s*$")


def sha(s):
    return hashlib.sha1(s.encode("utf-8")).hexdigest()[:12]


def slug(title):
    s = re.sub(r"[^0-9A-Za-z가-힣_-]+", "-", title).strip("-")[:40]
    if not s:
        raise ValueError("이름에 글자가 없습니다")
    return s


def folder(root, name):
    if not re.fullmatch(r"[0-9A-Za-z가-힣_-]{1,60}", str(name or "")):
        raise ValueError("스펙 이름이 이상합니다")
    p = os.path.join(root, *DIR.split("/"), name)
    base = os.path.realpath(root)
    if os.path.commonpath([os.path.realpath(p), base]) != base:
        raise ValueError("작업 폴더 밖입니다")
    return p


def read(p):
    try:
        with open(p, encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        return ""


def write(p, s):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(s)
    os.replace(p + ".tmp", p)


def meta(d):
    try:
        v = json.loads(read(os.path.join(d, "spec.json")) or "{}")
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def save_meta(d, m):
    write(os.path.join(d, "spec.json"), json.dumps(m, ensure_ascii=False, indent=1) + "\n")


def parse_tasks(md):
    """맨 바깥 목록(체크 목록·번호 목록) → [{n, title, detail, done, line}]. 코드 블록 안은 안 본다. 체크 칸이 하나라도 있으면 체크 칸 있는 줄만."""
    out, fence = [], False
    for i, l in enumerate(md.splitlines()):
        if re.match(r"^\s*(```|~~~)", l):
            fence = not fence
        m = None if fence else TASK.match(l)
        if m:
            out.append({"title": m.group(3).replace("**", "").strip(), "done": (m.group(1) or " ") in "xX", "box": m.group(1) is not None, "line": i + 1, "detail": []})
        elif out and re.match(r"^#{1,6}\s", l) and not fence:
            out[-1]["end"] = True
        elif out and not out[-1].get("end"):
            out[-1]["detail"].append(l)
    if any(t["box"] for t in out):
        out = [t for t in out if t["box"]]
    return [{"n": k + 1, "title": t["title"][:200], "done": t["done"], "line": t["line"], "box": t["box"], "detail": "\n".join(t["detail"]).strip("\n")[:6000]} for k, t in enumerate(out)]


def view(root):
    top, out = os.path.join(root, *DIR.split("/")), []
    try:
        names = sorted(os.listdir(top))
    except OSError:
        names = []
    for n in names:
        if re.fullmatch(r"[0-9A-Za-z가-힣_-]{1,60}", n) and os.path.isdir(os.path.join(top, n)):
            out.append(one(root, n))
    return sorted(out, key=lambda s: -s["at"])


def one(root, name):
    d = folder(root, name)
    m, st, prev_ok, at = meta(d), [], True, 0
    ok, made = m.get("ok") or {}, m.get("made") or {}
    texts = {s: read(os.path.join(d, s + ".md")) for s in STAGES}
    for i, s in enumerate(STAGES):
        t, p = texts[s], os.path.join(d, s + ".md")
        if t:
            at = max(at, os.path.getmtime(p))
        before = sha("".join(texts[x] for x in STAGES[:i]))
        good = bool(t) and ok.get(s) == sha(t)
        st.append({"id": s, "name": NAME[s], "path": "%s/%s/%s.md" % (DIR, name, s), "has": bool(t.strip()), "ok": good, "changed": bool(t) and s in ok and not good,
                   "stale": bool(t) and s in made and made[s] != before, "can": prev_ok, "text": t[:60000]})
        prev_ok = prev_ok and good
    return {"name": name, "title": m.get("title") or name, "idea": m.get("idea") or "", "stages": st, "tasks": parse_tasks(texts["tasks"]), "at": at or m.get("t") or 0}


def new(root, title, idea):
    title, idea = str(title or "").strip()[:80], str(idea or "").strip()
    if not title or not idea:
        raise ValueError("이름과 바라는 것을 적어 주세요")
    n = slug(title)
    d = folder(root, n)
    if os.path.isdir(d):
        raise ValueError("같은 이름의 스펙이 있습니다")
    save_meta(d, {"title": title, "idea": idea[:8000], "t": int(time.time()), "ok": {}, "made": {}})
    return n


def edit(root, name, title, idea):
    """제목·바라는 것 고치기 — 폴더 이름과 쓴 문서는 그대로."""
    title, idea = str(title or "").strip()[:80], str(idea or "").strip()
    if not title or not idea:
        raise ValueError("이름과 바라는 것을 적어 주세요")
    d = folder(root, name)
    if not os.path.isdir(d):
        raise ValueError("그 스펙이 없습니다")
    save_meta(d, dict(meta(d), title=title, idea=idea[:8000]))


FORM = {
    "requirements": """# 요구 — 제목
## 왜
## 할 것
각 요구를 번호(R1, R2 …)로. 한 요구마다 「~할 때 ~한다」 꼴의 확인할 수 있는 조건을 1~4줄.
## 안 할 것
## 물어볼 것
코드로도 알 수 없어 사람이 정해야 하는 것만. 없으면 「없음」.""",
    "design": """# 설계 — 제목
## 지금 코드
관련된 파일·함수를 경로:줄 로.
## 바꿀 것
파일마다 무엇을 어떻게. 어느 요구(R번호)를 위한 것인지.
## 자료·화면·API 변화
## 잘못될 수 있는 것
## 확인 방법""",
    "tasks": """# 할 일 — 제목
- [ ] 1. 한 번에 끝낼 수 있는 일(제목만 한 줄)
  - 파일: 고칠 파일들
  - 할 것: 구체적으로
  - 요구: R1, R2
  - 먼저: 앞서 끝나야 하는 번호(없으면 없음)
  - 확인: 무엇을 보면 됐는지
순서대로, 되도록 서로 다른 파일을 만지도록 나눈다. 시험은 그 기능 일 안에 같이 넣고, 확인만 하는 일은 따로 만들지 않는다. 작은 기능이면 1~3개, 커도 12개까지. 항목마다 한두 줄.""",
}


def prompt(root, name, stage, note=""):
    if stage not in STAGES:
        raise ValueError("모르는 단계입니다")
    s = one(root, name)
    i = STAGES.index(stage)
    if not s["stages"][i]["can"]:
        raise ValueError("앞 단계(%s)를 먼저 확인해 주세요" % NAME[STAGES[i - 1]])
    d = folder(root, name)
    p = ["이 작업 폴더의 기능 하나를 만들기 전에 「%s」 문서를 씁니다. 코드를 실제로 읽고 이 프로젝트의 방식에 맞추세요. 파일은 고치지 않습니다." % NAME[stage],
         "답은 문서 본문(마크다운)만 — 인사·설명·전체를 감싸는 코드 블록 없이 첫 줄을 # 로 시작합니다. 한국어로 짧고 구체적으로. 모르는 것은 지어내지 않습니다.",
         "[문서 모양]\n" + FORM[stage], "[이름] %s\n[바라는 것]\n%s" % (s["title"], s["idea"])]
    for x in STAGES[:i]:
        p.append("[확인된 %s]\n%s" % (NAME[x], read(os.path.join(d, x + ".md"))[:60000]))
    cur = read(os.path.join(d, stage + ".md"))
    if cur.strip():
        p.append("[지금 문서 — 이것을 바탕으로 고쳐 쓴 전체를 냅니다]\n" + cur[:60000])
    if str(note or "").strip():
        p.append("[고쳐 달라는 말]\n" + str(note).strip()[:4000])
    return "\n\n".join(p), sha(cur), sha("".join(read(os.path.join(d, x + ".md")) for x in STAGES[:i]))


def clean(txt):
    t = (txt or "").strip()
    m = re.fullmatch(r"```(?:markdown|md)?\n(.*)\n```", t, re.S)
    t = (m.group(1) if m else t).strip()
    k = re.search(r"^# ", t, re.M)
    if not k:
        raise ValueError("문서 모양이 아닌 답이 왔습니다: " + t[:300])
    return t[k.start():] + "\n"


def put(root, name, stage, txt, was, before):
    """claude 가 쓴 초안 저장 — 쓰는 사이 사람이 파일을 고쳤으면 덮지 않는다."""
    d = folder(root, name)
    if not os.path.isdir(d):
        raise ValueError("쓰는 사이 스펙이 지워져 저장하지 않았습니다")
    p = os.path.join(d, stage + ".md")
    t = clean(txt)
    if stage == "tasks" and not parse_tasks(t):
        raise ValueError("할 일 목록이 없는 답이 왔습니다")
    if sha(read(p)) != was:
        p2 = os.path.join(d, stage + ".new.md")
        write(p2, t)
        raise ValueError("쓰는 사이 파일이 바뀌어 덮지 않고 %s.new.md 로 남겼습니다" % stage)
    write(p, t)
    m = meta(d)
    m.setdefault("made", {})[stage] = before
    (m.setdefault("ok", {})).pop(stage, None)
    save_meta(d, m)


def approve(root, name, stage, on=True):
    s = one(root, name)
    st = next((x for x in s["stages"] if x["id"] == stage), None)
    if not st or not st["has"]:
        raise ValueError("아직 문서가 없습니다")
    if on and not st["can"]:
        raise ValueError("앞 단계를 먼저 확인해 주세요")
    d = folder(root, name)
    m = meta(d)
    ok, made = m.setdefault("ok", {}), m.setdefault("made", {})
    if on:
        i = STAGES.index(stage)
        ok[stage] = sha(read(os.path.join(d, stage + ".md")))
        made[stage] = sha("".join(read(os.path.join(d, x + ".md")) for x in STAGES[:i]))
    else:
        ok.pop(stage, None)
    save_meta(d, m)


def tick(root, name, n, done):
    """할 일 체크 — 확인 표시는 그대로 이어지게 지문도 같이 고친다."""
    d = folder(root, name)
    p = os.path.join(d, "tasks.md")
    old = read(p)
    t = next((x for x in parse_tasks(old) if x["n"] == n), None)
    if not t or not t["box"]:
        raise ValueError("그 할 일이 없습니다")
    ls = old.split("\n")
    ls[t["line"] - 1] = re.sub(r"\[[ xX]\]", "[x]" if done else "[ ]", ls[t["line"] - 1], count=1)
    new_ = "\n".join(ls)
    write(p, new_)
    m = meta(d)
    if (m.get("ok") or {}).get("tasks") == sha(old):
        m["ok"]["tasks"] = sha(new_)
        save_meta(d, m)


def task_prompt(root, name, n):
    s = one(root, name)
    t = next((x for x in s["tasks"] if x["n"] == n), None)
    if not t:
        raise ValueError("그 할 일이 없습니다")
    b = "%s/%s/" % (DIR, name)
    return ("스펙 「%s」 의 할 일 %d번만 해 주세요. 먼저 %srequirements.md 와 %sdesign.md 를 읽고 그대로 따릅니다. 다른 번호의 일은 건드리지 마세요. 스펙 문서는 고치지 않습니다.\n\n%d. %s\n%s"
            % (s["title"], n, b, b, n, t["title"], t["detail"])).rstrip()
