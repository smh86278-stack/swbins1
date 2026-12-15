"""작업대 4차 기능(12-15) 요청 나누기 — /api/ide/x/<이름> 하나로 받아 기능 모듈로 넘긴다. 화면은 ide4.js.

chat.py 는 Ide4(...) 를 하나 만들고 handle(이름, 값) 만 부른다(작업대 켜짐·토큰 검사는 chat.py 가 먼저 한다).
"""
import os

import covread
import lochist


class Ide4:
    def __init__(self, localdata, ide_root, ide_roots, terms, log):
        self.localdata, self.ide_root, self.ide_roots, self.terms, self.log = localdata, ide_root, ide_roots, terms, log
        self.lh = lochist.LocalHistory(os.path.join(localdata, "lochist"))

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
