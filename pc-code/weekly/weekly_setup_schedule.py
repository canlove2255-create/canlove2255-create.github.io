# -*- coding: utf-8 -*-
"""주간 정리 영상 자동 실행 등록 (윈도우 작업 스케줄러, 매주 일요일)."""
import subprocess
from pathlib import Path

base = Path(__file__).resolve().parent
bat = base / "weekly_run_auto_windows.bat"
import sys
t = "09:30" if "--yes" in sys.argv else (input("일요일 몇 시에 자동 실행할까? (그냥 엔터 = 09:30): ").strip() or "09:30")
if len(t) == 4 and t[1] == ":":
    t = "0" + t
r = subprocess.run(["schtasks", "/Create", "/F", "/SC", "WEEKLY", "/D", "SUN", "/ST", t,
                    "/TN", "NewsWeekly", "/TR", f'"{bat}"'], capture_output=True, text=True, encoding="cp949" if __import__("sys").platform.startswith("win") else None, errors="replace")
if r.returncode == 0:
    print(f"\n등록 끝! 매주 일요일 {t} 에 이번 주 정리 영상을 만들어서 예약 업로드해. (그 시간에 컴퓨터가 켜져 있어야 해)")
    print("끄려면 명령 프롬프트에서: schtasks /Delete /TN NewsWeekly /F")
else:
    print("\n등록 실패:", r.stdout, r.stderr)
input("\n엔터를 누르면 창이 닫혀요...")

