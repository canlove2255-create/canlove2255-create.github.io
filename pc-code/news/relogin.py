# -*- coding: utf-8 -*-
"""유튜브 다시 로그인 (테스트 모드는 7일마다 필요)."""
import sys
if sys.version_info < (3, 10):
    print("\n파이썬 버전이 너무 낮아 (지금 %d.%d). 3.10 이상이 필요해." % sys.version_info[:2])
    print("python.org/downloads 에서 최신 파이썬을 설치하고 (설치 첫 화면 'Add python.exe to PATH' 체크),")
    print("install_windows.bat 을 다시 실행해 줘.")
    sys.exit(1)
from pathlib import Path
import uploader
t = Path(__file__).resolve().parent / "token.json"
t.unlink(missing_ok=True)
uploader.get_youtube(interactive=True)
print("\n로그인 완료! 앞으로 7일 동안 자동 실행이 돌아가.")
