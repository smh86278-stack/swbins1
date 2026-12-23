# -*- coding: utf-8 -*-
"""Ⓘ9f 작업대 원격(SSH) 폴더 — 서버의 폴더를 작업대에서 열고 고친다.

· 로그인은 **SSH 키만** — ~/.ssh/config 의 별칭·IdentityFile, ssh-agent, ~/.ssh/id_* 를 paramiko 가 쓴다. 비밀번호는 받지도 저장하지도 않는다.
  암호 걸린 키는 ssh-agent 에 올려 두면 된다.
· 처음 보는 서버는 막는다(known_hosts 에 없으면 UnknownHost) — 화면이 지문을 보여 주고 사람이 「믿기」를 눌러야 known_hosts 에 적는다.
· 파일은 SFTP, git·찾기는 그 폴더에서 원격 명령(git·find·grep — 서버는 POSIX 셸이라고 본다).
· 폴더 밖은 못 보게 상대 경로를 검사하고, 링크로 나가는 것은 서버의 realpath(SFTP normalize)로 다시 본다.
· 터미널은 이 PC 의 ssh(OpenSSH)로 그 폴더에 들어간다 — 같은 ~/.ssh/config·known_hosts 를 쓴다.
paramiko(LGPL, 이 PC 엔 깔려 있음)가 없으면 HAVE=False 로 화면에 「pip install paramiko」 를 알린다.
"""
import base64
import hashlib
import os
import posixpath
import re
import shlex
import shutil
import stat as _st
import threading
import time

try:
    import paramiko
    HAVE, WHY = True, ""
except ImportError:                                   # pragma: no cover
    paramiko, HAVE, WHY = None, False, "원격(SSH) 폴더는 paramiko 가 있어야 합니다 — 터미널에서 「pip install --user paramiko」"

import ide

HOME_SSH = os.path.join(os.path.expanduser("~"), ".ssh")
CONNECT_TIMEOUT = 12
CMD_TIMEOUT = 60
IDLE_CLOSE = 600                                       # 10분 안 쓰면 연결을 닫는다


def ssh_config_path():
    return os.environ.get("DNC_SSH_CONFIG") or os.path.join(HOME_SSH, "config")


def known_hosts_path():
    return os.environ.get("DNC_SSH_KNOWN") or os.path.join(HOME_SSH, "known_hosts")


class UnknownHost(ValueError):
    """known_hosts 에 없는 서버 — 화면이 지문을 보여 주고 믿을지 묻는다."""

    def __init__(self, host, key):
        self.host, self.key = host, key
        self.fingerprint = fingerprint(key)
        super().__init__("처음 보는 서버입니다(%s) — 지문 %s 을(를) 확인한 뒤 믿어 주세요" % (host, self.fingerprint))


def fingerprint(key):
    return "SHA256:" + base64.b64encode(hashlib.sha256(key.asbytes()).digest()).decode("ascii").rstrip("=")


# ---------------------------------------------------------------- 「별칭:/경로」 읽기
_SPEC = re.compile(r"^(?:ssh://)?(?:(?P<user>[^@\s/:]+)@)?(?P<host>\[[^\]]+\]|[^\s/:@]+)(?::(?P<port>\d{1,5}))?(?::|(?=/))(?P<path>/.*)?$")


def parse_spec(s):
    """「별칭:/경로」 · 「user@host:/경로」 · 「ssh://user@host:22/경로」 → {user, host, port, path}. 경로는 절대 경로만."""
    s = str(s or "").strip()
    m = _SPEC.match(s)
    if not m or not m.group("path"):
        raise ValueError("「SSH 별칭:/서버의/절대/경로」 꼴로 적어 주세요 — 예: myserver:/var/www/app · deploy@10.0.0.5:/srv/app")
    path = posixpath.normpath(m.group("path"))
    if not path.startswith("/") or "\0" in path:
        raise ValueError("서버 경로는 / 로 시작하는 절대 경로여야 합니다")
    port = int(m.group("port")) if m.group("port") else None
    if port is not None and not (0 < port < 65536):
        raise ValueError("포트가 틀렸습니다")
    return {"user": m.group("user") or "", "host": m.group("host").strip("[]"), "port": port, "path": path}


def spec_text(sp):
    return "%s%s%s:%s" % (sp["user"] + "@" if sp.get("user") else "", sp["host"], ":%d" % sp["port"] if sp.get("port") else "", sp["path"])


def root_url(sp):
    return "ssh://%s%s%s%s" % (sp["user"] + "@" if sp.get("user") else "", sp["host"], ":%d" % sp["port"] if sp.get("port") else "", sp["path"])


def _host_cfg(sp):
    """~/.ssh/config 를 따라 실제 접속 값 — {hostname, port, user, keys, alias}."""
    cfg = {}
    p = ssh_config_path()
    if HAVE and os.path.isfile(p):
        try:
            cfg = paramiko.SSHConfig.from_path(p).lookup(sp["host"])
        except Exception:                               # noqa: BLE001 — 설정 파일이 이상해도 별칭 없이 시도
            cfg = {}
    keys = [os.path.expanduser(k) for k in (cfg.get("identityfile") or [])]
    return {"alias": sp["host"], "hostname": cfg.get("hostname") or sp["host"],
            "port": sp.get("port") or int(cfg.get("port") or 22), "user": sp.get("user") or cfg.get("user") or os.environ.get("USERNAME") or os.environ.get("USER") or "",
            "keys": [k for k in keys if os.path.isfile(k)]}


def _kh_name(hc):
    return hc["hostname"] if hc["port"] == 22 else "[%s]:%d" % (hc["hostname"], hc["port"])


class _Reject(paramiko.MissingHostKeyPolicy if HAVE else object):
    def missing_host_key(self, client, hostname, key):
        raise UnknownHost(hostname, key)


# ---------------------------------------------------------------- 연결
class Conn:
    def __init__(self, sp):
        self.sp, self.hc = sp, _host_cfg(sp)
        self.cli = self.sftp = None
        self.lock = threading.RLock()
        self.used = time.time()

    def _connect(self):
        if not HAVE:
            raise ValueError(WHY)
        hc = self.hc
        cli = paramiko.SSHClient()
        kh = known_hosts_path()
        if os.path.isfile(kh):
            try:
                cli.load_host_keys(kh)
            except (OSError, paramiko.SSHException):
                pass
        cli.set_missing_host_key_policy(_Reject())
        try:
            cli.connect(hc["hostname"], port=hc["port"], username=hc["user"] or None, key_filename=hc["keys"] or None,
                        allow_agent=True, look_for_keys=True, timeout=CONNECT_TIMEOUT, banner_timeout=CONNECT_TIMEOUT,
                        auth_timeout=CONNECT_TIMEOUT, password=None, passphrase=None)
        except UnknownHost:
            cli.close()
            raise
        except paramiko.PasswordRequiredException:
            cli.close()
            raise ValueError("키에 암호가 걸려 있습니다 — ssh-agent 에 키를 올린 뒤(ssh-add) 다시 해 주세요(비밀번호는 받지 않습니다)")
        except paramiko.BadHostKeyException as e:
            cli.close()
            raise ValueError("서버 키가 known_hosts 와 다릅니다(%s) — 서버가 바뀐 게 아니라면 접속하지 마세요" % e.hostname)
        except paramiko.AuthenticationException:
            cli.close()
            raise ValueError("SSH 키 로그인이 거절됐습니다(%s@%s) — 서버 authorized_keys 에 이 PC 공개 키가 있는지 봐 주세요"
                             % (hc["user"] or "?", hc["hostname"]))
        except (OSError, paramiko.SSHException, EOFError) as e:
            t = cli.get_transport()
            refused = bool(t and t.is_active() and not t.is_authenticated())   # 키를 다 써 봤는데 안 됨 — paramiko 는 마지막 키 읽기 오류를 낼 때가 있다
            cli.close()
            if refused:
                raise ValueError("SSH 키 로그인이 거절됐습니다(%s@%s) — 서버 authorized_keys 에 이 PC 공개 키가 있는지 봐 주세요"
                                 % (hc["user"] or "?", hc["hostname"]))
            raise ValueError("서버에 접속하지 못했습니다(%s:%d) — %s" % (hc["hostname"], hc["port"], e))
        self.cli, self.sftp = cli, cli.open_sftp()

    def _alive(self):
        t = self.cli and self.cli.get_transport()
        return bool(t and t.is_active())

    def run(self, fn):
        """연결해서 fn(self) — 끊겨 있으면 한 번 다시 잇는다."""
        with self.lock:
            self.used = time.time()
            for i in (0, 1):
                if not self._alive():
                    self.close()
                    self._connect()
                try:
                    return fn(self)
                except (EOFError, paramiko.SSHException, ConnectionError, OSError) as e:
                    if isinstance(e, OSError) and not isinstance(e, ConnectionError) and self._alive():
                        raise ValueError("서버 파일 작업이 거절됐습니다 — %s" % (e.strerror or e))   # 권한·없는 파일 — 다시 이어도 같다
                    self.close()
                    if i:
                        raise ValueError("서버 연결이 끊겼습니다 — %s" % e)

    def exec(self, cmd, timeout=CMD_TIMEOUT):
        """원격 명령 → (코드, stdout 바이트, stderr 글)."""
        def go(c):
            ch = c.cli.get_transport().open_session(timeout=CONNECT_TIMEOUT)
            ch.settimeout(timeout)
            ch.exec_command(cmd)
            out, err = bytearray(), bytearray()
            t0 = time.time()
            while True:
                if ch.recv_ready():
                    out += ch.recv(65536)
                elif ch.recv_stderr_ready():
                    err += ch.recv_stderr(65536)
                elif ch.exit_status_ready() and not ch.recv_ready() and not ch.recv_stderr_ready():
                    break
                else:
                    if time.time() - t0 > timeout:
                        ch.close()
                        raise ValueError("서버 명령이 %d초 안에 끝나지 않았습니다" % timeout)
                    time.sleep(0.01)
                if len(out) > 8 * 1024 * 1024:
                    ch.close()
                    break
            code = ch.recv_exit_status() if ch.exit_status_ready() else -1
            ch.close()
            return code, bytes(out), bytes(err).decode("utf-8", "replace")
        return self.run(go)

    def close(self):
        for x in (self.sftp, self.cli):
            try:
                x and x.close()
            except Exception:                             # noqa: BLE001
                pass
        self.cli = self.sftp = None


_POOL, _PLOCK = {}, threading.Lock()


def conn(sp):
    k = (sp.get("user"), sp["host"], sp.get("port"))
    with _PLOCK:
        now = time.time()
        for kk, c in list(_POOL.items()):              # 오래 안 쓴 연결은 닫는다
            if kk != k and now - c.used > IDLE_CLOSE and c.lock.acquire(blocking=False):
                try:
                    c.close()
                    _POOL.pop(kk, None)
                finally:
                    c.lock.release()
        c = _POOL.get(k)
        if not c:
            c = _POOL[k] = Conn(sp)
        return c


def close_all():
    with _PLOCK:
        for c in _POOL.values():
            c.close()
        _POOL.clear()


def check(sp):
    """폴더 더하기 전 — 접속·폴더가 있는지. 처음 보는 서버면 UnknownHost."""
    c = conn(sp)

    def go(c):
        try:
            a = c.sftp.stat(sp["path"])
        except IOError:
            raise ValueError("서버에 그 폴더가 없습니다: %s" % sp["path"])
        if not _st.S_ISDIR(a.st_mode or 0):
            raise ValueError("폴더가 아닙니다: %s" % sp["path"])
        return {"ok": True, "real": c.sftp.normalize(sp["path"])}
    return c.run(go)


def trust(sp, fp):
    """화면에서 「믿기」 — 지문이 지금 서버 것과 같을 때만 known_hosts 에 적는다."""
    if not HAVE:
        raise ValueError(WHY)
    hc = _host_cfg(sp)
    try:
        t = paramiko.Transport((hc["hostname"], hc["port"]))
        t.banner_timeout = CONNECT_TIMEOUT
        t.start_client(timeout=CONNECT_TIMEOUT)
        key = t.get_remote_server_key()
        t.close()
    except (OSError, paramiko.SSHException, EOFError) as e:
        raise ValueError("서버에 접속하지 못했습니다 — %s" % e)
    if fingerprint(key) != str(fp or ""):
        raise ValueError("서버 지문이 그사이 바뀌었습니다 — 다시 해 주세요")
    kh = known_hosts_path()
    os.makedirs(os.path.dirname(kh), exist_ok=True)
    with open(kh, "a", encoding="utf-8", newline="\n") as f:
        f.write("%s %s %s\n" % (_kh_name(hc), key.get_name(), key.get_base64()))
    return {"ok": True, "fingerprint": fingerprint(key)}


# ---------------------------------------------------------------- 경로
def resolve(sp, rel):
    """폴더 안 rel → 서버 절대 경로. 밖(.. · 절대 경로)·.git 안이면 ValueError (링크 검사는 _real)."""
    rel = str(rel or "").replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts) or any(p in ide.HIDE for p in parts) or "\0" in rel:
        raise ValueError("작업 폴더 밖은 볼 수 없습니다")
    return posixpath.join(sp["path"], *parts) if parts else sp["path"]


def _real(c, sp, full, must=True):
    """링크가 폴더 밖을 가리키면 막는다 — 없는 파일이면 부모로 본다."""
    base = c.sftp.normalize(sp["path"]).rstrip("/") or "/"
    p = full
    while True:
        try:
            r = c.sftp.normalize(p)
            break
        except IOError:
            if must or p in ("/", sp["path"]):
                raise ValueError("서버에 없는 경로입니다: %s" % full)
            p = posixpath.dirname(p)
    if r != base and not r.startswith(base.rstrip("/") + "/"):
        raise ValueError("작업 폴더 밖은 볼 수 없습니다(링크가 밖을 가리킴)")
    return full


def _q(s):
    return shlex.quote(str(s))


# ---------------------------------------------------------------- git
_GIT = {}


def _git(c, sp, *args, timeout=CMD_TIMEOUT):
    code, out, err = c.exec("git -C %s %s" % (_q(sp["path"]), " ".join(_q(a) for a in args)), timeout)
    return code, out, err


def git_status(sp, c=None):
    k = root_url(sp)
    hit = _GIT.get(k)
    if hit and time.time() - hit[0] < 3:
        return hit[1]
    c = c or conn(sp)
    st = {}
    code, out, _e = _git(c, sp, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    if code == 0:
        items = out.decode("utf-8", "replace").split("\0")
        i = 0
        while i < len(items):
            it = items[i]
            if len(it) > 3:
                x, y, path = it[0], it[1], it[3:]
                st[path] = "?" if x == "?" else "U" if "U" in (x, y) else "D" if "D" in (x, y) else "A" if x == "A" else "R" if x == "R" else "M"
                if x in "RC":
                    i += 1
            i += 1
        c2, pre, _e = _git(c, sp, "rev-parse", "--show-prefix")
        pre = pre.decode("utf-8", "replace").strip() if c2 == 0 else ""
        if pre:
            st = {k2[len(pre):]: v for k2, v in st.items() if k2.startswith(pre)}
    _GIT[k] = (time.time(), st)
    return st


def changes(sp):
    _GIT.pop(root_url(sp), None)
    return [{"path": p, "git": g} for p, g in sorted(git_status(sp).items())]


def git_info(sp):
    c = conn(sp)
    code, br, _ = _git(c, sp, "rev-parse", "--abbrev-ref", "HEAD")
    if code != 0:
        return {"git": False, "remote": True}
    br = br.decode("utf-8", "replace").strip()
    _c, up, _ = _git(c, sp, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    up = up.decode("utf-8", "replace").strip() if _c == 0 else ""
    ahead = behind = 0
    if up:
        c2, lr, _ = _git(c, sp, "rev-list", "--left-right", "--count", "HEAD...@{u}")
        lr = lr.decode().split()
        if c2 == 0 and len(lr) == 2:
            ahead, behind = int(lr[0]), int(lr[1])
    _GIT.pop(root_url(sp), None)
    st = git_status(sp, c)
    return {"git": True, "remote": True, "branch": br, "upstream": up, "ahead": ahead, "behind": behind, "dirty": len(st),
            "files": [{"path": p, "git": g} for p, g in sorted(st.items())[:50]]}


def head_text(sp, rel):
    resolve(sp, rel)
    rel = str(rel or "").replace("\\", "/").strip("/")
    c = conn(sp)

    def show(spec):
        code, out, _e = _git(c, sp, "show", spec, timeout=30)
        return out if code == 0 else None
    head = show("HEAD:./" + rel)
    raw = show(":./" + rel)
    if raw is None:
        raw = head
    if raw is None:
        return {"text": "", "new": True, "staged": False}
    if len(raw) > ide.READ_MAX:
        raise ValueError("원래 파일이 너무 큽니다(2MB 까지)")
    return dict(ide.decode(raw), new=False, staged=raw != head)


# ---------------------------------------------------------------- 파일
def list_dir(sp, rel=""):
    full = resolve(sp, rel)
    rel = str(rel or "").replace("\\", "/").strip("/")
    c = conn(sp)

    def go(c):
        _real(c, sp, full)
        try:
            ents = c.sftp.listdir_attr(full)
        except IOError as e:
            raise ValueError("폴더를 읽지 못했습니다: %s" % e)
        return ents
    ents = c.run(go)
    gs = git_status(sp, c)
    items = []
    for e in ents:
        if e.filename in ide.HIDE or e.filename in (".", ".."):
            continue
        mode = e.st_mode or 0
        isdir = _st.S_ISDIR(mode)
        if _st.S_ISLNK(mode):                            # 링크는 가리키는 쪽 — 폴더 링크는 파일처럼(밖일 수 있어 안 들어감)
            isdir = False
        rp = (rel + "/" + e.filename) if rel else e.filename
        g = ("•" if any(k.startswith(rp + "/") for k in gs) else "") if isdir else gs.get(rp, "")
        items.append({"name": e.filename, "dir": isdir, "size": 0 if isdir else int(e.st_size or 0), "mtime": int(e.st_mtime or 0), "git": g})
    items.sort(key=lambda x: (not x["dir"], x["name"].lower()))
    return {"path": rel, "items": items[:ide.LIST_MAX], "more": max(0, len(items) - ide.LIST_MAX)}


def _stamp(raw):
    """충돌 검사용 — 서버 mtime 은 초 단위라 내용 해시로 본다(화면은 mtime_ns 를 그대로 돌려주기만 한다)."""
    return "h" + hashlib.sha1(raw).hexdigest()[:20]


def _read(c, full):
    a = c.sftp.stat(full)
    if not _st.S_ISREG(a.st_mode or 0):
        raise ValueError("파일이 아닙니다")
    if (a.st_size or 0) > ide.READ_MAX:
        raise ValueError("파일이 너무 큽니다(%dKB — 2MB 까지)" % ((a.st_size or 0) // 1024))
    with c.sftp.open(full, "rb") as f:
        f.prefetch()
        raw = f.read()
    return a, raw


def read_file(sp, rel):
    full = resolve(sp, rel)
    c = conn(sp)

    def go(c):
        _real(c, sp, full)
        try:
            return _read(c, full)
        except IOError as e:
            raise ValueError("파일을 읽지 못했습니다: %s" % e)
    a, raw = c.run(go)
    return dict({"path": str(rel or "").replace("\\", "/").strip("/"), "size": len(raw), "mtime": int(a.st_mtime or 0),
                 "mtime_ns": _stamp(raw), "remote": True}, **ide.decode(raw))


def write_file(sp, rel, text, base, encoding="utf-8", bom=False, eol="lf", backup_dir="", force=False):
    full = resolve(sp, rel)
    c = conn(sp)

    def go(c):
        _real(c, sp, full)
        try:
            a, old = _read(c, full)
        except IOError:
            raise ValueError("없는 파일입니다")
        if not force and _stamp(old) != str(base or ""):
            raise ide.Conflict("읽은 뒤 서버에서 이 파일이 바뀌었습니다")
        data = ide._encode(text, encoding, bom, eol, old)
        if old == data:
            return {"mtime_ns": _stamp(old), "mtime": int(a.st_mtime or 0), "size": len(old), "same": True}
        if backup_dir:
            os.makedirs(backup_dir, exist_ok=True)
            name = "%s-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), ide._pkey(root_url(sp) + "/" + rel), posixpath.basename(full))
            with open(os.path.join(backup_dir, name), "wb") as f:
                f.write(old)
            ide._prune(backup_dir)
        tmp = full + ".dnc-save"
        with c.sftp.open(tmp, "wb") as f:
            f.write(data)
        try:
            c.sftp.chmod(tmp, _st.S_IMODE(a.st_mode or 0o644))
        except IOError:
            pass
        try:
            c.sftp.posix_rename(tmp, full)
        except IOError:                                  # posix-rename 확장이 없는 서버
            c.sftp.remove(full)
            c.sftp.rename(tmp, full)
        a2 = c.sftp.stat(full)
        return {"mtime_ns": _stamp(data), "mtime": int(a2.st_mtime or 0), "size": len(data)}
    r = c.run(go)
    _GIT.pop(root_url(sp), None)
    return r


def read_bytes(sp, rel, most):
    """바이트 그대로 읽기 — .http 의 파일 올리기."""
    full = resolve(sp, rel)

    def go(c):
        _real(c, sp, full)
        try:
            if (c.sftp.stat(full).st_size or 0) > most:
                raise ValueError("올릴 파일이 너무 큽니다(%dMB 까지)" % (most >> 20))
            with c.sftp.open(full, "rb") as f:
                f.prefetch()
                return f.read(most + 1)
        except IOError as e:
            raise ValueError("올릴 파일을 읽지 못했습니다: %s (%s)" % (rel, e))
    return conn(sp).run(go)


def save_bytes(sp, rel, raw, over=False):
    """바이트 그대로 저장 — ide.save_bytes 의 원격판. 없는 폴더는 만들지 않는다."""
    rel = str(rel or "").replace("\\", "/").strip("/")
    resolve(sp, rel)

    def go(c):
        to = rel if over else ide.free_name(rel, lambda x: _there(c, resolve(sp, x)) is not None)
        if not to:
            raise ValueError("같은 이름의 파일이 너무 많습니다")
        full = resolve(sp, to)
        _real(c, sp, posixpath.dirname(full))
        if _there(c, full) is not None:
            _real(c, sp, full)
        with c.sftp.open(full, "wb") as f:
            f.write(raw)
        return {"path": to, "size": len(raw)}
    r = conn(sp).run(go)
    _GIT.pop(root_url(sp), None)
    return r


def create_file(sp, rel, text=""):
    full = resolve(sp, rel)
    data = str(text or "").encode("utf-8")
    c = conn(sp)

    def go(c):
        _real(c, sp, full, must=False)
        try:
            c.sftp.stat(full)
            raise ValueError("이미 있는 파일입니다: %s" % rel)
        except IOError:
            pass
        d, need = posixpath.dirname(full), []
        while d != sp["path"] and len(d) > len(sp["path"]):
            try:
                c.sftp.stat(d)
                break
            except IOError:
                need.append(d)
                d = posixpath.dirname(d)
        for d in reversed(need):
            c.sftp.mkdir(d)
        with c.sftp.open(full, "wb") as f:
            f.write(data)
        a = c.sftp.stat(full)
        return {"mtime_ns": _stamp(data), "mtime": int(a.st_mtime or 0), "size": len(data), "created": True}
    r = c.run(go)
    _GIT.pop(root_url(sp), None)
    return r


def _there(c, full):
    try:
        return c.sftp.lstat(full)
    except IOError:
        return None


def make_dir(sp, rel):
    full = resolve(sp, rel)

    def go(c):
        _real(c, sp, full, must=False)
        if _there(c, full):
            raise ValueError("이미 있는 이름입니다: %s" % rel)
        need, d = [], full
        while len(d) > len(sp["path"]) and not _there(c, d):
            need.append(d)
            d = posixpath.dirname(d)
        for d in reversed(need):
            c.sftp.mkdir(d)
    conn(sp).run(go)
    return {"path": rel, "dir": True}


def move(sp, a, b):
    """이름 바꾸기·옮기기 — 있는 것은 덮지 않는다. 옮길 폴더는 이미 있어야 한다."""
    src, dst = resolve(sp, a), resolve(sp, b)
    if a == b:
        raise ValueError("같은 이름입니다")
    if (dst + "/").startswith(src + "/"):
        raise ValueError("폴더를 자기 안으로 옮길 수 없습니다")

    def go(c):
        _real(c, sp, posixpath.dirname(src))
        _real(c, sp, posixpath.dirname(dst))
        at = _there(c, src)
        if not at:
            raise ValueError("없는 파일입니다: %s" % a)
        if _there(c, dst):
            raise ValueError("이미 있는 이름입니다: %s" % b)
        c.sftp.rename(src, dst)
        return _st.S_ISDIR(at.st_mode or 0)
    isdir = conn(sp).run(go)
    _GIT.pop(root_url(sp), None)
    return {"path": b, "from": a, "dir": isdir}


# ---------------------------------------------------------------- 찾기 (서버의 find·grep)
def _prune_expr():
    return "\\( " + " -o ".join("-name %s" % _q(x) for x in sorted(ide.SKIP)) + " \\) -prune -o"


def find(sp, q, mode="name", case=False, word=False, regex=False):
    q = str(q or "") if regex else str(q or "").strip()
    if len(q.strip()) < (1 if mode == "name" else 2):
        return {"items": [], "more": False}
    c = conn(sp)
    base = _q(sp["path"])
    items, more = [], False
    if mode == "name":
        cmd = "cd %s && find . %s -type f -print 2>/dev/null | head -n %d" % (base, _prune_expr(), ide.SCAN_MAX)
        code, out, _e = c.exec(cmd, 60)
        ql = q.lower()
        for line in out.decode("utf-8", "replace").splitlines():
            rp = line[2:] if line.startswith("./") else line
            if ql in rp.lower():
                items.append({"path": rp, "hit": ql in rp.rsplit("/", 1)[-1].lower()})
        items.sort(key=lambda x: (not x["hit"], len(x["path"])))
        more = len(items) > ide.FIND_MAX
        return {"items": items[:ide.FIND_MAX], "more": more, "cut": False}
    # -i 와 -F 를 같이 주면 죽는 grep 이 있다(Git Bash 3.0) — 대소문자 무시 일반 찾기는 BRE 로 특수 문자만 막아서
    pat = q if regex or case else re.sub(r"([\\.\[\]*^$])", r"\\\1", q)
    flags = "-rnIH --binary-files=without-match" + ("" if case else " -i") + (" -w" if word else "") + (" -E" if regex else " -F" if case else "")
    excl = " ".join("--exclude-dir=%s" % _q(x) for x in sorted(ide.SKIP))
    cmd = "cd %s && grep %s %s -e %s . 2>/dev/null | head -n %d" % (base, flags, excl, _q(pat), ide.FIND_MAX + 1)
    code, out, _e = c.exec(cmd, 60)
    if code not in (0, 1) and not out:
        raise ValueError("서버에서 찾지 못했습니다(grep) — %s" % (_e.strip()[-200:] or code))
    ql = q.lower()
    rx = None
    if regex or word or case:
        try:
            rx = re.compile((r"\b(?:%s)\b" if word else "%s") % (q if regex else re.escape(q)), 0 if case else re.I)
        except re.error:
            rx = None
    for line in out.split(b"\n"):
        if not line:
            continue
        m = re.match(rb"^\./(.*?):(\d+):(.*)$", line)
        if not m:
            continue
        txt = ide.decode(m.group(3)).get("text", "")
        if rx:
            mm = rx.search(txt)
            col = mm.start() + 1 if mm else 1
        else:
            col = max(txt.lower().find(ql), 0) + 1
        items.append({"path": m.group(1).decode("utf-8", "replace"), "line": int(m.group(2)), "col": col, "text": txt.strip()[:200]})
    if len(items) > ide.FIND_MAX:
        items, more = items[:ide.FIND_MAX], True
    return {"items": items, "more": more, "cut": False}


# ---------------------------------------------------------------- 터미널
def term_argv(sp, rel=""):
    """이 PC 의 ssh 로 그 폴더에 들어가 로그인 셸 — 같은 ~/.ssh/config·known_hosts·키를 쓴다."""
    ssh = shutil.which("ssh")
    if not ssh:
        raise ValueError("이 PC 에 ssh(OpenSSH 클라이언트)가 없습니다 — Windows 설정 › 선택적 기능에서 「OpenSSH 클라이언트」")
    full = resolve(sp, rel)
    argv = [ssh, "-t"]
    if os.environ.get("DNC_SSH_CONFIG"):
        argv += ["-F", os.environ["DNC_SSH_CONFIG"]]
    if os.environ.get("DNC_SSH_KNOWN"):
        argv += ["-o", "UserKnownHostsFile=" + os.environ["DNC_SSH_KNOWN"]]
    argv += ["-o", "BatchMode=no", "-o", "PasswordAuthentication=no", "-o", "KbdInteractiveAuthentication=no"]
    if sp.get("port"):
        argv += ["-p", str(sp["port"])]
    argv += [(sp["user"] + "@" if sp.get("user") else "") + sp["host"], "cd %s && exec \"${SHELL:-/bin/sh}\" -l" % _q(full)]
    return argv
