"""작업대 4차 기능(12-15) 요청 나누기 — /api/ide/x/<이름> 하나로 받아 기능 모듈로 넘긴다. 화면은 ide4.js.

chat.py 는 Ide4(...) 를 하나 만들고 handle(이름, 값) 만 부른다(작업대 켜짐·토큰 검사는 chat.py 가 먼저 한다).
"""
import os
import re
import secrets
import threading
import time

import agenttask
import ccconfig
import commitpick
import covread
import cronmon
import depgraph
import filetree
import gatecheck
import gitlab
import gotool
import ide
import idehooks
import ideplus
import cstool
import javatool
import jstool
import lochist
import phpact
import phpfix
import phpdead
import phpfmt
import phpfw
import phpmove
import phpold
import phpindex
import phpsql
import phpver
import wsclient
import plantask
import prback
import procs
import rectorprev
import remote
import rusttool
import selfrev
import sessmap
import specdoc
import usagemeter


def _open(path):
    """이 PC 에서 파일·폴더를 기본 프로그램으로 연다(보고서는 늘 쓰던 브라우저로). 못 열면 조용히 — 경로는 화면에 따로 보인다."""
    try:
        os.startfile(path)  # noqa: S606 — 이 앱이 방금 만든 파일·폴더만
    except (OSError, AttributeError):
        pass


class Ide4:
    def __init__(self, localdata, ide_root, ide_roots, terms, log, ai, blocked, rsp=lambda key: None):
        self.localdata, self.ide_root, self.ide_roots, self.terms, self.log = localdata, ide_root, ide_roots, terms, log
        self.ai = ai                                           # ai(글, 폴더, 종류, 도구, 차례 수, 모델) → ide.AiRun
        self.rsp = rsp                                         # 원격(SSH) 폴더 key → 접속 정보 또는 None
        self.runs = {}                                         # AI 실행 id → 그때의 자료(⑥ 변경분 줄 등)
        self.spruns = {}                                       # ⑨ 초안 실행 id → (폴더, 이름, 단계, 그때 지문 둘)
        self.hooks = idehooks.Hooks(os.path.join(localdata, "ide-hooks.json"), blocked, log)
        self.rector = rectorprev.Rector(log)
        self.deps = depgraph.Graph()
        self.smap = sessmap.SessionMap()
        self.php = phpindex.Php(os.path.join(localdata, "phpindex"), log)
        self.pfix = phpfix.Fix(self.php)
        self.fw = phpfw.Fw()
        self.old = phpold.Old()
        self.live = phpact.Live()
        self.gates, self.blocked = {}, blocked                  # 폴더 → 다른 AI 검수
        self.ws = wsclient.Hub()
        self.pv = phpver.Check(self._php_mine)
        self.sqs = {}                                          # SQL 이 볼 DB 구조 id → {tables, rels} (암호는 남기지 않는다)
        self.agents = agenttask.Agents(os.path.join(localdata, "agents"), ai, log)
        self.plans = plantask.Plans(os.path.join(localdata, "plans"), ai, log, self.agents.limits)
        self.lh = lochist.LocalHistory(os.path.join(localdata, "lochist"))
        self.procs = procs.Procs(localdata, log, blocked)

    def handle(self, name, d):
        fn = getattr(self, "do_" + name.replace(".", "_").replace("-", "_"), None) if name.replace(".", "").replace("-", "").isalnum() else None
        if not fn:
            raise ValueError("모르는 요청입니다: %s" % name)
        return fn(d)

    def root(self, d):
        return self.ide_root(d.get("root"))

    # ------------------------------------------------------ ④ 로컬 이력
    def do_lh_touch(self, d):
        self.lh.touch(self.root(d))
        return {"ok": True}

    def do_lh_list(self, d):
        r = self.root(d)
        self.lh.touch(r)
        if d.get("now"):
            self.lh.scan(r)
        return {"list": self.lh.events(r, str(d.get("path") or ""), 500)}

    def do_lh_read(self, d):
        return self.lh.read(self.root(d), str(d.get("path") or ""), str(d.get("ref") or ""))

    def do_lh_undelete(self, d):
        r = self.lh.undelete(self.root(d), str(d.get("path") or ""), str(d.get("ref") or ""))
        self.log("[작업대] 지운 파일 되살림 %s" % r["path"])
        return r

    # ------------------------------------------------------ 파일 나무 — 새 폴더·이름·복사본·지우기 (12-23)
    def _fs(self, d):
        """(원격 접속 정보, 작업 폴더) — 이 PC 폴더면 바뀌기 전 내용을 로컬 이력이 지켜보게 한다."""
        sp = self.rsp(d.get("root"))
        if sp:
            return sp, ""
        r = self.root(d)
        self.lh.touch(r)
        return None, r

    def _trash(self):
        return os.path.join(self.localdata, "ide-trash")

    def _fs_local(self, d):
        sp, r = self._fs(d)
        if sp:
            raise ValueError("원격(SSH) 폴더에서는 아직 안 됩니다 — 터미널에서 해 주세요")
        return r

    def do_fs_mkdir(self, d):
        sp, r = self._fs(d)
        v = remote.make_dir(sp, filetree.clean(d.get("path"))) if sp else filetree.mkdir(r, d.get("path"))
        self.log("[작업대] 새 폴더 %s" % v["path"])
        return v

    def do_fs_move(self, d):
        sp, r = self._fs(d)
        v = remote.move(sp, filetree.clean(d.get("path")), filetree.clean(d.get("to"))) if sp else filetree.move(r, d.get("path"), d.get("to"))
        self.log("[작업대] 이름 바꿈 %s → %s" % (v["from"], v["path"]))
        return v

    def do_fs_copy(self, d):
        v = filetree.copy(self._fs_local(d), d.get("path"))
        self.log("[작업대] 복사본 %s" % v["path"])
        return v

    def do_fs_trash(self, d):
        v = filetree.trash(self._fs_local(d), d.get("paths"), self._trash())
        self.log("[작업대] 휴지통으로 %s" % ", ".join(x["path"] for x in v["items"])[:300])
        return v

    def do_fs_restore(self, d):
        r, out, errs = self._fs_local(d), [], []
        for t in d.get("ids") or []:
            try:
                out.append(filetree.restore(r, t, self._trash())["path"])
            except ValueError as e:
                errs.append(str(e))
        if not out:
            raise ValueError(errs[0] if errs else "되살릴 것이 없습니다")
        self.log("[작업대] 휴지통에서 되살림 %s" % ", ".join(out)[:300])
        return {"paths": out, "errors": errs}

    def do_fs_list(self, d):
        return filetree.listing(self._fs_local(d), self._trash())

    # ------------------------------------------------------ Claude Code 에이전트(.claude/agents) 지우기 — 같은 휴지통으로 (12-23)
    def do_cc_agent_drop(self, d):
        r, f = self.root(d), str(d.get("file") or "")
        p = ccconfig._agent_path(d.get("scope"), r, f)          # 범위·파일 이름을 여기서 거른다
        base, rel = (ccconfig.home(), "agents/" + f) if d.get("scope") == "user" else (r, ".claude/agents/" + f)
        v = filetree.trash(base, [rel], self._trash())
        self.log("[작업대] 에이전트를 휴지통으로 %s" % p)
        return {"id": v["items"][0]["id"]}

    def do_cc_agent_undrop(self, d):
        r = self.root(d)
        return filetree.restore(ccconfig.home() if d.get("scope") == "user" else r, d.get("id"), self._trash())

    # ------------------------------------------------------ 골라 커밋 (12-17)
    def do_cm_list(self, d):
        return commitpick.listing(self.root(d))

    def do_cm_commit(self, d):
        r = commitpick.commit(self.root(d), d.get("message"), d.get("files"))
        self.log("[작업대] 커밋 %s · 파일 %d개 · %s" % (r["commit"], r["n"], self.root(d)))
        return r

    def do_cm_ai(self, d):
        r = self.root(d)
        return {"id": self.ai(commitpick.ai_prompt(r, d.get("files")), r, "commit", tools=(), turns=2).id}

    # ------------------------------------------------------ ⑤ 커버리지
    def do_cov(self, d):
        return covread.load(self.root(d), str(d.get("name") or ""))

    # ------------------------------------------------------ ⑥ AI 셀프 리뷰
    def do_sr_start(self, d):
        r = self.root(d)
        c = selfrev.collect(r, "branch" if d.get("scope") == "branch" else "work")
        info = {"base": c["base"], "files": c["files"], "skipped": c["skipped"], "cut": c["cut"], "rules": selfrev.rules(r)[0]}
        if not c["lines"]:
            return dict(info, id="", list=[])
        ar = self.ai(selfrev.prompt(r, c), r, "review", model="haiku" if d.get("fast") else "")
        self.runs = {k: v for k, v in self.runs.items() if k in ide.AiRun.RUNS}
        self.runs[ar.id] = c["lines"]
        return dict(info, id=ar.id)

    def do_sr_result(self, d):
        ar = ide.AiRun.RUNS.get(str(d.get("id") or ""))
        if not ar or ar.id not in self.runs:
            raise ValueError("그 리뷰가 없습니다(메신저가 다시 떴을 수 있음)")
        if ar.state == "running":
            return {"state": "running", "sec": int(time.time() - ar.t0), "tools": ar.tools}
        if ar.err:
            return {"state": "error", "error": ar.err}
        return {"state": "done", "list": selfrev.parse(ar.final, self.runs[ar.id])}

    def do_sr_rules(self, d):
        return {"path": selfrev.make_rules(self.root(d))}

    # ------------------------------------------------------ ⑧ 이벤트 훅
    def do_hk_view(self, d):
        return self.hooks.view(self.root(d))

    def do_hk_save(self, d):
        hs = d.get("hooks")
        if not isinstance(hs, list) or not all(isinstance(h, dict) for h in hs):
            raise ValueError("hooks 가 목록이 아닙니다")
        self.hooks.save(self.root(d), hs)
        return self.hooks.view(self.root(d))

    def do_hk_fire(self, d):
        r, path = self.root(d), str(d.get("path") or "").replace("\\", "/")
        if path:
            ide.resolve(r, path)
        return {"ids": self.hooks.fire(r, str(d.get("event") or ""), path)}

    # ------------------------------------------------------ ⑩ 세션 지도
    def do_sm_view(self, d):
        return self.smap.view(self.root(d), max(1, min(int(d.get("hours") or 24), 24 * 30)))

    def do_sm_clash(self, d):
        return sessmap.clashes(self.root(d))

    # ------------------------------------------------------ ⑪ 구독 한도 미터
    def do_um_view(self, d):
        return usagemeter.view()

    # ------------------------------------------------------ ⑦ 예약 에이전트 · 검토함
    def do_ag_view(self, d):
        v = self.agents.view()
        if d.get("short"):
            return {"new": v["new"], "now": (v["now"] or {}).get("name", "")}
        return v

    def do_ag_put(self, d):
        t = d.get("task")
        if not isinstance(t, dict):
            raise ValueError("task 가 없습니다")
        self.agents.put(self.root(d), t, str(t.get("id") or ""))
        return self.agents.view()

    def do_ag_act(self, d):
        act, tid = d.get("act"), str(d.get("id") or "")
        if act in ("drop", "droprun"):
            key = self.agents.drop(tid) if act == "drop" else self.agents.drop_run(tid)
            return dict(self.agents.view(), undo=key)
        if act == "discard":
            return dict(self.agents.view(), undo=tid) if self.agents.discard(tid) else self.agents.view()
        if act == "undo":
            self.agents.undo(tid)
        elif act == "undiscard":
            self.agents.undiscard(tid)
        elif act in ("on", "off"):
            self.agents.toggle(tid, act == "on")
        elif act == "run":
            self.agents.run_now(tid)
            self.agents.tick()
        elif act == "stop":
            self.agents.stop()
        elif act in ("done", "new"):
            self.agents.mark(tid, act)
        elif act == "diff":
            return self.agents.diff(tid)
        else:
            raise ValueError("모르는 act")
        return self.agents.view()

    # ------------------------------------------------------ ⑨ 스펙 3단 문서
    def do_sp_view(self, d):
        return {"list": specdoc.view(self.root(d))}

    def do_sp_new(self, d):
        return {"name": specdoc.new(self.root(d), d.get("title"), d.get("idea"))}

    def do_sp_edit(self, d):
        specdoc.edit(self.root(d), str(d.get("name") or ""), d.get("title"), d.get("idea"))
        return self.do_sp_view(d)

    def do_sp_make(self, d):
        r, n, st = self.root(d), str(d.get("name") or ""), str(d.get("stage") or "")
        txt, was, before = specdoc.prompt(r, n, st, d.get("note"))
        ar = self.ai(txt, r, "spec", model="haiku" if d.get("fast") else "")
        self.spruns = {k: v for k, v in self.spruns.items() if k in ide.AiRun.RUNS}
        self.spruns[ar.id] = (r, n, st, was, before)
        return {"id": ar.id}

    def do_sp_result(self, d):
        ar = ide.AiRun.RUNS.get(str(d.get("id") or ""))
        if ar and ar.state == "running":
            return {"state": "running", "sec": int(time.time() - ar.t0), "tools": ar.tools}
        info = self.spruns.pop(ar.id, None) if ar else None
        if not info:
            raise ValueError("그 실행이 없습니다(메신저가 다시 떴을 수 있음)")
        if ar.err:
            raise ValueError(ar.err)
        specdoc.put(info[0], info[1], info[2], ar.final, info[3], info[4])
        return {"state": "done"}

    def do_sp_ok(self, d):
        specdoc.approve(self.root(d), str(d.get("name") or ""), str(d.get("stage") or ""), d.get("on") is not False)
        return self.do_sp_view(d)

    def do_sp_tick(self, d):
        specdoc.tick(self.root(d), str(d.get("name") or ""), int(d.get("n") or 0), bool(d.get("done")))
        return self.do_sp_view(d)

    def do_sp_task(self, d):
        return {"text": specdoc.task_prompt(self.root(d), str(d.get("name") or ""), int(d.get("n") or 0))}

    # ------------------------------------------------------ ⑫ cron · 큐
    def do_cr_view(self, d):
        sp = self.rsp(d.get("root"))
        if not sp:
            return cronmon.local(self.root(d))
        c = remote.conn(sp)
        return cronmon.remote(sp, lambda cmd: c.exec(cmd)[1].decode("utf-8", "replace"))

    def do_cr_queue(self, d):
        kind = "mysql" if d.get("kind") == "mysql" else "sqlite"
        rp, conn = (self.root(d), None) if kind == "sqlite" else ("", d.get("conn"))
        names = [t["name"] for t in ide.db_tables(kind, rp, d.get("path"), conn) if t["type"] != "view"]
        return {"list": cronmon.queue(lambda q: ide.db_query(kind, q, rp, d.get("path"), conn)["rows"], names)}

    # ------------------------------------------------------ ⑭ Rector 미리 보기 (이름 바꾸기 미리 보기는 화면에서만)
    def do_rc_view(self, d):
        return self.rector.view(self.root(d))

    def do_rc_run(self, d):
        r, ps = self.root(d), d.get("paths") or []
        if d.get("apply"):
            self.lh.touch(r)
            self.lh.scan(r)                                    # 바뀌기 전 내용을 로컬 이력에
        return self.rector.start(r, ps if isinstance(ps, list) else [], bool(d.get("apply")))

    def do_rc_conf(self, d):
        return {"path": rectorprev.make_conf(self.root(d))}

    # ------------------------------------------------------ ⑬ 의존성 그래프
    def do_dg_view(self, d):
        r, dep = self.root(d), max(1, min(6, int(d.get("depth") or 2)))
        e, cut = self.deps.build(r)
        act = d.get("act") or ""
        if act == "pair":
            return {"list": depgraph.pair(e, str(d.get("a")), str(d.get("b")), dep)}
        if act == "inside":
            return {"list": depgraph.inside(e, str(d.get("a")), dep)}
        if act == "impact":                                    # paths 가 없으면 커밋 안 한 파일들
            ps = [str(p) for p in d.get("paths") or []] or [x["path"] for x in ide.changes(r)]
            return {"starts": [p for p in ps if p in e], "other": [p for p in ps if p not in e], "list": depgraph.impact(e, ps)[:2000]}
        if act == "rules":
            return {"path": depgraph.make_rules(r, e)}
        return depgraph.summary(r, e, cut, dep)

    # ------------------------------------------------------ ⑮ 계획 할 일 → 병렬 에이전트
    def do_pl_split(self, d):
        ts, warn = plantask.split(str(d.get("text") or "")[:200000])
        return {"list": ts, "warn": warn}

    def do_pl_view(self, d):
        if d.get("short"):
            return {"run": sum(t["state"] in plantask.LIVE for p in self.plans.view()["list"] for t in p["items"])}
        self.plans.tick()                                      # 한도가 풀렸으면 기다리던 것을 시작
        return self.plans.view(self.root(d))

    def _check(self, c):
        if isinstance(c, dict) and self.blocked(str(c.get("cmd") or "")):
            raise ValueError("시험 명령에 지우기·올리기 같은 위험한 것이 있습니다")
        return c

    # ------------------------------------------------------ 다른 AI 검수 (gatecheck.py, 12-16) — 지금 폴더에서 바꾼 것
    def do_gc_start(self, d):
        r, want = self.root(d), str(d.get("want") or "").strip()
        if not want:
            raise ValueError("무엇을 맡겼는지(또는 하려던 일) 적어 주세요")
        self._check(d)
        if self.gates.get(r, {}).get("state") == "running":
            raise ValueError("이미 검수하고 있습니다")
        at = "HEAD" if d.get("scope") != "branch" else selfrev.base_of(r)[1]
        if not at or selfrev.git(r, "rev-parse", "HEAD")[0]:
            raise ValueError("git 저장소가 아니거나 비교할 기준 브랜치를 못 찾았습니다")
        g = self.gates[r] = {"state": "running", "t": time.time(), "want": want, "res": None}

        def go():
            try:
                diff = selfrev.git(r, "diff", "--relative", "--no-ext-diff", "--no-color", "-U6", at)[1]
                for p in selfrev.git(r, "ls-files", "-o", "--exclude-standard", "-z")[1].split("\0")[:200]:
                    if p and not selfrev.skip(p):              # 아직 git 이 모르는 새 파일
                        diff += selfrev.git(r, "diff", "--no-index", "--no-color", "-U6", "--", os.devnull, p)[1]
                v = gatecheck.look(self.ai, r, want, diff, str(d.get("cmd") or "").strip(), str(d.get("model") or ""))
            except Exception as e:  # noqa: BLE001
                v = {"pass": False, "test": None, "items": [], "problems": [], "err": str(e)[:300]}
            g.update(state="done", res=dict(v, brief=gatecheck.brief(v), back="" if v["pass"] or v["err"] else gatecheck.feedback(v)), sec=int(time.time() - g["t"]))
            self.log("[작업대] 다른 AI 검수 — %s" % g["res"]["brief"])
        threading.Thread(target=go, daemon=True, name="gate").start()
        return g

    def do_gc_view(self, d):
        g = self.gates.get(self.root(d))
        return dict(g, sec=g.get("sec") or int(time.time() - g["t"])) if g else {"state": ""}

    def do_pl_start(self, d):
        picks = [int(n) for n in d.get("picks") or []]
        pid = self.plans.start(self.root(d), d.get("title"), str(d.get("text") or "")[:200000], picks, d.get("par"), d.get("model") or "", d.get("extra") or "", self._check(d.get("check")))
        return dict(self.plans.view(self.root(d)), id=pid)

    def do_pl_act(self, d):
        act, pid, n = d.get("act"), str(d.get("id") or ""), int(d.get("n") or 0)
        if act == "diff":
            return self.plans.diff(pid, n)
        if act == "clash":
            return {"list": self.plans.clash(pid)}
        fn = {"again": lambda: self.plans.again(pid, n, d.get("note")), "stop": lambda: self.plans.stop(pid, n), "gather": lambda: self.plans.gather(pid), "accept": lambda: self.plans.accept(pid, n), "drop": lambda: self.plans.drop(pid)}.get(act)
        if not fn:
            raise ValueError("모르는 act")
        fn()
        return self.plans.view(self.root(d))

    # ------------------------------------------------------ 프로세스 (12-16) — 개발 서버·큐 워커를 한곳에서
    def do_pr_view(self, d):
        return self.procs.count() if d.get("short") else self.procs.view(self.root(d))

    def do_pr_put(self, d):
        i = self.procs.put(self.root(d), d)
        if d.get("start"):
            self.procs.start(i)
        return dict(self.procs.view(self.root(d)), id=i)

    def do_pr_act(self, d):
        act, i = d.get("act"), str(d.get("id") or "")
        if act in ("start", "stop", "restart", "drop"):
            getattr(self.procs, act)(i)
        elif act in ("auto", "noauto"):
            self.procs.flag(i, act == "auto")
        elif act in ("allon", "alloff"):
            self.procs.all(self.root(d), act == "allon")
        else:
            raise ValueError("모르는 act")
        return self.procs.view(self.root(d))

    def do_pr_log(self, d):
        return self.procs.tail(str(d.get("id") or ""), int(d.get("at") or 0))

    # ------------------------------------------------------ 3차(12-19) IDE 수준 — 모두 찾기·자동 시험·3단 병합·.http 반복 (ideplus.py)
    def do_sa_sym(self, d):
        r = self.root(d)
        x = self.php.index(r)
        php = x if x.state == "on" else None                  # 다 만든 PHP 색인이 있으면 PHP 는 거기서, 없으면 git grep 으로 하고 색인은 뒤에서 만들기 시작
        if php is None and ideplus._in_git(r):
            self.php.warm(r)
        return ideplus.symbols(r, d.get("q"), int(d.get("limit") or 60), bool(d.get("vendor")), php, str(d.get("part") or "all"))

    def do_at_related(self, d):
        return ideplus.related_tests(self.root(d), d.get("kind"), d.get("paths"))

    def do_mg_list(self, d):
        return {"files": ideplus.unmerged(self.root(d))}

    def do_mg_load(self, d):
        return ideplus.merge_load(self.root(d), d.get("path"))

    def do_hr_data(self, d):
        return ideplus.read_data(self.root(d), d.get("path"))

    # ------------------------------------------------------ PHP 깊이 — 색인·계층·이름 바꾸기
    def do_ph_warm(self, d):
        return self.php.warm(self.root(d))

    def do_ph_sym(self, d):
        return self.php.sym(self.root(d), d)

    def do_ph_impl(self, d):
        return self.php.impl(self.root(d), d)

    def do_ph_lens(self, d):
        return self.php.lens(self.root(d), str(d.get("path") or ""))

    def do_ph_tree(self, d):
        return self.php.tree(self.root(d), d)

    def do_ph_uses(self, d):
        return self.php.uses(self.root(d), d)

    def do_ph_taken(self, d):
        return self.php.taken(self.root(d), d)

    def do_ph_actions(self, d):
        return self.pfix.actions(self.root(d), d)

    def do_ph_choices(self, d):
        return self.pfix.choices(self.root(d), d)

    def do_ph_make(self, d):
        return self.pfix.make(self.root(d), d)

    def do_ph_hints(self, d):
        return self.pfix.hints(self.root(d), d)

    # ------------------------------------------------------ PHP 문자열 안의 SQL (phpsql.py) — 구조만 읽고 SQL 은 돌리지 않는다
    def do_sq_use(self, d):
        kind = "mysql" if d.get("kind") == "mysql" else "sqlite"
        rp, conn = (self.root(d), None) if kind == "sqlite" else ("", d.get("conn"))
        v, i = ide.db_schema(kind, rp, d.get("path"), conn), secrets.token_hex(8)
        self.sqs[i] = v
        for k in list(self.sqs)[:-12]:
            del self.sqs[k]
        return {"id": i, "tables": len(v["tables"])}

    def _sq(self, d):
        """→ (글, 구조, 잃어버렸나)"""
        i, text = str(d.get("db") or ""), str(d.get("text") or "")
        return "" if len(text) > 3_000_000 else text, self.sqs.get(i) or {}, bool(i) and i not in self.sqs

    def do_sq_scan(self, d):
        text, v, gone = self._sq(d)
        return dict(phpsql.scan(text, v.get("tables")), gone=gone)

    def do_sq_complete(self, d):
        text, v, _g = self._sq(d)
        return phpsql.complete(text, int(d.get("off") or 0), v.get("tables"), v.get("rels"))

    def do_sq_hover(self, d):
        text, v, _g = self._sq(d)
        return phpsql.hover(text, int(d.get("off") or 0), v.get("tables"))

    def do_sq_at(self, d):
        return {"sql": phpsql.at(self._sq(d)[0], int(d.get("off") or 0))}

    # ------------------------------------------------------ Laravel·Symfony 의 문자열 이름 (phpfw.py)
    def do_fw_scan(self, d):
        r, path, text = self.root(d), str(d.get("path") or ""), str(d.get("text") or "")
        v = self.fw.scan(r, path, text)
        x = self.php.index(r)
        if v["kind"] == "laravel" and x.state == "on" and len(text) <= 3_000_000 and ("wire:" in text or "Route::" in text):   # 문자열·화면에서 부르는 메서드(12-16)
            a = phpact.scan(r, path, text, x.refresh(), self.live)
            v = dict(v, links=v["links"] + a["links"], probs=v["probs"] + a["probs"])
        if path.lower().endswith((".php", ".inc", ".ctp", ".phtml", ".module")):        # include 경로 · WordPress·CodeIgniter·CakePHP·Yii 이름(phpold.py, 12-16)
            a = self.old.scan(r, path, text)
            v = dict(v, kind=v["kind"] or a["kind"], links=v["links"] + a["links"], probs=v["probs"] + a["probs"])
        return v

    def do_fw_complete(self, d):
        r, x = self.root(d), self.php.index(self.root(d))
        a = phpact.complete(r, str(d.get("path") or ""), str(d.get("text") or ""), int(d.get("off") or 0), x, self.live) if x.state == "on" else None
        a = a or self.fw.complete(r, str(d.get("path") or ""), str(d.get("text") or ""), int(d.get("off") or 0))
        return a if a.get("list") else self.old.complete(r, str(d.get("path") or ""), str(d.get("text") or ""), int(d.get("off") or 0))

    # ------------------------------------------------------ GitLab MR (gitlab.py, 12-16) — 읽기만. 폴더로 열기는 chat.py ide_task_action act=mr
    def do_gl_list(self, d):
        r = self.root(d)
        m = gitlab.remote(r)
        base = re.sub(r"/+$", "", str(d.get("base") or "")).lower() or m["base"]
        if not re.fullmatch(r"https?://[^/\s@]+", base) or base.split("//")[1].split(":")[0] != m["base"].split("//")[1].split(":")[0]:
            raise ValueError("서버 주소는 이 저장소의 원격과 같은 곳이어야 합니다(http://… 나 https://…)")
        out = dict(m, base=base, key=bool(gitlab.KEYS and gitlab.KEYS.has(base)), list=[], err="")
        if out["key"]:
            try:
                out["list"] = gitlab.mrs(r, base, "mine" if d.get("mine") else "")
            except RuntimeError as e:
                out["err"] = str(e)
        return out

    def do_gl_key(self, d):
        base, tok = re.sub(r"/+$", "", str(d.get("base") or "")).lower(), str(d.get("token") or "").strip()
        if not re.fullmatch(r"https?://[^/\s@]+", base):
            raise ValueError("서버 주소가 이상합니다")
        if tok:
            who = gitlab.call(base, "user", token=tok)            # 되는 토큰만 남긴다
        gitlab.KEYS.put(base, tok)
        self.log("[작업대] GitLab 토큰 %s — %s" % ("저장" if tok else "지움", base))
        return {"ok": True, "who": (who.get("name") or who.get("username")) if tok else ""}

    def do_gl_see(self, d):
        """MR 하나 자세히 — 검사·충돌·말, 실패한 작업의 로그 끝."""
        ref = str(d.get("url") or "")
        if not gitlab.parse(ref):
            raise ValueError("MR 주소가 아닙니다")
        cur = prback.look(ref)
        lg = prback.logs(ref, cur["bad"]) if d.get("logs") else []
        return dict(cur, logs=lg, text=prback.prompt(ref, cur, {"ci": cur["bad"], "conflict": cur["conflict"], "said": []}, lg) if d.get("logs") else "")

    # ------------------------------------------------------ WebSocket (wsclient.py, 12-16)
    def do_ws_open(self, d):
        self.log("[작업대] WebSocket %s" % str(d.get("url"))[:120])
        return self.ws.open(d)

    def do_ws_view(self, d):
        return self.ws.view(d.get("id"), d.get("since"))

    def do_ws_send(self, d):
        self.ws.get(d.get("id")).send(str(d.get("text") or ""))
        return {"ok": True}

    def do_ws_close(self, d):
        self.ws.get(d.get("id")).close()
        return {"ok": True}

    def do_ws_once(self, d):
        return self.ws.once(d)

    # ------------------------------------------------------ 그림 diff (12-16)
    def do_im_pair(self, d):
        return ide.image_pair(self.root(d), str(d.get("path") or ""), str(d.get("ref") or "HEAD"))

    # ------------------------------------------------------ PHP 버전 검사 (phpver.py, 12-16)
    def _php_mine(self, root):
        """이 폴더(또는 vendor)가 직접 만든 함수인가 — 색인이 있을 때만."""
        x = self.php.index(root)
        return lambda n: x.state == "on" and any(m["file"] != phpindex.BUILTIN for m in x.fns.get(n, []))

    def do_pv_one(self, d):
        r, hi = self.root(d), str(d.get("hi") or "")
        return {"list": phpver.one(str(d.get("text") or ""), phpver.project(r), hi if hi in phpver.VERS else phpver.TOP, self._php_mine(r), self.pv.con.get(r, ()))}

    def do_pv_start(self, d):
        self.pv.start(self.root(d), str(d.get("hi") or ""))
        return self.pv.view(self.root(d))

    def do_pv_view(self, d):
        return self.pv.view(self.root(d))

    def do_pv_fix(self, d):
        r = self.root(d)
        self.lh.touch(r)
        self.lh.scan(r)                                        # 바뀌기 전 내용을 로컬 이력에
        v = self.pv.fix(r, str(d.get("rule") or ""), os.path.join(self.localdata, "ide-backup"))
        self.log("[작업대] PHP 버전 검사 고침 %s — %d곳 · 파일 %d" % (d.get("rule"), v["n"], v["files"]))
        return v

    def do_pv_copy(self, d):
        """고친 사본 — 뜻이 같은 것을 모두 고친 파일만 다른 빈 폴더에. 원본은 그대로(12-19 옛 PHP 진단에서 옮김)."""
        r = self.root(d)
        v = self.pv.copy_fixed(r, str(d.get("dest") or ""))
        self.log("[작업대] PHP 버전 검사 고친 사본 %s → %s — %d곳 · 파일 %d" % (r, v["dest"], v["n"], v["files"]))
        if d.get("open") and v["files"]:
            _open(v["dest"])
        return v

    def do_pv_report(self, d):
        """보고서 한 장(HTML) — LOCALDATA\\php-report 에 저장하고 연다. 작업 폴더에는 아무것도 쓰지 않는다(12-19 옛 PHP 진단에서 옮김)."""
        r = self.root(d)
        dead = None
        try:
            x = self.php.index(r)
            if x.state == "on":                                # 색인이 있을 때만 「안 쓰는 코드」 절을 넣는다(없으면 만드는 데 오래 걸린다)
                dead = phpdead.find(x.refresh())
        except Exception as e:  # noqa: BLE001 — 보고서 본문은 그대로 낸다
            self.log("[작업대] 보고서 — 안 쓰는 코드 건너뜀: %s" % e)
        page = self.pv.report(r, dead)
        out = os.path.join(self.localdata, "php-report")
        os.makedirs(out, exist_ok=True)
        name = re.sub(r"[^\w.-]+", "_", os.path.basename(os.path.normpath(r)))[:40] or "php"
        p = os.path.join(out, "%s-PHP%s-%s.html" % (name, self.pv.run[r]["hi"], time.strftime("%Y%m%d-%H%M%S")))
        with open(p, "w", encoding="utf-8") as f:
            f.write(page)
        if d.get("open", True):
            _open(p)
        return {"path": p, "dead": len((dead or {}).get("items") or [])}

    def do_pv_reports(self, d):
        """보고서 폴더 열기."""
        out = os.path.join(self.localdata, "php-report")
        os.makedirs(out, exist_ok=True)
        _open(out)
        return {"path": out}

    def do_ph_move(self, d):
        """클래스를 다른 네임스페이스로 — 바꿀 자리만 (phpmove.py)."""
        x = self.php.index(self.root(d)).refresh()
        return phpmove.plan(x, self.php._sym(x, d)["cls"], str(d.get("target") or ""))

    def do_ph_mvcls(self, d):
        """옮기기의 파일 — 작업 폴더 안의 .php 만, 있는 파일은 덮지 않는다."""
        r, a, b = self.root(d), str(d.get("path") or ""), str(d.get("to") or "")
        if not a.lower().endswith(".php") or not b.lower().endswith(".php"):
            raise ValueError("PHP 파일만 옮깁니다")
        src, dst = ide.resolve(r, a), ide.resolve(r, b)
        if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(src):
            raise ValueError("이미 있는 파일입니다 — " + b)
        self.lh.touch(r)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.rename(src, dst)
        self.log("[작업대] 클래스 파일 옮김 %s → %s" % (a, b))
        return {"path": b}

    def do_ph_test(self, d):
        return phpmove.test_of(self.php.index(self.root(d)).refresh(), d)

    def do_ph_testnew(self, d):
        return phpmove.test_new(self.php.index(self.root(d)).refresh(), d)

    def do_js_format(self, d):
        """코드 정리 — 프로젝트의 Biome·Prettier (jstool.py). 글만 돌려준다."""
        return jstool.fmt(self.root(d), self._jsp(d), str(d.get("text") or ""))

    def do_js_lintat(self, d):
        return jstool.lint_at(self.root(d), self._jsp(d))

    def do_js_lint(self, d):
        """ESLint 밑줄 — 설정 파일이 코드라서 화면이 폴더마다 한 번 물은 뒤에만 부른다."""
        return jstool.lint(self.root(d), self._jsp(d), str(d.get("text") or ""))

    def do_js_vues(self, d):
        return jstool.vues(self.root(d), self._jsp(d))

    def do_js_test(self, d):
        return jstool.test_of(self.root(d), self._jsp(d))

    def do_js_testnew(self, d):
        return jstool.test_new(self.root(d), self._jsp(d))

    def do_go_format(self, d):
        """코드 정리 — gofmt 또는 프로젝트의 golangci-lint 규칙 (gotool.py). 글만 돌려준다."""
        return gotool.fmt(self.root(d), self._jsp(d), str(d.get("text") or ""))

    def do_go_lintat(self, d):
        return gotool.lint_at(self.root(d), self._jsp(d))

    def do_go_lint(self, d):
        """golangci-lint — 저장된 그 패키지. 화면이 폴더마다 한 번 물은 뒤에만 부른다."""
        return gotool.lint(self.root(d), self._jsp(d))

    def do_go_test(self, d):
        return gotool.test_of(self.root(d), self._jsp(d))

    def do_go_testnew(self, d):
        return gotool.test_new(self.root(d), self._jsp(d))

    def do_go_src(self, d):
        """표준 라이브러리·받아 둔 모듈의 원본 — 읽기만(작업 폴더 밖이지만 Go 가 쓰는 두 자리만)."""
        return gotool.src(self.root(d), str(d.get("full") or ""))

    def do_rs_info(self, d):
        return rusttool.info(self.root(d))

    def do_rs_format(self, d):
        """코드 정리 — rustfmt (rusttool.py). 글만 돌려준다."""
        return rusttool.fmt(self.root(d), self._jsp(d), str(d.get("text") or ""))

    def do_rs_tests(self, d):
        return rusttool.tests(str(d.get("text") or ""))

    def do_rs_test(self, d):
        return rusttool.test_of(self.root(d), self._jsp(d), str(d.get("text") or ""), int(d.get("line") or 1))

    def do_rs_src(self, d):
        """표준 라이브러리·받아 둔 크레이트의 원본 — 읽기만(작업 폴더 밖이지만 cargo 가 쓰는 자리만)."""
        return rusttool.src(self.root(d), str(d.get("full") or ""))

    def do_jv_info(self, d):
        return javatool.info(self.root(d))

    def do_jv_tests(self, d):
        return javatool.tests(str(d.get("text") or ""))

    def do_jv_test(self, d):
        return javatool.test_of(self.root(d), self._jsp(d))

    def do_jv_testnew(self, d):
        return javatool.test_new(self.root(d), self._jsp(d))

    def do_jv_run(self, d):
        """main 실행 — 언어 서버가 준 클래스패스를 인자 파일로 적고 칠 명령을 돌려준다(치는 것은 화면의 터미널)."""
        return javatool.run_args(self.root(d), d.get("cp"), d.get("main"))

    def do_cs_info(self, d):
        return cstool.info(self.root(d))

    def do_cs_src(self, d):
        """라이브러리를 되돌린 코드 — 읽기만."""
        return cstool.src(str(d.get("full") or ""))

    def do_cs_tests(self, d):
        return cstool.tests(str(d.get("text") or ""))

    def do_cs_test(self, d):
        return cstool.test_of(self.root(d), self._jsp(d))

    def do_cs_testnew(self, d):
        return cstool.test_new(self.root(d), self._jsp(d))

    def do_cs_run(self, d):
        """Main 이 든 파일 → 칠 명령(치는 것은 화면의 터미널)."""
        return cstool.run_cmd(self.root(d), self._jsp(d))

    def do_ls_mv(self, d):
        """이름 바꾸기에 딸린 파일 옮기기 — 작업 폴더 안의 같은 종류(.java·.rs·.cs)만, 있는 파일은 덮지 않는다."""
        r, a, b = self.root(d), str(d.get("path") or ""), str(d.get("to") or "")
        e = os.path.splitext(a)[1].lower()
        if e not in (".java", ".rs", ".cs") or os.path.splitext(b)[1].lower() != e:
            raise ValueError("이 파일은 옮기지 않습니다 — " + a)
        src, dst = ide.resolve(r, a), ide.resolve(r, b)
        if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(src):
            raise ValueError("이미 있는 파일입니다 — " + b)
        self.lh.touch(r)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.rename(src, dst)
        self.log("[작업대] 파일 이름 바꿈 %s → %s" % (a, b))
        return {"path": b}

    def _jsp(self, d):
        p = str(d.get("path") or "").replace("\\", "/")
        ide.resolve(self.root(d), p)                           # 작업 폴더 밖이면 여기서 멈춘다
        return p

    def do_ph_dead(self, d):
        """안 쓰는 PHP 코드 찾기 (phpdead.py) — 읽기만."""
        return phpdead.find(self.php.index(self.root(d)).refresh())

    def do_ph_format(self, d):
        """코드 정리 — 프로젝트의 Pint·PHP-CS-Fixer·phpcbf (phpfmt.py). 글만 돌려준다."""
        return phpfmt.run(self.root(d), str(d.get("path") or ""), str(d.get("text") or ""))

    def do_ph_callers(self, d):
        return self.php.callers(self.root(d), d)

    def do_ph_callees(self, d):
        return self.php.callees(self.root(d), d)

    def do_ph_mvfile(self, d):
        """클래스 이름을 바꾼 뒤 파일 이름도 — 같은 폴더 안에서 .php 만, 있는 파일은 덮지 않는다."""
        r, a = self.root(d), str(d.get("path") or "")
        n = str(d.get("name") or "")
        if not a.lower().endswith(".php") or not n.isidentifier():
            raise ValueError("파일 이름을 바꿀 수 없습니다")
        b = (a.rsplit("/", 1)[0] + "/" if "/" in a else "") + n + ".php"
        src, dst = ide.resolve(r, a), ide.resolve(r, b)
        if os.path.exists(dst) and os.path.normcase(dst) != os.path.normcase(src):
            raise ValueError("이미 있는 파일입니다 — " + b)
        self.lh.touch(r)
        os.rename(src, dst)
        self.log("[작업대] 파일 이름 바꿈 %s → %s" % (a, b))
        return {"path": b}
