# -*- coding: utf-8 -*-
"""selfheal 이 작업 스크립트를 실행할 때 쓰는 시작 도우미.
옛 config.py 에 없는 설정은 최신 기본값(selfheal/defaults/그룹/config.py)으로 채운 뒤 원래 스크립트를 그대로 실행.
사용: python selfheal_boot.py 스크립트.py [인자...]"""
import importlib.util
import os
import runpy
import sys
from pathlib import Path


def fill_config_defaults():
    d = os.environ.get("SELFHEAL_DEFAULTS")
    if not d or not Path("config.py").exists():
        return
    dp = Path(d) / "config.py"
    if not dp.exists():
        return
    try:
        import config
    except Exception as e:
        print(f"[selfheal] config.py 를 못 읽음: {e}", flush=True)
        return
    try:
        spec = importlib.util.spec_from_file_location("_selfheal_config_defaults", str(dp))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
    except Exception as e:
        print(f"[selfheal] 기본값 파일 오류(무시): {e}", flush=True)
        return
    added = []
    for k, v in vars(mod).items():
        if k.isupper() and not k.startswith("_") and not hasattr(config, k):
            setattr(config, k, v)
            added.append(k)
    if added:
        print(f"[selfheal] config.py 에 없던 설정을 기본값으로 채움: {', '.join(added)}", flush=True)


def main():
    if len(sys.argv) < 2:
        print("사용: selfheal_boot.py 스크립트.py [인자...]")
        return 2
    script = sys.argv[1]
    here = str(Path.cwd())
    if here not in sys.path:
        sys.path.insert(0, here)
    fill_config_defaults()
    sys.argv = [script] + sys.argv[2:]
    runpy.run_path(script, run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main())
