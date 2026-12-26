# -*- coding: utf-8 -*-
"""
PC 자동 작업 스스로 고치기 (selfheal) - 쭈야형 PC용. 파이썬 기본 기능만 씀(설치할 것 없음).

하는 일
  1) 작업 스케줄러가 뉴스 쇼츠·주간 롱폼·여행 쇼츠·성장 도우미를 돌릴 때 이 프로그램이 대신 실행해.
  2) 실행 전에 GitHub 저장소(pc-code/)에서 최신 코드를 받아 덮어써 (config.py·키·토큰은 절대 안 건드림).
  3) 옛 config.py 에 새 설정이 없으면 기본값을 채워서 실행 (예: config.ANCHORS 없음 오류).
  4) 실패하면 PC에서 먼저 스스로 고쳐 봄:
       - 없는 파이썬 모듈 → pip 로 설치하고 다시 실행
       - 방금 받은 새 코드에서 처음 난 오류 → 이전 코드로 되돌려 다시 실행
       - 인터넷 끊김 같은 일시 오류 → 10분 뒤 다시 실행
  5) 결과·오류를 GitHub 저장소 pc-logs 브랜치에 올림 (키·토큰·이메일은 지우고) →
     Claude 예약 작업이 하루 두 번 읽고 코드를 고쳐서 올림 → 매시간 점검(SelfHealCheck)이
     고친 코드가 올라온 걸 보면 실패했던 작업을 그날 다시 돌림.

명령
  python selfheal.py install         설치 (START_selfheal_windows.bat 이 부름)
  python selfheal.py run 작업이름      작업 하나 실행 (작업 스케줄러가 부름)
  python selfheal.py check           매시간 점검 (작업 스케줄러가 부름)
  python selfheal.py update          코드만 지금 최신으로
  python selfheal.py token           GitHub 토큰 다시 넣기
  python selfheal.py uninstall       원래 작업 스케줄러 설정으로 되돌리기
  python selfheal.py adopt-travel-weekly   여행 주간 롱폼 작업(TravelWeekly)을 selfheal 로 연결
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

SELFHEAL_VERSION = 7
REPO = "canlove2255-create/canlove2255-create.github.io"
LOG_BRANCH = "pc-logs"
CODE_DIR = "pc-code"
KST = timezone(timedelta(hours=9))
HOME = Path(__file__).resolve().parent          # 설치 후엔 C:\Users\이름\selfheal
APPS_FILE = HOME / "apps.json"
STATE_FILE = HOME / "state.json"
TOKEN_FILE = HOME / "github_token.txt"
LOG_FILE = HOME / "selfheal_log.txt"
BACKUP = HOME / "backup"
DEFAULTS = HOME / "defaults"
KNOWN_TASKS = ["NewsShorts", "NewsWeekly", "TravelShorts", "GrowthBoost", "TravelWeekly", "GameShorts"]
# 작업 이름 → 그 작업이 쓰는 코드 묶음
APP_GROUPS = {"NewsShorts": ["news"], "NewsWeekly": ["news", "weekly"],
              "GrowthBoost": ["growth"], "TravelShorts": ["travel"], "TravelWeekly": ["travel"],
              "GameShorts": ["travel"]}
# 여행 주간 롱폼: 여행 폴더에 travel_weekly.py 가 생기면 selfheal 이 알아서 작업을 만들어 줌 (매주 토요일)
TRAVEL_WEEKLY_DAY, TRAVEL_WEEKLY_TIME = "SAT", "13:40"
# 게임 쇼츠 업로드(KH Game Lab): 여행 폴더에 game_upload.py 가 생기면 매일 도는 작업을 만들어 줌
GAME_TIME = "14:20"
# 이 파일들은 PC 쪽 것을 절대 덮어쓰지 않음
NEVER_TOUCH = {"config.py", "keys.txt", "token.json", "token_travel.json", "token_game.json", "client_secret.json"}
PIP_NAMES = {"PIL": "pillow", "cv2": "opencv-python", "googleapiclient": "google-api-python-client",
             "google_auth_oauthlib": "google-auth-oauthlib", "yaml": "pyyaml", "bs4": "beautifulsoup4",
             "dateutil": "python-dateutil", "dotenv": "python-dotenv", "imageio_ffmpeg": "imageio-ffmpeg",
             "kokoro_onnx": "kokoro-onnx", "sklearn": "scikit-learn"}
# 정해진 시각 + 70분이 지나도 오늘 돈 기록이 없으면 매시간 점검이 대신 실행 (요일: 월=0). 두 앱 모두 재실행해도 중복 업로드 안 함
CATCH_UP = {"NewsShorts": ("07:30", range(7)), "TravelShorts": ("12:10", range(7)), "TravelWeekly": ("13:40", (2, 5)),
            "GameShorts": (GAME_TIME, range(7))}
RUN_TIMEOUT = 4 * 3600
MAX_RERUNS_PER_DAY = 2


# ---------------------------------------------------------------- 작은 도구들
def now():
    return datetime.now(KST)


def say(msg):
    line = f"{now():%Y-%m-%d %H:%M:%S} {msg}"
    try:
        if sys.stdout:
            print(line, flush=True)
    except Exception:
        pass
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        if LOG_FILE.stat().st_size > 2_000_000:          # 너무 커지면 뒤쪽만 남김
            LOG_FILE.write_text(LOG_FILE.read_text(encoding="utf-8", errors="replace")[-500_000:], encoding="utf-8")
    except Exception:
        pass


def load_json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(p, data):
    p = Path(p)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, p)


_state_base = {}


def load_state():
    """state.json 읽기. 여러 작업이 동시에 돌아서, 저장할 때 내가 바꾼 것만 합치려고 읽은 모습을 기억해 둠."""
    st = load_json(STATE_FILE, {})
    _state_base[id(st)] = json.loads(json.dumps(st))
    return st


def save_state(state):
    """그 사이 다른 작업이 적은 기록(예: 뉴스 실행 결과)을 지우지 않게, 바뀐 칸만 지금 파일에 합쳐서 저장."""
    base = _state_base.get(id(state), {})
    cur = load_json(STATE_FILE, {})
    for k in set(base) | set(state):
        old, new = base.get(k), state.get(k)
        if old == new:
            continue
        if isinstance(new, dict) and isinstance(cur.get(k), dict):
            old = old if isinstance(old, dict) else {}
            for kk in set(old) | set(new):
                if old.get(kk) == new.get(kk):
                    continue
                if kk in new:
                    cur[k][kk] = new[kk]
                else:
                    cur[k].pop(kk, None)
        elif k in state:
            cur[k] = new
        else:
            cur.pop(k, None)
    save_json(STATE_FILE, cur)
    state.clear()
    state.update(cur)
    _state_base[id(state)] = json.loads(json.dumps(cur))


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def token():
    try:
        t = TOKEN_FILE.read_text(encoding="utf-8").strip()
        return t or None
    except Exception:
        return None


SECRET_PATTERNS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{10,}"), "[키 지움]"),
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "[키 지움]"),
    (re.compile(r"(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{10,}"), "[토큰 지움]"),
    (re.compile(r"ya29\.[A-Za-z0-9_\-\.]{10,}"), "[토큰 지움]"),
    (re.compile(r"1//[A-Za-z0-9_\-]{20,}"), "[토큰 지움]"),
    (re.compile(r"GOCSPX-[A-Za-z0-9_\-]{10,}"), "[키 지움]"),
    (re.compile(r"(?i)(api[_-]?key|secret|token|password|refresh_token|access_token)(\"?\s*[:=]\s*\"?)[^\s\"',]{8,}"), r"\1\2[지움]"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[이메일]"),
    (re.compile(r"(?i)([A-Z]:\\Users\\)[^\\\s\"']+"), r"\1USER"),
]


def scrub(text):
    for pat, rep in SECRET_PATTERNS:
        text = pat.sub(rep, text)
    return text


# ---------------------------------------------------------------- GitHub
def gh(path, method="GET", body=None, raw=False, timeout=30):
    url = path if path.startswith("http") else f"https://api.github.com/{path.lstrip('/')}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", "pc-selfheal")
    req.add_header("Accept", "application/vnd.github.raw" if raw else "application/vnd.github+json")
    t = token()
    if t:
        req.add_header("Authorization", f"Bearer {t}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read()
    return b if raw else (json.loads(b) if b else {})


def list_branches():
    out, page = [], 1
    while page <= 5:
        got = gh(f"repos/{REPO}/branches?per_page=100&page={page}")
        out += got
        if len(got) < 100:
            break
        page += 1
    return out


def best_manifest(state):
    """main 과 claude/* 브랜치 중 pc-code/manifest.json 버전이 가장 높은 것."""
    cache = state.setdefault("branch_cache", {})
    best = None
    for b in list_branches():
        name, sha = b["name"], b["commit"]["sha"]
        if not (name == "main" or name.startswith("claude/")):
            continue
        c = cache.get(name)
        if not c or c.get("sha") != sha:
            try:
                m = json.loads(raw_get(sha, f"{CODE_DIR}/manifest.json"))
                c = {"sha": sha, "version": int(m.get("version", 0))}
            except urllib.error.HTTPError as e:
                c = {"sha": sha, "version": 0} if e.code == 404 else None
            except Exception:
                c = None
            if c is None:
                continue
            cache[name] = c
        if c["version"] and (best is None or c["version"] > best[2]):
            best = (name, sha, c["version"])
    if not best:
        return None
    m = json.loads(raw_get(best[1], f"{CODE_DIR}/manifest.json"))
    m["_branch"], m["_sha"] = best[0], best[1]
    return m


def raw_get(sha, repo_path, timeout=60):
    """raw.githubusercontent.com 은 API 횟수 제한에 안 걸려 (토큰 없어도 OK)."""
    url = f"https://raw.githubusercontent.com/{REPO}/{sha}/{urllib.parse.quote(repo_path)}"
    req = urllib.request.Request(url, headers={"User-Agent": "pc-selfheal"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fetch_file(m, repo_path):
    return raw_get(m["_sha"], repo_path)


def ensure_log_branch():
    try:
        gh(f"repos/{REPO}/branches/{LOG_BRANCH}")
        return True
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    main = gh(f"repos/{REPO}/git/ref/heads/main")
    gh(f"repos/{REPO}/git/refs", "POST", {"ref": f"refs/heads/{LOG_BRANCH}", "sha": main["object"]["sha"]})
    return True


def push_file(path, text, message):
    """pc-logs 브랜치에 파일 하나 올리기. 토큰 없으면 조용히 건너뜀."""
    if not token():
        return False
    import base64
    try:
        ensure_log_branch()
        sha = None
        try:
            cur = gh(f"repos/{REPO}/contents/{urllib.parse.quote(path)}?ref={LOG_BRANCH}")
            sha = cur.get("sha")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        body = {"message": message, "branch": LOG_BRANCH,
                "content": base64.b64encode(text.encode("utf-8")).decode()}
        if sha:
            body["sha"] = sha
        gh(f"repos/{REPO}/contents/{urllib.parse.quote(path)}", "PUT", body)
        return True
    except Exception as e:
        say(f"GitHub 기록 올리기 실패({path}): {e}")
        return False


# ---------------------------------------------------------------- 코드 업데이트
def group_folder(apps, group):
    for name, groups in APP_GROUPS.items():
        if group in groups and name in apps and apps[name].get("folder"):
            return Path(apps[name]["folder"])
    return None


def update_code(apps, state, only_groups=None):
    """최신 코드로 덮어쓰기. 돌려주는 값: 바뀐 묶음 목록. 실패해도 예외 안 던짐."""
    changed = []
    try:
        m = best_manifest(state)
    except Exception as e:
        say(f"최신 코드 확인 실패(인터넷?): {e}")
        return changed
    finally:
        save_state(state)
    if not m:
        say("저장소에 pc-code 가 아직 없음")
        return changed
    ver = int(m["version"])
    state["latest_seen"] = ver
    bad = set(state.get("bad_versions", []))

    # selfheal 자신
    sh = m.get("selfheal", {}).get("files", {})
    for fn, h in sh.items():
        p = HOME / fn
        try:
            if p.exists() and sha256(p.read_bytes()) == h:
                continue
            b = fetch_file(m, f"{CODE_DIR}/selfheal/{fn}")
            if sha256(b) == h:
                p.write_bytes(b)
                say(f"selfheal 업데이트: {fn}")
        except Exception as e:
            say(f"selfheal 업데이트 실패 {fn}: {e}")

    groups = m.get("groups", {})
    for g, info in groups.items():
        if only_groups and g not in only_groups:
            continue
        folder = group_folder(apps, g)
        if not folder or not folder.exists():
            continue
        marker = info.get("marker")
        if marker and not (folder / marker).exists():
            continue                      # 이 PC에 설치 안 된 묶음은 새로 깔지 않음
        installed = state.setdefault("installed", {}).get(g, 0)
        if ver in bad:
            continue
        # 기본 설정값 파일 (config.py 는 덮어쓰지 않고 기본값으로만 씀)
        for fn, h in info.get("defaults", {}).items():
            d = DEFAULTS / g / fn
            try:
                if d.exists() and sha256(d.read_bytes()) == h:
                    continue
                b = fetch_file(m, f"{CODE_DIR}/{g}/{fn}")
                if sha256(b) == h:
                    d.parent.mkdir(parents=True, exist_ok=True)
                    d.write_bytes(b)
            except Exception as e:
                say(f"기본값 파일 받기 실패 {g}/{fn}: {e}")
        todo = []
        for fn, h in info.get("files", {}).items():
            if fn in NEVER_TOUCH or ".." in fn or fn.startswith(("/", "\\")):
                continue
            p = folder / fn
            if p.exists() and sha256(p.read_bytes()) == h:
                continue
            todo.append((fn, h))
        if not todo:
            state["installed"][g] = max(installed, ver) if installed else ver
            continue
        try:
            new = {}
            for fn, h in todo:
                b = fetch_file(m, f"{CODE_DIR}/{g}/{fn}")
                if sha256(b) != h:
                    raise RuntimeError(f"{fn} 내용 확인 실패(다운로드 깨짐)")
                new[fn] = b
            bdir = BACKUP / g / str(installed or "before-selfheal")
            for fn in new:
                p = folder / fn
                if p.exists() and not (bdir / fn).exists():
                    bdir.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, bdir / fn)
            for fn, b in new.items():
                p = folder / fn
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(b)
            state.setdefault("previous", {})[g] = {"version": installed or "before-selfheal",
                                                    "files": list(new)}
            state["installed"][g] = ver
            changed.append(g)
            say(f"코드 업데이트: {g} → 버전 {ver} ({', '.join(new)}) [{m['_branch']}]")
        except Exception as e:
            say(f"코드 업데이트 실패 {g}: {e} (기존 코드로 계속)")
    save_state(state)
    return changed


def rollback(apps, state, groups):
    ok = []
    for g in groups:
        prev = state.get("previous", {}).get(g)
        folder = group_folder(apps, g)
        if not prev or not folder:
            continue
        bdir = BACKUP / g / str(prev["version"])
        for fn in prev["files"]:
            if (bdir / fn).exists():
                shutil.copy2(bdir / fn, folder / fn)
        ok.append(g)
        say(f"되돌림: {g} → {prev['version']}")
    return ok


def reapply(apps, state, groups):
    """되돌린 걸 다시 최신으로 (되돌려도 안 되면 최신 코드가 낫다)."""
    for g in groups:
        state.get("installed", {}).pop(g, None)
    update_code(apps, state, only_groups=groups)


# ---------------------------------------------------------------- 실행과 판단
FAIL_LINE = re.compile(r"Traceback \(most recent call last\)|\b\w+Error\b|\bException\b|실패|오류|멈춤|에러")
AUTH_HINT = re.compile(r"invalid_grant|RefreshError|Token has been expired|재로그인|로그인 실패|다시 로그인|unauthorized_client", re.I)
NET_HINT = re.compile(r"ConnectionError|ConnectTimeout|ReadTimeout|TimeoutError|timed out|getaddrinfo|NameResolution|"
                      r"Temporary failure|Max retries exceeded|RemoteDisconnected|ConnectionReset|HTTP Error 50[234]|"
                      r"\b50[234]\b.*(Server|Gateway|Unavailable)", re.I)
QUOTA_HINT = re.compile(r"quotaExceeded|uploadLimitExceeded|rateLimitExceeded|한도", re.I)
MISSING_MOD = re.compile(r"(?:ModuleNotFoundError|ImportError): No module named '([A-Za-z0-9_\.]+)'")


def log_files(folder):
    out = {}
    for p in folder.glob("*.txt"):
        n = p.name.lower()
        if "log" in n:
            try:
                st = p.stat()
                out[p.name] = (st.st_size, st.st_mtime)
            except Exception:
                pass
    return out


def new_log_text(folder, before):
    texts = {}
    for name, (size, mtime) in log_files(folder).items():
        old = before.get(name)
        if old and old == (size, mtime):
            continue
        p = folder / name
        try:
            b = p.read_bytes()
            if old and size >= old[0] and "error" not in name.lower():
                b = b[old[0]:]                      # 이번 실행에 새로 붙은 부분
            t = b.decode("utf-8", errors="replace")
            texts[name] = t[-20000:]
        except Exception:
            pass
    return texts


def afternoon_alive():
    """어제 오후(15~19시대)에 이 PC 에서 매시간 점검이 돌았나 → 그럼 저녁 영상을 오후로 미뤄도 안전."""
    y = (now() - timedelta(days=1)).strftime("%Y-%m-%d")
    return y in load_state().get("pm_seen", [])


def news_evening_pending(apps):
    """뉴스 폴더에 오늘 저녁 몫(pending_pm.json)이 남아 있나."""
    if "NewsShorts" not in apps:
        return False
    d = load_json(Path(apps["NewsShorts"].get("folder", "")) / "pending_pm.json", {})
    return (d.get("date") == now().strftime("%Y-%m-%d")
            and any(not e.get("done") for e in d.get("slots", [])))


def run_once(app, apps):
    a = apps[app]
    folder = Path(a["folder"])
    py = a.get("python") or sys.executable
    if not Path(py).exists():
        py = find_python(a.get("py_hint", "py -3")) or sys.executable
    boot = HOME / "selfheal_boot.py"
    defaults_dir = DEFAULTS / APP_GROUPS.get(app, ["news"])[0]
    cmd = [py, str(boot), a["script"], *a.get("args", [])]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               SELFHEAL_DEFAULTS=str(defaults_dir), SELFHEAL_APP=app,
               SELFHEAL_PM="1" if afternoon_alive() else "0")
    before = log_files(folder)
    start = now()
    say(f"[{app}] 실행: {Path(py).name} {a['script']} {' '.join(a.get('args', []))}")
    lines = []
    flags = 0
    try:
        proc = subprocess.Popen(cmd, cwd=str(folder), env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=flags)
        deadline = time.time() + RUN_TIMEOUT
        import threading
        # 출력 없이 멈춰도 4시간 뒤엔 반드시 끝냄 (readline 이 막혀서 시간 검사를 못 하는 경우 대비)
        watchdog = threading.Timer(RUN_TIMEOUT + 60, lambda: proc.poll() is None and proc.kill())
        watchdog.daemon = True
        watchdog.start()
        for raw in iter(proc.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            lines.append(line)
            if len(lines) > 4000:
                del lines[:1000]
            try:
                if sys.stdout:
                    print(line, flush=True)
            except Exception:
                pass
            if time.time() > deadline:
                proc.kill()
                lines.append("[selfheal] 4시간이 넘어서 멈춤")
                break
        code = proc.wait(timeout=60)
    except Exception as e:
        lines.append(f"[selfheal] 실행 자체가 안 됨: {e}")
        code = -1
    out = "\n".join(lines)
    logs = new_log_text(folder, before)
    return analyze(app, code, out, logs, start)


def analyze(app, code, out, logs, start):
    hard = []
    if code not in (0, None):
        hard.append(f"종료 코드 {code}")
    if "Traceback (most recent call last)" in out:
        hard.append("출력에 Traceback")
    for name, t in logs.items():
        if "error" in name.lower() or "crash" in name.lower():
            if t.strip():
                hard.append(f"{name} 새로 기록됨")
        elif "Traceback (most recent call last)" in t:
            hard.append(f"{name} 에 Traceback")
    soft = []
    for name, t in logs.items():
        for ln in t.splitlines():
            if FAIL_LINE.search(ln) and "error" not in name.lower():
                soft.append(f"{name}: {ln.strip()[:300]}")
    for ln in out.splitlines()[-300:]:
        if FAIL_LINE.search(ln) and not ln.startswith("  "):
            soft.append(f"출력: {ln.strip()[:300]}")
    everything = out + "\n" + "\n".join(logs.values())
    kind = "ok"
    if hard:
        kind = "fail"
    elif "[RETRY_LATER]" in out:
        kind = "wait"                       # 대본 등이 아직 안 와서 나중에 다시 (오류 아님)
    elif soft:
        kind = "warn"
    cause = None
    mm = MISSING_MOD.search(everything)
    if mm:
        cause = ("module", mm.group(1))
    elif AUTH_HINT.search(everything) and kind != "ok":
        cause = ("auth", None)
    elif QUOTA_HINT.search(everything) and kind != "ok":
        cause = ("quota", None)
    elif NET_HINT.search(everything) and kind != "ok":
        cause = ("network", None)
    # 같은 줄 반복 제거
    seen, soft2 = set(), []
    for s in soft:
        if s not in seen:
            seen.add(s)
            soft2.append(s)
    return {"app": app, "kind": kind, "code": code, "hard": hard, "soft": soft2[:60],
            "cause": cause, "out": out[-15000:], "logs": logs,
            "start": start.isoformat(timespec="seconds"), "end": now().isoformat(timespec="seconds")}


def pip_install(app, apps, mod):
    py = apps[app].get("python") or sys.executable
    pkg = PIP_NAMES.get(mod.split(".")[0], mod.split(".")[0].replace("_", "-"))
    say(f"[{app}] 없는 모듈 '{mod}' → pip install {pkg}")
    r = subprocess.run([py, "-m", "pip", "install", "--upgrade", pkg], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    say((r.stdout or "")[-500:] + (r.stderr or "")[-500:])
    return r.returncode == 0


def lock_alive(lock):
    """잠금 파일을 만든 프로그램이 아직 도는지. PC 가 도중에 꺼지면 잠금만 남아서 다음 실행까지 막히는 걸 피함."""
    try:
        if time.time() - lock.stat().st_mtime >= RUN_TIMEOUT + 600:
            return False
        pid = int(lock.read_text().strip())
    except Exception:
        return False
    if os.name != "nt":
        return True
    try:
        r = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, timeout=30)
        return "python" in decode_any(r.stdout).lower()
    except Exception:
        return True


def kill_stale(hours=5):
    """5시간 넘게 멈춰 있는 selfheal 자신의 프로세스만 끝냄 (명령줄에 selfheal.py 또는 selfheal_boot.py 가 있는 것만).
    다른 프로그램(자동매매 등)은 절대 건드리지 않음."""
    if os.name != "nt":
        return
    ps = ("$cut=(Get-Date).AddHours(-%d); Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and "
          "($_.CommandLine -like '*\\selfheal\\selfheal.py*' -or $_.CommandLine -like '*\\selfheal\\selfheal_boot.py*') "
          "-and $_.CreationDate -lt $cut -and $_.ProcessId -ne %d } | ForEach-Object { "
          "Write-Output ($_.ProcessId.ToString() + ' ' + $_.CommandLine); Stop-Process -Id $_.ProcessId -Force }") % (hours, os.getpid())
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=120)
        out = decode_any(r.stdout).strip()
        if out:
            say("멈춰 있던 selfheal 프로세스 정리: " + scrub(out)[:500])
            for f in HOME.glob("*.lock"):
                if not lock_alive(f):
                    f.unlink(missing_ok=True)
    except Exception as e:
        say(f"멈춘 프로세스 정리 못 함: {e}")


def run_app(app, why="schedule"):
    if why in ("schedule", "manual"):
        kill_stale()
    apps = load_json(APPS_FILE, {})
    if app not in apps:
        say(f"'{app}' 작업을 apps.json 에서 못 찾음. START_selfheal_windows.bat 을 다시 실행해 줘.")
        return 2
    lock = HOME / f"{app}.lock"
    try:
        if lock.exists() and lock_alive(lock):
            say(f"[{app}] 이미 실행 중이라 건너뜀")
            return 0
        lock.write_text(str(os.getpid()))
    except Exception:
        pass
    try:
        return _run_app(app, apps, why)
    finally:
        try:
            lock.unlink()
        except Exception:
            pass


def _run_app(app, apps, why):
    if why == "wait":
        os.environ["NEWS_WAIT_MINUTES"] = "10"      # 다시 시도할 땐 오래 안 기다림
    state = load_state()
    groups = APP_GROUPS.get(app, [])
    changed = update_code(apps, state, only_groups=groups)
    attempts, fixes = [], []
    r = run_once(app, apps)
    attempts.append(r)
    tried = set()
    while r["kind"] == "fail" and len(attempts) < 3:
        cause = r["cause"]
        if cause and cause[0] == "module" and "module" not in tried:
            tried.add("module")
            if pip_install(app, apps, cause[1]):
                fixes.append(f"없는 모듈 {cause[1]} 설치")
                r = run_once(app, apps)
                attempts.append(r)
                continue
        if changed and "rollback" not in tried:
            tried.add("rollback")
            back = rollback(apps, state, changed)
            if back:
                fixes.append(f"새 코드({', '.join(back)})에서 실패 → 이전 코드로 다시 실행")
                r = run_once(app, apps)
                attempts.append(r)
                if r["kind"] == "fail":
                    reapply(apps, state, back)          # 이전 것도 실패 → 최신으로 돌려둠
                    fixes.append("이전 코드도 실패 → 최신 코드로 돌려둠")
                else:
                    bad = state.setdefault("bad_versions", [])
                    bad.append(state.get("latest_seen"))
                    state["bad_versions"] = sorted(set(x for x in bad if x))[-20:]
                    fixes.append(f"버전 {state.get('latest_seen')} 은 문제 있음으로 표시(고친 버전 나올 때까지 이전 코드 사용)")
                continue
        if cause and cause[0] == "network" and "network" not in tried:
            tried.add("network")
            fixes.append("인터넷 일시 오류 → 10분 뒤 다시 실행")
            time.sleep(600)
            r = run_once(app, apps)
            attempts.append(r)
            continue
        break
    finish(app, apps, state, attempts, fixes, why)
    return 0 if r["kind"] != "fail" else 1


def finish(app, apps, state, attempts, fixes, why):
    r = attempts[-1]
    st = state.setdefault("apps", {}).setdefault(app, {})
    today = now().strftime("%Y-%m-%d")
    if st.get("rerun_day") != today:
        st["rerun_day"], st["reruns"] = today, 0
    if why == "rerun":
        st["reruns"] = st.get("reruns", 0) + 1
    if r["kind"] == "wait":
        st["waits"] = (st.get("waits", 0) + 1) if st.get("wait_day") == today else 1
        st["wait_day"] = today
    st.update({"last_run": r["end"], "last_result": r["kind"],
               "last_version": state.get("installed", {}).get(APP_GROUPS.get(app, ["?"])[0])})
    if r["kind"] == "fail":
        st["failed_at"] = r["end"]
        st["failed_version"] = state.get("latest_seen", 0)
    else:
        st.pop("failed_at", None)
    save_state(state)
    say(f"[{app}] 결과: {r['kind']} {'; '.join(r['hard'])} {('/ 고친 시도: ' + ', '.join(fixes)) if fixes else ''}")

    status = {"app": app, "result": r["kind"], "why": why, "start": attempts[0]["start"], "end": r["end"],
              "attempts": len(attempts), "fixes": fixes, "cause": r["cause"],
              "code_version": state.get("installed", {}), "latest_seen": state.get("latest_seen"),
              "selfheal": SELFHEAL_VERSION, "python": apps[app].get("python_version"),
              "summary": scrub("; ".join(r["hard"] + r["soft"][:5]))[:1500]}
    if app == "GameShorts":                 # 클라우드가 무엇이 올라갔는지 보고 다음 편을 정함
        hist = Path(apps[app]["folder"]) / "game_history.csv"
        if hist.exists():
            push_file("status/game_history.csv", hist.read_text(encoding="utf-8-sig"), "게임 쇼츠 업로드 기록")
    push_file(f"status/{app}.json", json.dumps(status, ensure_ascii=False, indent=2),
              f"{app} {r['kind']} {r['end'][:16]}")
    if r["kind"] in ("fail", "warn"):
        rep = report_text(app, apps, state, attempts, fixes, why)
        stamp = now().strftime("%Y-%m-%d_%H%M")
        local = HOME / "reports"
        local.mkdir(exist_ok=True)
        (local / f"{stamp}_{app}_{r['kind']}.md").write_text(rep, encoding="utf-8")
        push_file(f"errors/{stamp}_{app}_{r['kind']}.md", rep, f"{app} {r['kind']} 보고 {stamp}")


def report_text(app, apps, state, attempts, fixes, why):
    r = attempts[-1]
    a = apps[app]
    folder = Path(a["folder"])
    files = {}
    for g in APP_GROUPS.get(app, []):
        for p in sorted(folder.glob("*.py")):
            try:
                files[p.name] = sha256(p.read_bytes())[:12]
            except Exception:
                pass
    cfg_names = []
    try:
        cfg_names = sorted(set(re.findall(r"^([A-Z_][A-Z0-9_]*)\s*=", (folder / "config.py").read_text(
            encoding="utf-8", errors="replace"), re.M)))
    except Exception:
        pass
    parts = [f"# {app} {r['kind']} ({r['end']})", "",
             f"- 실행 이유: {why}, 시도 {len(attempts)}번, PC가 한 일: {', '.join(fixes) or '없음'}",
             f"- 판단: {', '.join(r['hard']) or '(hard 없음)'} / 원인 추정: {r['cause']}",
             f"- 설치된 코드 버전: {state.get('installed', {})}, 저장소 최신: {state.get('latest_seen')}, "
             f"문제 버전: {state.get('bad_versions', [])}",
             f"- 파이썬: {a.get('python_version')}, 스크립트: {a['script']} {' '.join(a.get('args', []))}",
             f"- PC 폴더 .py 해시(앞 12자): {json.dumps(files, ensure_ascii=False)}",
             f"- PC config.py 설정 이름(값은 안 올림): {', '.join(cfg_names)}", ""]
    if r["soft"]:
        parts += ["## 경고 줄", "```", *r["soft"], "```", ""]
    for name, t in r["logs"].items():
        parts += [f"## {name} (이번 실행분)", "```", t[-8000:], "```", ""]
    parts += ["## 화면 출력 (마지막 부분)", "```", r["out"][-10000:], "```"]
    if len(attempts) > 1:
        parts += ["", "## 첫 번째 시도 출력 (마지막 부분)", "```", attempts[0]["out"][-5000:], "```"]
    return scrub("\n".join(parts))


# ---------------------------------------------------------------- 매시간 점검
def task_enabled(name):
    """작업 스케줄러에 있고 꺼져 있지 않은지. 사용자가 일부러 끈 작업은 대신 돌리지 않음."""
    if os.name != "nt":
        return True
    xml = query_task_xml(name)
    if not xml:
        return False
    settings = re.search(r"<Settings>.*?</Settings>", xml, re.S)
    return not (settings and re.search(r"<Enabled>\s*false\s*</Enabled>", settings.group(0), re.I))


def missed_today(app, state):
    """오늘 돌았어야 하는데 기록이 없나."""
    if app not in CATCH_UP or now().hour >= 22:
        return False
    at, days = CATCH_UP[app]
    if now().weekday() not in days:
        return False
    hh, mm = map(int, at.split(":"))
    due = now().replace(hour=hh, minute=mm, second=0, microsecond=0) + timedelta(minutes=70)
    last = str(state.get("apps", {}).get(app, {}).get("last_run") or "")[:10]
    return now() >= due and last != now().strftime("%Y-%m-%d") and task_enabled(app)


def pc_snapshot(apps, state, latest):
    """클라우드에서 PC 상태를 볼 수 있게: 작업별 마지막 실행, 스케줄 켜짐, 최근 실행 로그 몇 줄."""
    tails = {}
    for app, fn in (("NewsShorts", "auto_log.txt"), ("NewsWeekly", "weekly_log.txt"),
                    ("TravelShorts", "travel_auto_log.txt"), ("TravelWeekly", "travel_weekly_log.txt"),
                    ("GameShorts", "game_upload_log.txt")):
        try:
            f = Path(apps[app]["folder"]) / fn
            tails[app] = [scrub(x)[:300] for x in f.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]]
        except Exception:
            pass
    return {"date": now().strftime("%Y-%m-%d"), "time": now().isoformat(timespec="seconds"),
            "selfheal": SELFHEAL_VERSION,
            "apps": {k: {"last_run": state.get("apps", {}).get(k, {}).get("last_run"),
                         "last_result": state.get("apps", {}).get(k, {}).get("last_result"),
                         "enabled": task_enabled(k), "running": lock_alive(HOME / f"{k}.lock")} for k in apps},
            "code_version": state.get("installed", {}), "latest_seen": latest, "log_tail": tails,
            "selfheal_log_tail": selfheal_tail(), "task_commands": task_commands(apps)}


def adopt_unlinked(apps):
    """누가 작업을 다시 등록해서 selfheal 을 안 거치게 됐으면 (예: 옛 설치 파일 재실행) 다시 연결."""
    runner = sys.executable
    if runner.lower().endswith("pythonw.exe") and Path(runner).with_name("python.exe").exists():
        runner = str(Path(runner).with_name("python.exe"))
    for name in KNOWN_TASKS:
        xml = query_task_xml(name)
        if not xml or "selfheal.py" in xml:
            continue
        info = parse_task(name, xml)
        if not info or info == "already":
            continue
        (HOME / "original_tasks").mkdir(exist_ok=True)
        (HOME / "original_tasks" / f"{name}.xml").write_bytes(xml.encode("utf-16"))
        apps[name] = info
        save_json(APPS_FILE, apps)
        ok, msg = rewrite_task(name, xml, runner)
        say(f"[{name}] selfheal 을 안 거치고 있어서 다시 연결: {'OK' if ok else '실패 ' + msg[:200]}")


def selfheal_tail(n=40):
    try:
        return [scrub(x)[:300] for x in LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-n:]]
    except Exception:
        return []


def task_commands(apps):
    """작업 스케줄러가 실제로 무엇을 실행하는지 (selfheal 을 거치는지 확인용)."""
    out = {}
    if os.name != "nt":
        return out
    for name in sorted(set(KNOWN_TASKS) | set(apps) | {"SelfHealCheck", "NewsShortsRetry"}):
        try:
            xml = query_task_xml(name)
            if not xml:
                continue
            c = re.search(r"<Command>(.*?)</Command>", xml, re.S)
            a = re.search(r"<Arguments>(.*?)</Arguments>", xml, re.S)
            out[name] = scrub(((c.group(1) if c else "") + " " + (a.group(1) if a else "")).replace("&quot;", '"'))[:300]
        except Exception:
            pass
    return out


def check():
    lock = HOME / "check.lock"
    if lock.exists() and lock_alive(lock):
        say("매시간 점검: 이전 점검이 아직 도는 중이라 건너뜀")
        return 0
    try:
        lock.write_text(str(os.getpid()))
    except Exception:
        pass
    try:
        return _check()
    finally:
        try:
            lock.unlink()
        except Exception:
            pass


def _check():
    kill_stale()
    apps = load_json(APPS_FILE, {})
    state = load_state()
    busy = [a for a in apps if (HOME / f"{a}.lock").exists() and lock_alive(HOME / f"{a}.lock")]
    if busy:
        update_code(apps, state, only_groups=["__none__"])   # 작업 도는 중엔 selfheal 자신만
    else:
        update_code(apps, state)       # 작업이 selfheal 을 안 거쳐 돌아도 코드는 매시간 최신으로
    latest = state.get("latest_seen", 0)
    today = now().strftime("%Y-%m-%d")
    ran = []
    if os.name == "nt" and state.get("adopt_day") != today:
        try:
            adopt_unlinked(apps)
        except Exception as e:
            say(f"작업 연결 점검 문제(내일 다시): {e}")
        state["adopt_day"] = today
        save_state(state)
        apps = load_json(APPS_FILE, {})
    # 상태 기록은 무슨 실행보다도 먼저 (실행이 길어지거나 막혀도 클라우드에서 볼 수 있게)
    mark = f"{today} v{SELFHEAL_VERSION} {'night' if now().hour >= 21 else 'day'}"
    if state.get("alive_mark") != mark:
        info = pc_snapshot(apps, state, latest)
        if push_file("status/_pc.json", json.dumps(info, ensure_ascii=False, indent=2), f"PC 켜짐 {today}"):
            state["alive_mark"] = mark
            save_state(state)
    if 15 <= now().hour < 20 and today not in state.get("pm_seen", []):
        state["pm_seen"] = (state.get("pm_seen", []) + [today])[-7:]
        save_state(state)
    if now().hour >= 15 and news_evening_pending(apps):
        say("[NewsShorts] 저녁 뉴스 영상: 오후 최신 대본 확인")
        run_app("NewsShorts", why="evening")
        ran.append("NewsShorts")
        state = load_state()
    for app in apps:
        st = state.get("apps", {}).get(app, {})
        if st.get("last_result") == "wait":
            try:
                last = datetime.fromisoformat(st["last_run"])
            except Exception:
                last = now() - timedelta(hours=2)
            if (last.date() == now().date() and now().hour < 21 and st.get("waits", 0) < 14
                    and now() - last >= timedelta(minutes=50)):
                say(f"[{app}] 기다리던 것(대본 등)이 왔는지 다시 실행")
                run_app(app, why="wait")
                ran.append(app)
                state = load_state()
            continue
        if st.get("last_result") != "fail" or not st.get("failed_at"):
            continue
        try:
            failed_at = datetime.fromisoformat(st["failed_at"])
        except Exception:
            continue
        if now() - failed_at > timedelta(hours=20):
            continue
        if st.get("rerun_day") == today and st.get("reruns", 0) >= MAX_RERUNS_PER_DAY:
            continue
        if latest and latest > int(st.get("failed_version") or 0) and latest not in state.get("bad_versions", []):
            say(f"[{app}] 고친 코드(버전 {latest})가 올라와서 다시 실행")
            run_app(app, why="rerun")
            ran.append(app)
            state = load_state()
    for app in apps:
        if app not in ran and missed_today(app, state):
            say(f"[{app}] 오늘 실행 기록이 없어서 지금 실행")
            run_app(app, why="catchup")
            state = load_state()
    try:
        adopt_travel_weekly(apps)
    except Exception as e:
        say(f"여행 주간 작업 자동 등록 문제(다음 점검 때 다시): {e}")
    try:
        adopt_game(apps)
    except Exception as e:
        say(f"게임 쇼츠 작업 자동 등록 문제(다음 점검 때 다시): {e}")
    return 0


def adopt_travel_weekly(apps, force=False):
    """여행 주간 롱폼 (매주 토요일)."""
    return adopt_travel_script(apps, "TravelWeekly", "travel_weekly.py",
                               ["/SC", "WEEKLY", "/D", TRAVEL_WEEKLY_DAY, "/ST", TRAVEL_WEEKLY_TIME], force)


def adopt_game(apps, force=False):
    """게임 쇼츠 업로드 (매일)."""
    return adopt_travel_script(apps, "GameShorts", "game_upload.py", ["/SC", "DAILY", "/ST", GAME_TIME], force)


def adopt_travel_script(apps, name, script, schedule, force=False):
    """여행 쇼츠 폴더에 script 가 있는데 작업(name)이 없으면 → selfheal 로 도는 작업을 만듦.
    작업 스케줄러에 이미 (bat 로) 있으면 실행 명령만 selfheal 로 바꿈. 사용자가 할 일 없음."""
    if os.name != "nt" or "TravelShorts" not in apps:
        return False
    tf = Path(apps["TravelShorts"].get("folder", ""))
    if not (tf / script).exists():
        return False
    xml = query_task_xml(name)
    if name in apps and xml and not force:
        return False
    runner = sys.executable
    if runner.lower().endswith("pythonw.exe") and Path(runner[:-5] + ".exe").exists():
        runner = runner[:-5] + ".exe"
    apps[name] = {"folder": str(tf), "script": script, "args": ["--auto"],
                  "python": apps["TravelShorts"].get("python"),
                  "py_hint": apps["TravelShorts"].get("py_hint", "py -3")}
    save_json(APPS_FILE, apps)
    if xml and "selfheal.py" in xml:
        return True
    if xml:
        (HOME / "original_tasks").mkdir(exist_ok=True)
        (HOME / "original_tasks" / f"{name}.xml").write_bytes(xml.encode("utf-16"))
        ok, msg = rewrite_task(name, xml, runner)
    else:
        tr = f'"{runner}" "{HOME / "selfheal.py"}" run {name}'
        r = subprocess.run(["schtasks", "/Create", "/F", *schedule, "/TN", name, "/TR", tr], capture_output=True)
        ok, msg = r.returncode == 0, decode_any(r.stdout + r.stderr)
        if ok:
            x2 = query_task_xml(name)
            if x2:
                rewrite_task(name, x2, runner)     # 놓치면 켜질 때 실행 + 배터리 조건 끄기
    say(f"{name} 작업 등록: {'OK' if ok else '실패 ' + msg.strip()[:200]}")
    return ok


# ---------------------------------------------------------------- 설치
def find_python(hint):
    """'py -3', 'py -3.13', 'python', 경로 → 실제 python.exe 경로."""
    hint = (hint or "").strip().strip('"')
    if hint.lower().endswith(".exe") and Path(hint).exists():
        return hint
    parts = hint.split()
    if parts and parts[0].lower() in ("py", "py.exe"):
        cmd = parts
    elif parts and parts[0].lower() in ("python", "python.exe", "python3"):
        cmd = [parts[0]]
    else:
        cmd = ["py", "-3"]
    try:
        r = subprocess.run(cmd + ["-c", "import sys;print(sys.executable)"], capture_output=True, text=True, timeout=60)
        p = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
        return p if p and Path(p).exists() else None
    except Exception:
        return None


def decode_any(b):
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16")
    for enc in ("utf-8", "cp949", "mbcs"):
        try:
            return b.decode(enc)
        except Exception:
            continue
    return b.decode("utf-8", errors="replace")


def query_task_xml(name):
    r = subprocess.run(["schtasks", "/Query", "/TN", name, "/XML"], capture_output=True)
    if r.returncode != 0:
        return None
    return decode_any(r.stdout)


def parse_task(name, xml):
    """작업 스케줄러 XML → 폴더·파이썬·스크립트·인자."""
    cmd = re.search(r"<Command>(.*?)</Command>", xml, re.S)
    args = re.search(r"<Arguments>(.*?)</Arguments>", xml, re.S)
    wd = re.search(r"<WorkingDirectory>(.*?)</WorkingDirectory>", xml, re.S)
    unesc = lambda s: (s or "").replace("&quot;", '"').replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").strip()
    command = unesc(cmd.group(1) if cmd else "").strip('"')
    arguments = unesc(args.group(1) if args else "")
    if "selfheal.py" in command + arguments:
        return "already"
    text = command + " " + arguments
    folder = None
    if command.lower().endswith((".bat", ".cmd")) and Path(command).exists():
        folder = Path(command).parent
        text += "\n" + decode_any(Path(command).read_bytes())
    m = re.search(r'cd\s+/d\s+"?([^"&\r\n]+?)"?\s*(?:&&|\r?\n|$)', arguments, re.I)
    if not folder and m:
        folder = Path(m.group(1).rstrip(". \\"))
    if not folder and wd:
        folder = Path(unesc(wd.group(1)).strip('"'))
    if not folder and command.lower().endswith(".py"):
        folder = Path(command).parent
    # 파이썬 스크립트와 인자 찾기 (selfheal/setup 관련은 무시)
    script, sargs = None, []
    for mm in re.finditer(r"([\w\-]+\.py)\b([^\r\n&|>]*)", text):
        if mm.group(1).lower().startswith(("setup_", "selfheal")):
            continue
        script = mm.group(1)
        sargs = mm.group(2).split()
        break
    if not folder or not script:
        return None
    py_hint = "py -3"
    venv = re.search(r"([\w\.\-\\]*\.venv[\w\-]*\\Scripts\\python\.exe)", text, re.I)
    if venv:
        p = Path(venv.group(1))
        py_hint = str(p if p.is_absolute() else folder / p)
    else:
        pyver = re.search(r"\bpy(?:\.exe)?\s+(-3(?:\.\d+)?)", text)
        if pyver:
            py_hint = f"py {pyver.group(1)}"
        elif re.search(r"(^|\s|\")python(\.exe)?\s", text) and "where py" not in text:
            py_hint = "python"
    py = find_python(py_hint)
    ver = None
    if py:
        try:
            ver = subprocess.run([py, "-c", "import sys;print(sys.version.split()[0])"], capture_output=True,
                                 text=True, timeout=60).stdout.strip()
        except Exception:
            pass
    return {"folder": str(folder), "script": script, "args": sargs, "python": py, "py_hint": py_hint,
            "python_version": ver}


def set_tag(xml, parent, tag, value):
    if re.search(fr"<{tag}>.*?</{tag}>", xml, re.S):
        return re.sub(fr"<{tag}>.*?</{tag}>", lambda _m: f"<{tag}>{value}</{tag}>", xml, count=1, flags=re.S)
    return xml.replace(f"<{parent}>", f"<{parent}>\n    <{tag}>{value}</{tag}>", 1)


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def rewrite_task(name, xml, runner_py):
    """작업 시간·조건은 그대로 두고, 실행 명령만 selfheal 로 바꿈. 놓친 실행은 켜지면 바로 실행."""
    new_exec = (f"<Exec>\n      <Command>{esc(runner_py)}</Command>\n"
                f"      <Arguments>{esc(chr(34) + str(HOME / 'selfheal.py') + chr(34))} run {name}</Arguments>\n"
                f"      <WorkingDirectory>{esc(str(HOME))}</WorkingDirectory>\n    </Exec>")
    x = re.sub(r"<Exec>.*?</Exec>", lambda _m: new_exec, xml, count=1, flags=re.S)
    if "<Settings>" in x:
        x = set_tag(x, "Settings", "StartWhenAvailable", "true")
        x = set_tag(x, "Settings", "DisallowStartIfOnBatteries", "false")
        x = set_tag(x, "Settings", "StopIfGoingOnBatteries", "false")
        x = set_tag(x, "Settings", "WakeToRun", "true")
    x = re.sub(r"^<\?xml[^>]*\?>", lambda _m: '<?xml version="1.0" encoding="UTF-16"?>', x.lstrip("\ufeff").lstrip())
    f = HOME / f"_task_{name}.xml"
    f.write_bytes(x.encode("utf-16"))
    r = subprocess.run(["schtasks", "/Create", "/TN", name, "/XML", str(f), "/F"], capture_output=True)
    msg = decode_any(r.stdout + r.stderr)
    if r.returncode == 0:
        return True, "작업 변경 완료 (PC가 꺼져 있어서 놓치면 켜질 때 바로 실행)"
    # 안 되면 명령만 바꾸기
    tr = f'"{runner_py}" "{HOME / "selfheal.py"}" run {name}'
    r2 = subprocess.run(["schtasks", "/Change", "/TN", name, "/TR", tr], capture_output=True)
    if r2.returncode == 0:
        return True, "작업 명령 변경 완료"
    return False, msg + decode_any(r2.stdout + r2.stderr)


def ask_token():
    url = ("https://github.com/settings/personal-access-tokens/new?name=PC-selfheal"
           "&description=PC%20error%20reports%20to%20pc-logs%20branch&expires_in=none&contents=write")
    print()
    print("=" * 64)
    print(" GitHub 토큰 넣기 (오류를 Claude한테 자동으로 보내는 열쇠, 한 번만)")
    print("=" * 64)
    print(" 곧 브라우저에 GitHub 토큰 만드는 화면이 열려. 이름·권한은 미리 채워져 있어.")
    print(" 1) 'Repository access' 에서 'Only select repositories' 누르고")
    print(f"    '{REPO.split('/')[1]}' 하나만 골라줘.")
    print(" 2) 맨 아래 초록 버튼 'Generate token' → 한 번 더 'Generate token'")
    print(" 3) 나온 github_pat_... 글자를 복사(옆의 복사 아이콘)해서")
    print("    이 검은 창에 마우스 오른쪽 클릭으로 붙여넣고 엔터.")
    print(" (건너뛰려면 그냥 엔터. 그래도 PC 안에서 스스로 고치기는 돼)")
    print()
    try:
        import webbrowser
        webbrowser.open(url)
    except Exception:
        print(" 브라우저가 안 열리면 이 주소로: " + url)
    for _ in range(3):
        try:
            t = input(" 토큰 붙여넣기: ").strip()
        except EOFError:
            t = ""
        if not t:
            print(" 건너뜀. 나중에 selfheal_token_windows.bat 으로 넣을 수 있어.")
            return False
        TOKEN_FILE.write_text(t, encoding="utf-8")
        try:
            gh(f"repos/{REPO}")
            ensure_log_branch()
            if push_file("status/_install.json", json.dumps({"installed": now().isoformat(timespec="seconds"),
                                                              "selfheal": SELFHEAL_VERSION}),
                         "selfheal 설치"):
                print(" 토큰 확인 완료! 오류 보고가 자동으로 올라가.")
                return True
            print(" 토큰은 맞는데 쓰기 권한이 없어. 'Contents: Read and write' 랑 저장소 선택을 확인해 줘.")
        except Exception as e:
            print(f" 토큰 확인 실패: {e}. 다시 붙여넣어 줘.")
        TOKEN_FILE.unlink(missing_ok=True)
    return False


def install():
    src = Path(__file__).resolve().parent
    target = Path.home() / "selfheal"
    target.mkdir(exist_ok=True)
    for fn in ("selfheal.py", "selfheal_boot.py"):
        if (src / fn).resolve() != (target / fn).resolve():
            shutil.copy2(src / fn, target / fn)
    for d in ("defaults",):
        if (src / d).exists() and not (target / d).exists():
            shutil.copytree(src / d, target / d)
    if src != target:
        # 설치된 위치의 프로그램으로 이어서 실행
        return subprocess.call([sys.executable, str(target / "selfheal.py"), "install"])

    print("\nPC 자동 작업 스스로 고치기 설치를 시작할게.\n")
    runner = sys.executable
    runner_w = str(Path(runner).with_name("pythonw.exe"))
    if not Path(runner_w).exists():
        runner_w = runner
    apps = load_json(APPS_FILE, {})
    (HOME / "original_tasks").mkdir(exist_ok=True)
    found = 0
    for name in KNOWN_TASKS:
        xml = query_task_xml(name)
        if not xml:
            print(f" - {name}: 작업 스케줄러에 없음 (건너뜀)")
            continue
        info = parse_task(name, xml)
        if info == "already":
            print(f" - {name}: 이미 연결돼 있음")
            found += 1
            continue
        if not info:
            print(f" - {name}: 실행 명령을 못 읽음 (건너뜀)")
            continue
        (HOME / "original_tasks" / f"{name}.xml").write_bytes(xml.encode("utf-16"))
        apps[name] = info
        save_json(APPS_FILE, apps)
        ok, msg = rewrite_task(name, xml, runner)
        print(f" - {name}: {info['script']} @ {info['folder']} → {'OK' if ok else '실패'} ({msg.strip()[:200]})")
        if ok:
            found += 1
        else:
            apps.pop(name, None)
            save_json(APPS_FILE, apps)
    # 같은 폴더 공유하는 작업 (주간·성장) 은 작업이 없더라도 폴더 정보 채워 둠
    print()
    tr = f'"{runner_w}" "{HOME / "selfheal.py"}" check'
    r = subprocess.run(["schtasks", "/Create", "/F", "/SC", "HOURLY", "/MO", "1", "/TN", "SelfHealCheck", "/TR", tr],
                       capture_output=True)
    print(" - SelfHealCheck(매시간 점검): " + ("OK" if r.returncode == 0 else decode_any(r.stdout + r.stderr)))

    kill_stale()
    print("\n 최신 코드 받는 중...")
    state = load_state()
    ch = update_code(apps, state)
    print(f" 코드 업데이트: {', '.join(ch) if ch else '이미 최신이거나 받을 것 없음'}")
    try:
        if "TravelWeekly" not in apps and adopt_travel_weekly(apps):
            print(" - TravelWeekly(여행 주간 롱폼, 매주 토요일): OK")
            found += 1
    except Exception as e:
        print(f" - TravelWeekly 자동 등록 못 함: {e}")
    if not token():
        print("\n 마지막 단계(선택): 오류가 나면 Claude가 보고 고칠 수 있게 GitHub 토큰을 넣어 줘.")
        ask_token()
    print(f"\n끝! 연결된 작업 {found}개. 앞으로 오류가 나면 PC가 먼저 고쳐 보고, 안 되면 Claude가 고쳐서 다시 돌려.")
    print(f"기록: {LOG_FILE}")
    return 0


def uninstall():
    for f in (HOME / "original_tasks").glob("*.xml"):
        r = subprocess.run(["schtasks", "/Create", "/TN", f.stem, "/XML", str(f), "/F"], capture_output=True)
        print(f" - {f.stem}: {'원래대로' if r.returncode == 0 else decode_any(r.stdout + r.stderr)}")
    subprocess.run(["schtasks", "/Delete", "/TN", "SelfHealCheck", "/F"], capture_output=True)
    print("끝. 코드 파일은 그대로 둠.")
    return 0


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 0
    c = args[0]
    try:
        if c == "install":
            return install()
        if c == "run" and len(args) > 1:
            return run_app(args[1], why=(args[2] if len(args) > 2 else "schedule"))
        if c == "check":
            return check()
        if c == "update":
            ch = update_code(load_json(APPS_FILE, {}), load_state())
            print("업데이트:", ch or "없음")
            return 0
        if c == "adopt-travel-weekly":
            update_code(load_json(APPS_FILE, {}), load_state(), only_groups=["travel"])
            ok = adopt_travel_weekly(load_json(APPS_FILE, {}), force=True)
            print("여행 주간 작업 연결:", "OK" if ok else "안 됨 (TravelShorts 가 selfheal 에 없거나 travel_weekly.py 없음)")
            return 0 if ok else 1
        if c == "token":
            return 0 if ask_token() else 1
        if c == "uninstall":
            return uninstall()
    except Exception:
        err = traceback.format_exc()
        say("selfheal 자체 오류:\n" + err)
        try:
            push_file(f"errors/{now():%Y-%m-%d_%H%M}_selfheal_{c}_fail.md",
                      scrub(f"# selfheal {c} 자체 오류\n```\n{err}\n```"), "selfheal 오류")
        except Exception:
            pass
        if c == "run" and len(args) > 1:
            # selfheal 이 망가져도 원래 작업은 돌게: 원래 bat 방식으로 직접 실행
            a = load_json(APPS_FILE, {}).get(args[1])
            if a:
                return subprocess.call([a.get("python") or sys.executable, a["script"], *a.get("args", [])],
                                       cwd=a["folder"])
        return 1
    print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
