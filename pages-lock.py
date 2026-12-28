"""잠긴 페이지 만들기 — GitHub Pages(gh-pages 브랜치)에 키로 암호화한 화면만 올린다.

    python pages-lock.py            키 입력 창 → 암호화 → gh-pages 강제 push
    python pages-lock.py --no-push  만들기만(결과 폴더를 알려 준다)
    D&C 허브 /ops 🔑 로그인·키 「폰 페이지 키」가 키를 기억해 두고 이 스크립트를 돌린다(환경변수 PAGES_LOCK_KEY).

- 키는 입력 창으로만 받고 어디에도 저장하지 않는다(화면의 「암호 단어」와 같게 써도 된다).
- 원래 index.html 과 app.js 를 한 덩어리로 묶어 PBKDF2-SHA256(60만 번) → AES-256-GCM 으로 감싸 payload.json 에 쓴다.
- 허브가 폰 암호 단어를 환경변수 PAGES_LOCK_WORD 로 주면 그 덩어리 안(word)에만 같이 싣는다 — 폰 페이지가 풀면서
  설정의 암호 단어를 새 값으로 바꾼다(2026-11-20). 평문 파일·출력엔 남기지 않는다.
  열 때는 lock/unlock.js 가 브라우저에서 푼다(주소 끝 #k=키 또는 입력 칸).
- 아이콘·manifest·글꼴(sunflower-*)은 그대로 올린다(비밀 없음). 펫(pet/)은 12-02 「사무실」로 바꿔 더는 올리지 않는다.
- 노트(12-03): pc/notes.js 그대로(노트는 폰 저장소에만, 서버 없음).
- 반응 이모티콘·사무실(12-02): emotes/(emotes.json 에 적힌 캐릭터 그림 + props/)와 office.js(pc/office.js, 그림 주소만 상대 경로로)도 그대로. 12-25 부터 vendor/office3d/(3D 묶음)도.
- gh-pages 는 매번 커밋 하나로 새로 만들어 강제 push 한다 — 예전 키로 감싼 payload 가 이력에 남지 않게.
- GitHub 저장소 Settings → Pages → Branch 를 gh-pages / (root) 로 한 번 바꿔 두어야 이 브랜치가 보인다.
"""
import base64, json, os, re, shutil, subprocess, sys, tempfile
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = os.path.dirname(os.path.abspath(__file__))
ITER = 600_000
APP_TAG = '<script src="app.js"></script>'
WORD_RE = re.compile(r'[^\s\[\]]{6,40}')        # 허브 ops.PHONE_WORD_RE 와 같게


def ask_key():
    import tkinter as tk
    from tkinter import simpledialog, messagebox
    tk_root = tk.Tk(); tk_root.withdraw(); tk_root.attributes('-topmost', True)
    try:
        while True:
            a = simpledialog.askstring('잠긴 페이지', '페이지 키', show='*', parent=tk_root)
            if not a:
                return ''
            b = simpledialog.askstring('잠긴 페이지', '한 번 더', show='*', parent=tk_root)
            if a == b:
                return a
            messagebox.showwarning('잠긴 페이지', '두 번 쓴 키가 다릅니다', parent=tk_root)
    finally:
        tk_root.destroy()


def bundle(word=''):
    html = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    app = open(os.path.join(ROOT, 'app.js'), encoding='utf-8').read()
    if html.count(APP_TAG) != 1:
        sys.exit('index.html 에 ' + APP_TAG + ' 가 정확히 한 번 있어야 합니다')
    # 원래 CSP(script-src 'self')는 blob: 으로 붙는 app.js 를 막는다 — 잠금 페이지 쪽 CSP 가 대신한다
    html, n = re.subn(r'<meta http-equiv="Content-Security-Policy"[^>]*>\n?', '', html)
    if n != 1:
        sys.exit('index.html 의 CSP meta 를 찾지 못했습니다')
    b = {'html': html, 'app': app}
    if word:
        b['word'] = word
    return json.dumps(b, ensure_ascii=False).encode('utf-8')


def seal(data, key):
    salt, iv = os.urandom(16), os.urandom(12)
    k = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(key.encode('utf-8'))
    ct = AESGCM(k).encrypt(iv, data, None)
    e = lambda b: base64.b64encode(b).decode('ascii')
    return {'v': 1, 'it': ITER, 'salt': e(salt), 'iv': e(iv), 'ct': e(ct)}


def ship_office(out):
    """🏢 사무실·반응 이모티콘(12-02) — 그림은 비밀이 없어 그대로 올린다.
    emotes/emotes.json + 거기 적힌 캐릭터 폴더의 그림만(만들다 만 세트는 안 올린다) + 가구 props/.
    office.js 는 PC 메신저 것(pc/office.js) 그대로이되, 그림 주소 '/emotes/' 를 'emotes/' 로 — gh-pages 는 /저장소이름/ 아래라서."""
    src = os.path.join(ROOT, 'pc', 'emotes')
    man = json.load(open(os.path.join(src, 'emotes.json'), encoding='utf-8'))
    dst = os.path.join(out, 'emotes')
    os.makedirs(dst)
    shutil.copy(os.path.join(src, 'emotes.json'), dst)
    if os.path.exists(os.path.join(src, 'room-sprites.json')):      # 그림 방 전신 그림 목록(12-03) — 그림은 캐릭터 폴더에 같이
        shutil.copy(os.path.join(src, 'room-sprites.json'), dst)
    for c in (man.get('chars') or []) + (man.get('room_chars') or []):
        cid = str(c.get('id') or '')
        if not re.fullmatch(r'[\w-]+', cid) or not os.path.isdir(os.path.join(src, cid)):
            continue
        shutil.copytree(os.path.join(src, cid), os.path.join(dst, cid), ignore=lambda d, names: [n for n in names if not n.endswith('.png')])
    if os.path.isdir(os.path.join(src, 'props')):
        shutil.copytree(os.path.join(src, 'props'), os.path.join(dst, 'props'),
                        ignore=lambda d, names: [n for n in names if not (n.endswith('.png') or n == 'props.json')])
    if os.path.isdir(os.path.join(src, 'rooms')):                    # 🏢 방 그림(12-03) — rooms.json 에 적힌 방 + 그 그림
        # 12-05 rooms.json 에 적힌 그림만(.webp 포함) — .png 만 올려서 새 방 그림(.webp)이 폰에서 빠졌었다
        with open(os.path.join(src, 'rooms', 'rooms.json'), encoding='utf-8') as fp:
            rooms = [v for v in json.load(fp).values() if isinstance(v, dict)]
        # 12-09 방 위 사물(props[].f·f2 — 12-08)도 — 바탕(file)만 올려서 폰 사물이 다 엑박이었다
        used = {v.get('file') for v in rooms} | {p.get(k) for v in rooms for p in v.get('props') or [] for k in ('f', 'f2')} | {'rooms.json'}
        used.discard(None); used.discard('')
        dirs = {'/'.join(u.split('/')[:i]) for u in used for i in range(1, u.count('/') + 1)}   # 사물 그림이 든 하위 폴더(props-rpg/pantry …)
        rbase = os.path.join(src, 'rooms')
        def keep(d, names):
            rel = os.path.relpath(d, rbase).replace(os.sep, '/')
            rel = '' if rel == '.' else rel + '/'
            return [n for n in names if rel + n not in used and rel + n not in dirs]
        shutil.copytree(rbase, os.path.join(dst, 'rooms'), ignore=keep)
    js = open(os.path.join(ROOT, 'pc', 'office.js'), encoding='utf-8').read()
    if "'/emotes/" not in js:
        sys.exit("pc/office.js 에 '/emotes/ 주소가 없습니다 — 그림 주소 바꾸기를 다시 봐야 합니다")
    with open(os.path.join(out, 'office.js'), 'w', encoding='utf-8', newline='\n') as fp:
        fp.write(js.replace("'/emotes/", "'emotes/").replace("'/vendor/office3d/", "'vendor/office3d/"))
    # 12-25 사무실 3D(three.js 묶음) — 폰도 입체로. 사무실을 열 때만 받는다(압축해 340KB쯤)
    if "'/vendor/office3d/" not in js:
        sys.exit("pc/office.js 에 '/vendor/office3d/ 주소가 없습니다 — 3D 묶음 주소 바꾸기를 다시 봐야 합니다")
    v3 = os.path.join(out, 'vendor', 'office3d'); os.makedirs(v3)
    shutil.copy(os.path.join(ROOT, 'pc', 'vendor', 'office3d', 'LICENSE.txt'), v3)
    shutil.copy(os.path.join(ROOT, 'pc', 'vendor', 'office3d', 'real.bin'), v3)      # 12-28 실사 업무방 재질·모델(CC0) — 업무방을 볼 때만 받는다
    shutil.copy(os.path.join(ROOT, 'pc', 'vendor', 'office3d', 'real2.bin'), v3)     # 나머지 아홉 방이 더 쓰는 재질(CC0)
    with open(os.path.join(ROOT, 'pc', 'vendor', 'office3d', 'office3d.js'), encoding='utf-8') as fp:
        b3 = fp.read()
    with open(os.path.join(v3, 'office3d.js'), 'w', encoding='utf-8', newline='\n') as fp:
        fp.write(re.sub(r'(["\'`])/emotes/', r'\1emotes/', b3))
    shutil.copy(os.path.join(ROOT, 'pc', 'notes.js'), out)          # 📝 노트 화면(12-03) — 주소를 쓰지 않아 그대로


def ship_static(out):
    """잠금 화면 + 암호화하지 않는 파일들을 out 에 둔다(payload.json 은 main 이 따로)."""
    shutil.copy(os.path.join(ROOT, 'lock', 'index.html'), out)
    shutil.copy(os.path.join(ROOT, 'lock', 'unlock.js'), out)
    for f in ('manifest.webmanifest', 'icon-180.png', 'icon-512.png',
              'sunflower-medium-ks.woff2', 'sunflower-OFL.txt'):   # 「책등」 글꼴(잠금·풀린 화면 모두 같은 폴더에서 읽는다)
        shutil.copy(os.path.join(ROOT, f), out)
    ship_office(out)


def git(*args, cwd):
    subprocess.run(['git', *args], cwd=cwd, check=True)


def main():
    push = '--no-push' not in sys.argv
    key = os.environ.pop('PAGES_LOCK_KEY', '') or ask_key()   # D&C 허브가 환경변수로 넘긴다(명령줄엔 안 싣는다 — 프로세스 목록에 보임)
    if not key:
        sys.exit('키를 넣지 않아 그만뒀습니다')
    word = os.environ.pop('PAGES_LOCK_WORD', '').strip()
    if word and not WORD_RE.fullmatch(word):
        word = ''                                                  # 이상한 값은 싣지 않는다(단어는 출력하지 않는다)
    payload = seal(bundle(word), key)

    out = tempfile.mkdtemp(prefix='swbins1-pages-')
    ship_static(out)
    with open(os.path.join(out, 'payload.json'), 'w', encoding='ascii') as fp:
        json.dump(payload, fp)
    open(os.path.join(out, '.nojekyll'), 'w').close()
    open(os.path.join(out, 'robots.txt'), 'w').write('User-agent: *\nDisallow: /\n')

    if not push:
        print('만듦:', out)
        return
    remote = subprocess.run(['git', 'remote', 'get-url', 'origin'], cwd=ROOT, check=True,
                            capture_output=True, text=True).stdout.strip()
    git('init', '-q', '-b', 'gh-pages', cwd=out)
    git('add', '-A', cwd=out)
    git('commit', '-q', '-m', '잠긴 페이지', cwd=out)
    git('push', '-q', '-f', remote, 'gh-pages', cwd=out)
    try:
        shutil.rmtree(out, onerror=lambda fn, p, e: (os.chmod(p, 0o666), fn(p)))   # .git 안 읽기 전용 파일도 지운다
    except OSError:
        pass
    print('gh-pages 에 올렸습니다')


if __name__ == '__main__':
    main()
