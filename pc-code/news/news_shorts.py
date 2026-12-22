# -*- coding: utf-8 -*-
"""
오늘 뉴스 쇼츠 만들기 + 유튜브 올리기 (하루 한 번 실행)

  1) Claude가 웹 검색으로 오늘 정치·화제·증시 뉴스를 골라 대본을 써요 (출처 2곳 이상 확인)
  2) 네가 대본을 보고 올릴지 정해요  ← 사람 확인 단계 (건너뛸 수 없음)
  3) AI 음성 + 그래픽으로 영상을 만들어요
  4) 영상을 한 번 더 보고 OK 하면 유튜브에 올려요 (바로 공개 또는 시간 예약)

사용법 (이 폴더에서):  python news_shorts.py
  --test       키 없이 샘플 대본으로 영상만 만들어 보기 (업로드 안 함)
  --no-upload  영상까지만 만들고 업로드는 안 함
  --resume     대본은 다시 안 쓰고, 가장 최근 대본(scripts.json)으로 영상부터 이어서 만들기
  --auto       질문 없이 전부 자동 (작업 스케줄러 예약 실행용, config.AUTO_REVIEW 참고)
"""
import sys
if sys.version_info < (3, 10):
    print("\n파이썬 버전이 너무 낮아 (지금 %d.%d). 3.10 이상이 필요해." % sys.version_info[:2])
    print("python.org/downloads 에서 최신 파이썬을 설치하고 (설치 첫 화면 'Add python.exe to PATH' 체크),")
    print("install_windows.bat 을 다시 실행해 줘.")
    sys.exit(1)

import argparse
import csv
import json
import os
import subprocess
import sys
import webbrowser
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import config
try:                                    # 옛날 config.py 라도 멈추지 않게 빠진 설정은 기본값으로
    import config_defaults
    config_defaults.fill(config)
except ImportError:
    pass

BASE = Path(__file__).resolve().parent
OUT = BASE / "output"
HISTORY = BASE / "history.csv"
HIST_FIELDS = ["date", "category", "headline", "title", "file", "status", "publish_at", "video_id"]
TZ = ZoneInfo(config.TIMEZONE)


def load_keys():
    f = BASE / "keys.txt"
    if f.exists():
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip():
                    os.environ.setdefault(k.strip(), v.strip())


def load_history():
    if not HISTORY.exists():
        return []
    with open(HISTORY, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def add_history(row):
    new = not HISTORY.exists()
    with open(HISTORY, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HIST_FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def open_file(p):
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(p))
        elif sys.platform == "darwin":
            subprocess.run(["open", str(p)])
        else:
            subprocess.run(["xdg-open", str(p)])
    except Exception:
        print(f"   (직접 열어줘: {p})")


def ask(q, choices):
    while True:
        a = input(q).strip().lower()
        if a in choices:
            return a
        print(f"   {' / '.join(choices)} 중에 골라줘.")


def find_drive_dir():
    if config.DRIVE_DIR:
        return Path(config.DRIVE_DIR)
    roots = []
    if sys.platform.startswith("win"):
        roots += [Path(f"{c}:/") for c in "GHIJKLMNOPQRSTUVWXYZDEF"]
    home = Path.home()
    roots += [home, home / "Google Drive"] + list((home / "Library" / "CloudStorage").glob("GoogleDrive-*"))
    for r in roots:
        for sub in ("내 드라이브", "My Drive", ""):
            p = r / sub / "news-shorts-scripts" if sub else r / "news-shorts-scripts"
            try:
                if p.is_dir():
                    return p
            except OSError:
                continue
    return None


def _branch_urls(requests, date, seen_file):
    """main 에 없을 때: Claude 예약 작업이 올린 claude/... 브랜치에서 오늘 대본을 찾아.
    (예약 작업은 main 에 바로 못 올려서 자기 브랜치에 올려. 이미 확인한 옛 브랜치는 건너뜀)"""
    repo = getattr(config, "GITHUB_REPO", "canlove2255-create/canlove2255-create.github.io")
    prefix = getattr(config, "SCRIPT_BRANCH_PREFIX", "claude/")
    seen = set(seen_file.read_text(encoding="utf-8").split()) if seen_file.exists() else set()
    names = []
    for page in range(1, 11):
        r = requests.get(f"https://api.github.com/repos/{repo}/branches",
                         params={"per_page": 100, "page": page}, timeout=30)
        if r.status_code != 200:
            break
        batch = [b["name"] for b in r.json()]
        names += batch
        if len(batch) < 100:
            break
    fresh = [n for n in names if n.startswith(prefix) and n not in seen]
    return names, [(n, f"https://raw.githubusercontent.com/{repo}/{n}/scripts/{date}.json") for n in fresh]


def web_stories(wait_minutes=0, suffix=""):
    """인터넷(GitHub)에서 오늘 대본을 받아와. main 에 없으면 claude/... 브랜치에서 찾아.
    받은 파일은 scripts 폴더에도 저장. suffix="-pm" 이면 오후에 새로 쓴 대본."""
    import time
    import requests
    date = f"{datetime.now(TZ):%Y-%m-%d}{suffix}"
    local = BASE / "scripts" / f"{date}.json"
    if local.exists():                      # 직접 넣어둔 파일이 있으면 그걸 써
        return json.loads(local.read_text(encoding="utf-8-sig"))["stories"]
    url = config.SCRIPT_URL.format(date=date)
    seen_file = BASE / "scripts" / "seen_branches.txt"
    waited = 0
    while True:
        why = ""
        try:
            urls = [("main", url)]
            names = []
            try:
                names, more = _branch_urls(requests, date, seen_file)
                urls += more
            except Exception as e:
                why = f"브랜치 목록 못 받음: {e} / "
            for name, u in urls:
                r = requests.get(u, params={"t": int(time.time())}, timeout=30)
                if r.status_code == 200:
                    data = r.json()
                    if not data.get("stories"):
                        continue
                    local.parent.mkdir(exist_ok=True)
                    local.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                    # 오늘 대본을 찾았으면 지금 있는 브랜치는 다음부터 안 봐도 돼
                    old = set(seen_file.read_text(encoding="utf-8").split()) if seen_file.exists() else set()
                    seen_file.write_text("\n".join(sorted(old | set(names))), encoding="utf-8")
                    print(f"   오늘 대본 받음 ({name})")
                    return data["stories"]
            why += "아직 없음"
        except Exception as e:
            why += f"연결 문제: {e}"
        if waited >= wait_minutes:
            raise RuntimeError(f"오늘 대본을 못 받았어: {why}\n주소: {url} (+ claude/ 브랜치)")
        print(f"   오늘 대본을 기다리는 중... ({waited}분, {why})")
        time.sleep(300)
        waited += 5


def get_stories(wait_minutes=0):
    if config.SCRIPT_SOURCE == "web":
        return web_stories(wait_minutes)
    return drive_stories(wait_minutes)


def drive_stories(wait_minutes=0):
    """구글 드라이브 폴더에서 오늘 대본(YYYY-MM-DD.json)을 읽어."""
    import time
    d = find_drive_dir()
    if not d:
        raise RuntimeError("구글 드라이브의 news-shorts-scripts 폴더를 못 찾았어. 구글 드라이브 데스크톱 앱이 "
                           "켜져 있는지 확인하고, 그래도 안 되면 config.py 의 DRIVE_DIR 에 폴더 주소를 적어줘.")
    f = d / f"{datetime.now(TZ):%Y-%m-%d}.json"
    waited = 0
    while not f.exists():
        if waited >= wait_minutes:
            raise RuntimeError(f"오늘 대본이 아직 없어: {f}  (매일 아침 7시 전후에 생겨)")
        print(f"   오늘 대본을 기다리는 중... ({waited}분)")
        time.sleep(120)
        waited += 2
    time.sleep(3)  # 동기화 중일 수 있으니 잠깐
    return json.loads(f.read_text(encoding="utf-8-sig"))["stories"]


def review_html(stories, path):
    parts = ["<meta charset='utf-8'><title>오늘 뉴스 대본 확인</title>",
             "<style>body{font-family:sans-serif;max-width:760px;margin:30px auto;padding:0 16px;line-height:1.6}"
             ".c{border:1px solid #ccc;border-radius:12px;padding:16px 20px;margin:20px 0}"
             ".chk{background:#fff4d6;padding:8px 12px;border-radius:8px}</style>",
             "<h1>오늘 뉴스 대본 확인</h1><p>출처 링크를 눌러서 숫자·이름·날짜가 맞는지 확인해 줘.</p>"]
    for i, s in enumerate(stories, 1):
        parts.append(f"<div class='c'><h2>{i}. [{escape(s['category'])}] {escape(s['headline'])}</h2>")
        parts.append(f"<p><b>유튜브 제목:</b> {escape(s['title'])}</p><ol>")
        parts += [f"<li>{escape(l)}</li>" for l in s["lines"]]
        parts.append("</ol>")
        if s.get("numbers"):
            parts.append("<p><b>숫자:</b> " + ", ".join(
                escape(f"{n.get('label')} {n.get('value')} {n.get('change', '')}") for n in s["numbers"]) + "</p>")
        if s.get("sides"):
            parts.append("<p><b>입장:</b><br>" + "<br>".join(
                escape(f"{x.get('who')}: {x.get('says')}") for x in s["sides"]) + "</p>")
        if s.get("why"):
            parts.append(f"<p><b>왜 중요해?</b> {escape(s['why'])}</p>")
        parts.append("<p><b>출처</b><br>" + "<br>".join(
            f"<a href='{escape(x.get('url', ''))}' target='_blank'>{escape(x.get('outlet', ''))} ({escape(x.get('date', ''))})</a>"
            for x in s["sources"]) + "</p>")
        if s.get("check"):
            parts.append("<div class='chk'><b>꼭 확인:</b><br>" + "<br>".join(escape(c) for c in s["check"]) + "</div>")
        parts.append(f"<p style='color:#888'>{escape(s.get('as_of', ''))}</p></div>")
    path.write_text("\n".join(parts), encoding="utf-8")


def validate(s):
    probs = []
    good = [x for x in s.get("sources", []) if str(x.get("url", "")).startswith("http")]
    if len({x.get("outlet") for x in good}) < 2:
        probs.append("링크 있는 출처가 2곳 미만")
    if len(s.get("headline", "")) > 30 or len(s.get("title", "")) > 90:
        probs.append("제목이 너무 김")
    if not s.get("lines"):
        probs.append("대본이 비었음")
    if s["category"] == "증시":
        bad = [w for w in ("매수", "매도 추천", "사세요", "파세요", "목표가", "오를 것", "급등 예상")
               if any(w in l for l in s["lines"])]
        if bad:
            probs.append("투자 권유로 보일 수 있는 말: " + ", ".join(bad))
    return probs


SAMPLE = [{
    "category": "증시", "headline": "[샘플] 화면 미리보기",
    "title": "[샘플] 실제 뉴스가 아닌 화면 테스트용 대본",
    "lines": ["이 영상은 화면 테스트용 샘플입니다.",
              "실제로는 오늘 확인된 뉴스가 이 자리에 들어갑니다.",
              "증시 뉴스는 확인된 마감 수치만 카드로 보여줍니다.",
              "모든 영상에는 출처가 함께 들어갑니다."],
    "why": "샘플이라 실제 뉴스 내용은 없습니다.",
    "sides": [],
    "numbers": [{"label": "예시 지수", "value": "0,000.00", "change": "+0.0%"},
                {"label": "예시 환율", "value": "0,000.0원", "change": "-0.0원"}],
    "sources": [{"outlet": "예시 언론사 A", "url": "https://example.com", "date": "2026-12-10"},
                {"outlet": "예시 언론사 B", "url": "https://example.com", "date": "2026-12-10"}],
    "check": ["샘플"], "tags": ["샘플"], "as_of": "샘플 화면",
}]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()
    load_keys()
    if args.auto:
        return auto_run()

    import render
    import tts

    today = datetime.now(TZ)
    resume_file = None
    if args.resume:
        found = sorted(OUT.glob("*/scripts.json"))
        if not found:
            print("이어서 만들 대본이 없어. run_windows.bat 으로 새로 시작해 줘.")
            return
        resume_file = found[-1]
        day_dir = resume_file.parent
        print(f"이어서 만들기: {day_dir.name} 의 대본을 써.")
    else:
        day_dir = OUT / today.strftime("%Y-%m-%d_%H%M")
    day_dir.mkdir(parents=True, exist_ok=True)

    # 1) 대본
    if args.test:
        stories = SAMPLE
    elif resume_file:
        stories = json.loads(resume_file.read_text(encoding="utf-8"))["stories"]
    elif config.SCRIPT_SOURCE in ("drive", "web"):
        print("1) 오늘 대본을 가져오는 중...")
        stories = get_stories(0)
        print(f"   대본 {len(stories)}개")
    else:
        import writer
        print("1) Claude가 오늘 뉴스를 찾고 대본을 쓰는 중... (2~5분)")
        recent = [h["headline"] for h in load_history()]
        stories, usage = writer.write_stories(recent)
        print(f"   대본 {len(stories)}개 완성 (입력 {usage.input_tokens:,} / 출력 {usage.output_tokens:,} 토큰)")
    script_file = day_dir / "scripts.json"
    script_file.write_text(json.dumps({"stories": stories}, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2) 사람 확인
    review = day_dir / "review.html"
    review_html(stories, review)
    if not args.test:
        print(f"\n2) 대본 확인할 차례야. 브라우저에 대본이랑 출처 링크를 띄울게.")
        webbrowser.open(review.as_uri())
    approved = []
    for i, s in enumerate(stories, 1):
        probs = validate(s)
        print(f"\n[{i}] [{s['category']}] {s['headline']}\n    제목: {s['title']}")
        for l in s["lines"]:
            print(f"    - {l}")
        for p in probs:
            print(f"    !! {p}")
        if args.test:
            approved.append(s)
            continue
        while True:
            a = ask("    이 대본으로 만들까? (y=만들기 / n=버리기 / e=직접 고치기): ", ["y", "n", "e"])
            if a == "e":
                print(f"    메모장에서 scripts.json 을 고치고 저장한 다음 엔터를 눌러줘.")
                open_file(script_file)
                input()
                s.clear()
                s.update(json.loads(script_file.read_text(encoding="utf-8"))["stories"][i - 1])
                probs = validate(s)
                for p in probs:
                    print(f"    !! {p}")
                continue
            if a == "y" and probs:
                if ask("    위 경고가 있어. 그래도 만들까? (y/n): ", ["y", "n"]) != "y":
                    a = "n"
            break
        if a == "y":
            approved.append(s)
    if not approved:
        print("\n고른 대본이 없어서 끝낼게.")
        return

    # 3) 영상
    print(f"\n3) 영상 {len(approved)}개 만드는 중...")
    speak = tts.fake_speak if args.test else tts.speak
    made = []
    for i, s in enumerate(approved, 1):
        mp4 = day_dir / f"{i:02d}-{s['category']}.mp4"
        if mp4.exists() and mp4.stat().st_size > 100_000:
            print(f"   {mp4.name} 은 이미 있어서 건너뜀")
            made.append((s, mp4))
            continue
        print(f"   [{i}/{len(approved)}] {s['headline']}: 음성 만드는 중...")
        dur = render.render(s, mp4, speak)
        print(f"   {mp4.name} 완성 ({dur:.0f}초)")
        made.append((s, mp4))

    if args.test or args.no_upload:
        print(f"\n여기까지! 영상 폴더: {day_dir}")
        open_file(day_dir)
        return

    # 4) 최종 확인 + 업로드
    import uploader
    print("\n4) 영상 폴더를 열게. 한 번씩 보고 발음이나 숫자가 이상하지 않은지 확인해 줘.")
    open_file(day_dir)
    youtube = None
    taken = taken_slots()
    from googleapiclient.errors import HttpError
    for s, mp4 in made:
        row = {"date": today.strftime("%Y-%m-%d"), "category": s["category"], "headline": s["headline"],
               "title": s["title"], "file": str(mp4.relative_to(BASE)), "status": "", "publish_at": "", "video_id": ""}
        if ask(f"\n   '{s['title']}' 올릴까? (y/n): ", ["y", "n"]) != "y":
            row["status"] = "skipped"
            add_history(row)
            continue
        when = None
        if config.PUBLISH_MODE == "slots":
            when = uploader.next_slot(taken)
            if when:
                taken.add(when)
        youtube = youtube or uploader.get_youtube()
        try:
            vid, ch = uploader.upload(youtube, mp4, s, when)
        except HttpError as e:
            msg = str(e)
            if "quota" in msg.lower() or "uploadLimitExceeded" in msg:
                print("   오늘 업로드 한도에 걸렸어. 내일 다시 해줘.")
            else:
                print(f"   업로드 실패: {msg[:300]}")
            row["status"] = "failed"
            add_history(row)
            break
        row.update(status="uploaded", video_id=vid,
                   publish_at=when.strftime("%Y-%m-%d %H:%M") if when else today.strftime("%Y-%m-%d %H:%M"))
        add_history(row)
        print(f"   완료! [{ch} 채널] https://youtube.com/shorts/{vid}  "
              + (f"(공개 예약 {when:%m/%d %H:%M})" if when else "(바로 공개)"))
    print("\n오늘 끝! 수고했어.")


def log(msg):
    line = f"[{datetime.now(TZ):%Y-%m-%d %H:%M}] {msg}"
    print(line)
    with open(BASE / "auto_log.txt", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def taken_slots():
    """오늘 실행에서 이미 쓴 공개 시간."""
    taken = set()
    today = datetime.now(TZ).strftime("%Y-%m-%d")
    for h in load_history():
        if h.get("publish_at") and h.get("date") == today:
            try:
                taken.add(datetime.strptime(h["publish_at"], "%Y-%m-%d %H:%M").replace(tzinfo=TZ))
            except ValueError:
                pass
    return taken


RETRY_UNTIL_HOUR = 21          # 대본이 늦으면 이 시각 전까지 1시간마다 다시 시도


def schedule_retry():
    """대본이 아직 없을 때: 1시간 뒤 다시 실행되게 해 둠. 다시 할 수 있으면 True.
    selfheal 로 돌 때는 selfheal 이 매시간 점검에서 다시 돌려 주고, 아니면 윈도우 작업 하나를 잠깐 만들어."""
    nxt = datetime.now(TZ) + timedelta(minutes=60)
    if nxt.hour >= RETRY_UNTIL_HOUR or nxt.date() != datetime.now(TZ).date():
        log("대본이 오늘 늦게까지 안 와서 오늘은 포기")
        return False
    print("[RETRY_LATER] 오늘 대본이 아직 없음", flush=True)
    if os.environ.get("SELFHEAL_APP"):
        log(f"대본이 아직 없어서 1시간 뒤({nxt:%H:%M}) 쯤 다시 시도 (selfheal)")
        return True
    if not sys.platform.startswith("win"):
        return False
    bat = BASE / "run_auto_windows.bat"
    if not bat.exists():
        return False
    r = subprocess.run(["schtasks", "/Create", "/F", "/SC", "ONCE", "/SD", nxt.strftime("%Y/%m/%d"),
                        "/ST", nxt.strftime("%H:%M"), "/TN", "NewsShortsRetry", "/TR", f'"{bat}"'],
                       capture_output=True)
    if r.returncode != 0:
        # 날짜 형식이 다른 윈도우도 있어서 /SD 없이 한 번 더
        r = subprocess.run(["schtasks", "/Create", "/F", "/SC", "ONCE", "/ST", nxt.strftime("%H:%M"),
                            "/TN", "NewsShortsRetry", "/TR", f'"{bat}"'], capture_output=True)
    ok = r.returncode == 0
    log(f"대본이 아직 없어서 {nxt:%H:%M} 에 다시 시도하게 예약" + ("" if ok else " 실패"))
    return ok


def login_youtube(uploader):
    """로그인 확인. 만료됐으면 알림 띄우고 브라우저 로그인을 30분 기다려 줌."""
    try:
        return uploader.get_youtube(interactive=False)
    except RuntimeError:
        log("로그인 만료 → 알림 띄우고 30분 동안 로그인 기다림")
        import threading
        threading.Thread(target=uploader.notify, daemon=True, args=(
            "유튜브 로그인이 만료됐어. 브라우저 창에서 뉴스 채널로 다시 로그인해 줘 (30분 안에).",)).start()
        return uploader.get_youtube(interactive=True, wait_seconds=1800)


def uploaded_today():
    """오늘 이미 올린 뉴스 제목들 (다시 실행돼도 또 안 올리게)."""
    day = f"{datetime.now(TZ):%Y-%m-%d}"
    return {h.get("headline") for h in load_history()
            if h.get("date") == day and h.get("status") in ("scheduled", "held")}


def make_and_upload(s, mp4, youtube, taken, slot=None):
    """영상 하나 만들어 올리기. 결과: "ok" / "failed"(이 영상만 실패) / "stop"(업로드 자체가 막힘).
    slot 을 주면 그 시간에, 이미 지났으면 다음 빈 시간에 공개."""
    import render
    import tts
    import uploader
    from googleapiclient.errors import HttpError
    probs = validate(s)
    hold = bool(probs) or config.AUTO_REVIEW == "manual"
    row = {"date": datetime.now(TZ).strftime("%Y-%m-%d"), "category": s["category"], "headline": s["headline"],
           "title": s["title"], "file": "", "status": "", "publish_at": "", "video_id": ""}
    try:
        render.render(s, mp4, tts.speak)
        row["file"] = str(mp4.relative_to(BASE))
        when = None
        if not hold:                                         # None = 바로 공개
            t = slot_time(slot) if slot else None
            ok = t and t > datetime.now(TZ) + timedelta(minutes=20) and t not in taken
            when = t if ok else uploader.next_slot(taken)
        if when:
            taken.add(when)
        vid, ch = uploader.upload(youtube, mp4, s, when, hold=hold)
    except HttpError as e:
        log(f"업로드 실패 ({s['headline']}): {str(e)[:200]}")
        row["status"] = "failed"
        add_history(row)
        return "stop"
    except Exception as e:
        log(f"실패 ({s['headline']}): {e}")
        row["status"] = "failed"
        add_history(row)
        return "failed"
    row.update(video_id=vid, status="held" if hold else "scheduled",
               publish_at="" if hold else (when or datetime.now(TZ)).strftime("%Y-%m-%d %H:%M"))
    add_history(row)
    why = (" / 이유: " + ", ".join(probs)) if probs else ""
    state = "비공개 보관" if hold else (f"{when:%H:%M} 공개 예약" if when else "바로 공개")
    log(f"[{ch} 채널] {state}: {s['title']} "
        f"https://youtube.com/shorts/{vid}{why}")
    return "ok"


# ---------------------------------------------------------------- 저녁 영상은 오후 최신 뉴스로
# 아침엔 첫 영상만 올리고 저녁 것(18시·21시)은 아침 대본을 '예비'로 pending_pm.json 에 남겨 둠.
# selfheal 매시간 점검이 다시 실행하면 오후 대본(scripts/날짜-pm.json)으로 만들고,
# 공개 100분 전까지 오후 대본이 없으면 예비로 만들어 올림 → 어느 쪽이든 하루 3개.
PENDING = BASE / "pending_pm.json"
PM_DEADLINE_MINUTES = 100


def slot_time(slot):
    hh, mm = map(int, slot.split(":"))
    return datetime.now(TZ).replace(hour=hh, minute=mm, second=0, microsecond=0)


def load_pending():
    """오늘 저녁 몫. 없으면 None."""
    try:
        d = json.loads(PENDING.read_text(encoding="utf-8"))
        return d if d.get("date") == f"{datetime.now(TZ):%Y-%m-%d}" else None
    except (OSError, ValueError):
        return None


def save_pending(d):
    tmp = PENDING.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, PENDING)


def can_hold_evening():
    """저녁 몫을 미뤄도 되는지. 어제 오후에 PC 가 켜져 있었을 때만(selfheal 이 알려 줌), 아니면 아침에 다 올림."""
    return (os.environ.get("SELFHEAL_PM") == "1" and getattr(config, "EVENING_UPDATE", True)
            and config.SCRIPT_SOURCE == "web" and config.PUBLISH_MODE == "slots"
            and len(config.SLOTS) >= 2 and datetime.now(TZ) < slot_time(config.SLOTS[0]))


def evening_run(pending):
    """저녁 몫 만들기 (오후 대본 우선, 없으면 예비)."""
    todo = [e for e in pending["slots"] if not e.get("done")]
    if not todo:
        log("오늘 영상은 이미 다 올렸어")
        return
    try:
        fresh = web_stories(0, suffix="-pm")
    except Exception:
        fresh = []
    if fresh:
        # 오후 대본은 순서대로 저녁 시간에 하나씩
        for e, s in zip(pending["slots"], fresh):
            e["fresh"] = s
    now = datetime.now(TZ)
    due = [e for e in todo if e.get("fresh")
           or now >= slot_time(e["slot"]) - timedelta(minutes=PM_DEADLINE_MINUTES)]
    if not due:
        log("오후 최신 대본을 아직 기다리는 중")
        return
    import uploader
    log(f"저녁 영상 {len(due)}개 만들기 ({'오후 최신 대본' if fresh else '아침에 써 둔 예비 대본'})")
    youtube = login_youtube(uploader)
    day_dir = OUT / f"{now:%Y-%m-%d_%H%M}-pm"
    day_dir.mkdir(parents=True, exist_ok=True)
    taken = taken_slots()
    for n, e in enumerate(due, 1):
        done = uploaded_today()
        cands = [s for s in (e.get("fresh"), e.get("backup")) if s and s.get("headline") not in done]
        cands.sort(key=lambda s: bool(validate(s)))          # 검사에 걸린 대본은 뒤로
        result = "failed"
        for k, s in enumerate(cands):
            result = make_and_upload(s, day_dir / f"{n:02d}{'ab'[k]}-{s['category']}.mp4", youtube, taken, e["slot"])
            if result != "failed":
                break
        e["tries"] = e.get("tries", 0) + 1
        e["done"] = result == "ok" or not cands or e["tries"] >= 2
        save_pending(pending)
        if result == "stop":
            break
    log("저녁 영상 끝")


def auto_run():
    """예약 실행용: 질문 없이 대본 → 영상 → 업로드."""
    import uploader

    today = datetime.now(TZ)
    pending = load_pending()
    if pending:                              # 아침 몫은 끝났고 저녁 몫만 남은 날
        return evening_run(pending)
    day_dir = OUT / today.strftime("%Y-%m-%d_%H%M")
    day_dir.mkdir(parents=True, exist_ok=True)
    log("자동 실행 시작")
    try:
        youtube = login_youtube(uploader)    # 로그인부터 확인
        if config.SCRIPT_SOURCE in ("drive", "web"):
            wait = int(os.environ.get("NEWS_WAIT_MINUTES", config.DRIVE_WAIT_MINUTES))
            stories = get_stories(wait)
        else:
            import writer
            stories, usage = writer.write_stories([h["headline"] for h in load_history()])
    except Exception as e:
        log(f"멈춤: {e}")
        if "대본" in str(e) and schedule_retry():
            return                       # 대본이 늦는 것뿐 → 알림 없이 나중에 다시
        uploader.notify(f"오늘 뉴스 쇼츠 자동 실행이 멈췄어: {e}")
        return
    # 같은 날 다시 실행돼도 이미 올린 뉴스는 다시 안 올림
    done = uploaded_today()
    if done:
        before = len(stories)
        stories = [s for s in stories if s.get("headline") not in done]
        if before != len(stories):
            log(f"오늘 이미 올린 {before - len(stories)}개는 건너뜀")
        if not stories:
            log("오늘 대본은 이미 다 올렸어")
            return
    (day_dir / "scripts.json").write_text(json.dumps({"stories": stories}, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    review_html(stories, day_dir / "review.html")
    log(f"대본 {len(stories)}개 ({config.SCRIPT_SOURCE})")
    if not done and len(stories) > 1 and can_hold_evening():
        later = stories[1:]
        save_pending({"date": today.strftime("%Y-%m-%d"),
                      "slots": [{"slot": t, "backup": later[i] if i < len(later) else None}
                                for i, t in enumerate(config.SLOTS[1:3])]})
        stories = stories[:1]
        log("저녁 영상은 오후 최신 뉴스로 만들게 남겨 둠")
    taken = taken_slots()
    for i, s in enumerate(stories, 1):
        if make_and_upload(s, day_dir / f"{i:02d}-{s['category']}.mp4", youtube, taken) == "stop":
            break
    log("자동 실행 끝")
    age = uploader.login_age_days()
    if age is not None and age >= 5.5:
        uploader.notify("유튜브 로그인이 곧 만료돼 (7일 제한). 오늘 relogin 파일을 더블클릭해서 다시 로그인해 줘.")


class _Tee:
    def __init__(self, stream, path):
        self.stream, self.f = stream, open(path, "a", encoding="utf-8")

    def write(self, x):
        try:
            self.stream.write(x)
        except Exception:
            pass
        self.f.write(x)
        self.f.flush()
        return len(x)

    def flush(self):
        try:
            self.stream.flush()
        except Exception:
            pass


def wait_enter():
    """창이 바로 닫히지 않게. 미리 눌러둔 키는 버리고 기다려."""
    try:
        import msvcrt
        while msvcrt.kbhit():
            msvcrt.getwch()
    except ImportError:
        pass
    try:
        input("\n엔터를 누르면 창이 닫혀요...")
    except EOFError:
        pass


def run():
    import faulthandler
    import traceback
    auto = "--auto" in sys.argv
    log_path = BASE / "run_log.txt"
    sys.stdout = _Tee(sys.stdout, log_path)
    print(f"\n===== {datetime.now(TZ):%Y-%m-%d %H:%M:%S} 실행 {' '.join(sys.argv[1:])} (Python {sys.version.split()[0]}) =====")
    crash = open(BASE / "crash_log.txt", "a", encoding="utf-8")
    faulthandler.enable(crash)          # 파이썬 자체가 죽어도 흔적을 남김
    try:
        main()
    except KeyboardInterrupt:
        print("\n중간에 멈췄어.")
    except Exception:
        err = traceback.format_exc()
        (BASE / "error_log.txt").write_text(
            f"{datetime.now(TZ):%Y-%m-%d %H:%M:%S}\n{err}", encoding="utf-8")
        print("\n!! 에러가 났어. error_log.txt 에 저장했어. 이 파일을 Claude한테 보내줘.\n")
        print(err)
        if not auto:
            open_file(BASE / "error_log.txt")
    if not auto:
        wait_enter()


if __name__ == "__main__":
    run()
