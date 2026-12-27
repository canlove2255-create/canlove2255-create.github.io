# -*- coding: utf-8 -*-
"""pc-code/manifest.json 다시 만들기. 코드를 고친 뒤 꼭 실행: python pc-code/tools/make_manifest.py
version = 지금 KST 시각 YYYYMMDDHHMM (PC는 main·claude/* 중 가장 높은 버전을 받음)."""
import hashlib, json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GROUPS = {   # 묶음: 표시 파일(PC 폴더에 이게 있어야 설치), 기본값 전용 파일
    "news":   {"marker": "news_shorts.py", "defaults_only": ["config.py"]},
    "weekly": {"marker": "weekly_news.py", "defaults_only": []},
    "growth": {"marker": "growth_boost.py", "defaults_only": []},
    "travel": {"marker": "travel_auto.py", "defaults_only": []},
}
h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
ver = int(datetime.now(timezone(timedelta(hours=9))).strftime("%Y%m%d%H%M"))
old = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8")) if (ROOT / "manifest.json").exists() else {}
if old.get("version", 0) >= ver:
    ver = old["version"] + 1
m = {"version": ver, "note": " ".join(sys.argv[1:]) or old.get("note", ""),
     "selfheal": {"files": {p.name: h(p) for p in sorted((ROOT / "selfheal").glob("*.py"))}},
     "groups": {}}
for g, info in GROUPS.items():
    d = ROOT / g
    files = {p.name: h(p) for p in sorted(d.glob("*.py")) if p.name not in info["defaults_only"]}
    defaults = {n: h(d / n) for n in info["defaults_only"] if (d / n).exists()}
    m["groups"][g] = {"marker": info["marker"], "files": files, "defaults": defaults}
(ROOT / "manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=1), encoding="utf-8")
print("manifest version", ver)
