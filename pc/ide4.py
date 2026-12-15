"""작업대 4차 기능(12-15) 요청 나누기 — /api/ide/x/<이름> 하나로 받아 기능 모듈로 넘긴다. 화면은 ide4.js.

chat.py 는 Ide4(...) 를 하나 만들고 handle(이름, 값) 만 부른다(작업대 켜짐·토큰 검사는 chat.py 가 먼저 한다).
"""
import os
import secrets
import time

import agenttask
import covread
import cronmon
import depgraph
import ide
import idehooks
import lochist
import phpfix
import phpfw
import phpindex
import phpsql
import plantask
import procs
import rectorprev
import remote
import selfrev
import sessmap
import specdoc
import usagemeter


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
        if act == "drop":
            self.agents.drop(tid)
        elif act in ("on", "off"):
            self.agents.toggle(tid, act == "on")
        elif act == "run":
            self.agents.run_now(tid)
            self.agents.tick()
        elif act == "stop":
            self.agents.stop()
        elif act in ("done", "new"):
            self.agents.mark(tid, act)
        elif act == "discard":
            self.agents.discard(tid)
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

    def do_pl_start(self, d):
        picks = [int(n) for n in d.get("picks") or []]
        pid = self.plans.start(self.root(d), d.get("title"), str(d.get("text") or "")[:200000], picks, d.get("par"), d.get("model") or "", d.get("extra") or "")
        return dict(self.plans.view(self.root(d)), id=pid)

    def do_pl_act(self, d):
        act, pid, n = d.get("act"), str(d.get("id") or ""), int(d.get("n") or 0)
        if act == "diff":
            return self.plans.diff(pid, n)
        if act == "clash":
            return {"list": self.plans.clash(pid)}
        fn = {"again": lambda: self.plans.again(pid, n, d.get("note")), "stop": lambda: self.plans.stop(pid, n), "gather": lambda: self.plans.gather(pid), "drop": lambda: self.plans.drop(pid)}.get(act)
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
        return self.fw.scan(self.root(d), str(d.get("path") or ""), str(d.get("text") or ""))

    def do_fw_complete(self, d):
        return self.fw.complete(self.root(d), str(d.get("path") or ""), str(d.get("text") or ""), int(d.get("off") or 0))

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
