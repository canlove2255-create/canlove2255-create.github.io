# -*- coding: utf-8 -*-
"""매일 자동 실행 등록 (윈도우 작업 스케줄러)."""
import subprocess
import sys
from pathlib import Path

base = Path(__file__).resolve().parent
bat = base / "run_auto_windows.bat"
t = input("몇 시에 자동 실행할까? (예: 07:30, 그냥 엔터 = 07:30): ").strip() or "07:30"
if len(t) == 4 and t[1] == ":":
    t = "0" + t
r = subprocess.run(["schtasks", "/Create", "/F", "/SC", "DAILY", "/ST", t,
                    "/TN", "NewsShorts", "/TR", f'"{bat}"'], capture_output=True, text=True)
if r.returncode == 0:
    print(f"\n등록 끝! 매일 {t} 에 자동으로 실행돼. (그 시간에 컴퓨터가 켜져 있어야 해)")
    print("끄려면 명령 프롬프트에서: schtasks /Delete /TN NewsShorts /F")
else:
    print("\n등록 실패:", r.stdout, r.stderr)
input("\n엔터를 누르면 창이 닫혀요...")
