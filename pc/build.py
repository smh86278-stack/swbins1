# -*- coding: utf-8 -*-
"""DispatchChat.exe 만들기 — 다른 PC 에 복사해 쓰는 디스패치 대화 앱(허브 없이 혼자 돈다).

    python build.py      (PyInstaller 가 깔린 파이썬이면 된다 — pip install pyinstaller)

결과: 윈도우 dist\\DispatchChat.exe 한 파일 · 맥 dist/DispatchChat.app. 더블클릭 → 처음엔 메일 계정을 묻고 → 앱 창으로 열린다.
설정은 윈도우 %APPDATA%\\DispatchChat\\config.json(비밀번호 DPAPI), 맥 ~/Library/Application Support/DispatchChat(비밀번호 키체인).
맥에서 서명 안 된 앱이라 처음 한 번은 Finder 에서 우클릭 → 열기.
빌드 결과(dist·build)는 git 에 넣지 않는다.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, "build")
# 펫 코드·그림 — 저장소 구조를 알아서 찾는다(swbins1: ..\pet, 그림 skin\plush · swbins2: ..\macro-hub\web, 그림 skins\plush). exe 안에선 pet\skin\plush
PET, PET_SKIN = next(((os.path.normpath(os.path.join(HERE, r)), sk) for r, sk in (("../pet", "skin"), ("../macro-hub/web", "skins"))
                      if os.path.isfile(os.path.join(HERE, r, "pets.js"))), (os.path.join(HERE, "..", "pet"), "skin"))
COMPANY = os.path.join(HERE, "company.json")              # 회사 값(회사 저장소에만 있다) — 있으면 exe 에 같이 묶는다
ICO = os.path.join(HERE, "app.ico")                       # D&C 메신저 — 인형 크림 고양이 얼굴(D&C 허브 skinicon.py 의 app_icon 으로 만듦)


def _has(mod):
    import importlib.util
    ok = importlib.util.find_spec(mod) is not None
    if not ok:
        print("※ %s 가 없어 exe 에 터미널이 빠집니다 — pip install pywinpty 뒤 다시 빌드" % mod)
    return ok


def main():
    if sys.platform == "darwin":
        # 맥은 DispatchChat.app 폴더(앱 묶음)로 만든다. 아이콘 .ico 는 Pillow 가 있어야 바꿔 넣을 수 있다
        try:
            import PIL  # noqa: F401
            look = ["--windowed", "--icon", ICO]
        except ImportError:
            look = ["--windowed"]
    else:
        look = ["--onefile", "--noconsole", "--icon", ICO]
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", *look,
           "--name", "DispatchChat",
           "--add-data", os.path.join(HERE, "ui.html") + os.pathsep + ".",
           "--add-data", os.path.join(HERE, "ide.html") + os.pathsep + ".",            # 🧰 작업대 화면(12-01)
           "--add-data", os.path.join(HERE, "vendor") + os.pathsep + "vendor",          # 작업대 라이브러리(Monaco, MIT)
           "--add-data", os.path.join(HERE, "emotes") + os.pathsep + "emotes",
           "--add-data", os.path.join(HERE, "office.js") + os.pathsep + ".",            # 🏢 사무실 화면(12-02)          # 반응 이모티콘 그림(12-02, 그림 공방)
           "--add-data", os.path.join(HERE, "sunflower-medium-ks.woff2") + os.pathsep + ".",   # 화면 글꼴(책등·제목·주 단추, OFL)
           "--add-data", os.path.join(HERE, "sunflower-OFL.txt") + os.pathsep + ".",
           "--add-data", os.path.join(HERE, "chat-protocol.md") + os.pathsep + ".",   # 이 PC 에서 직접 실행할 때 claude 에 덧붙이는 대화 규칙
           "--add-data", os.path.join(HERE, "browser-guard.js") + os.pathsep + ".",   # 브라우저 안전장치 훅(node 로 돈다)
           "--add-data", os.path.join(HERE, "bash-guard.js") + os.pathsep + ".",      # 읽기 지시의 위험한 git 옵션 막는 훅(node)
           "--add-data", os.path.join(HERE, "danger-guard.js") + os.pathsep + ".",    # 수정 작업의 지우기·push 등 허락 받는 훅(node, 11-26)
           *[x for f in ("pets.js", "petwarp.js", "pets.css", "pettok.js") for x in ("--add-data", os.path.join(PET, f) + os.pathsep + "pet")],
           "--add-data", os.path.join(PET, PET_SKIN, "plush") + os.pathsep + os.path.join("pet", "skin", "plush"),   # 인형 강아지·고양이
           # 만화 — swbins1 의 pet\skin\toon 만(직접 만든 그림만 골라 둔 공개본). swbins2 의 skins\toon 에는 남의 저작물 캐릭터 그림이 있어 묶지 않는다
           *(["--add-data", os.path.join(PET, "skin", "toon") + os.pathsep + os.path.join("pet", "skin", "toon")]
             if PET_SKIN == "skin" and os.path.isfile(os.path.join(PET, "skin", "toon", "skin.json")) else []),
           *(["--add-data", COMPANY + os.pathsep + "."] if os.path.isfile(COMPANY) else []),
           *(["--collect-all", "winpty"] if sys.platform == "win32" and _has("winpty") else []),   # 🧰 터미널 pywinpty(MIT, ConPTY DLL 포함)
           "--distpath", os.path.join(HERE, "dist"), "--workpath", WORK, "--specpath", WORK,
           os.path.join(HERE, "chat.py")]
    print(" ".join(cmd))
    subprocess.check_call(cmd, cwd=HERE)
    shutil.rmtree(WORK, ignore_errors=True)
    print("만들었습니다:", os.path.join(HERE, "dist", "DispatchChat.app" if sys.platform == "darwin" else "DispatchChat.exe"))


if __name__ == "__main__":
    main()
