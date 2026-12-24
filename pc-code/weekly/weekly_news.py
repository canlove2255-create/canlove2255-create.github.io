# -*- coding: utf-8 -*-
"""
이번 주 정치 정리 (가로 롱폼 5~8분) 만들기 + 유튜브 예약 업로드. 일주일에 한 번 (일요일) 실행.

  1) 일요일 아침 Claude 예약 작업이 한 주 쇼츠 대본 + 그 뒤 소식을 웹 검색으로 확인해서
     주간 대본(scripts/weekly/날짜.json)을 GitHub에 올려 (무료, 성장 메모·자동학습 반영)
  2) 이 프로그램이 그 대본을 받아서 → AI 음성 + 사진·인물·차트로 가로 영상 + 썸네일
  3) 챕터(타임스탬프)·출처가 들어간 설명란으로 뉴스 채널에 예약 업로드 (기본 일요일 19:00)

사용법 (뉴스 쇼츠 폴더에서):
  python weekly_news.py --test       샘플 대본으로 영상만 만들어 보기 (키 없어도 됨, 업로드 안 함)
  python weekly_news.py --no-upload  진짜 대본으로 영상까지만
  python weekly_news.py --auto       자동 실행 (작업 스케줄러용)
  python weekly_news.py --file 경로   직접 고른 주간 대본 파일로
"""
import sys
if sys.version_info < (3, 10):
    print("파이썬 3.10 이상이 필요해. python.org 에서 최신 파이썬을 설치해 줘.")
    sys.exit(1)

import argparse
import csv
import json
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import config

# 옛날 config.py 에 없는 설정은 여기 기본값으로 채워 (네 config.py 에 있는 값은 그대로 둠)
CONFIG_DEFAULTS = {
    "CHANNEL_NAME": "오늘의 1분 뉴스",
    "TIMEZONE": "Asia/Seoul",
    "TTS_VOICE": "ko-KR-Neural2-C",
    "TTS_SPEED": 1.12,
    "ANCHORS": {"seoha": {"name": "서하", "voice": "ko-KR-Neural2-A"},
                "jion": {"name": "지온", "voice": "ko-KR-Neural2-C"}},
    "ANCHOR_BY_CATEGORY": {"정치": "seoha", "화제": "seoha", "증시": "jion"},
    "CATEGORY_ID": "25",
    "LANGUAGE": "ko",
    "AI_DISCLOSURE": True,
    "AUTO_REVIEW": "none",
    "PUBLISH_MODE": "slots",
    "SLOTS": ["12:00", "18:00", "21:00"],
    "SCRIPT_SOURCE": "web",
    "SCRIPT_URL": "https://raw.githubusercontent.com/canlove2255-create/canlove2255-create.github.io/main/scripts/{date}.json",
    "GITHUB_REPO": "canlove2255-create/canlove2255-create.github.io",
    "SCRIPT_BRANCH_PREFIX": "claude/",
    "DRIVE_DIR": "",
    "DRIVE_WAIT_MINUTES": 90,
    "TOPICS": [("정치", 3)],
    "CLAUDE_MODEL": "claude-opus-5-5",
    "CLAUDE_EFFORT": "high",
    "MAX_WEB_SEARCHES": 12,
    "USE_PHOTOS": True,
    "BGM_STYLE": "upbeat",
    "TAG_LIMIT": 480,
    "TAGS_COMMON": ["뉴스", "오늘뉴스", "뉴스요약", "1분뉴스", "속보", "시사", "이슈"],
    "TAGS_BY_CATEGORY": {"정치": ["정치뉴스", "국회", "대통령", "여야", "더불어민주당", "국민의힘", "헌법재판소", "대법원"],
                         "화제": ["사회뉴스", "사회", "화제"],
                         "증시": ["경제뉴스", "증시", "코스피", "코스닥", "환율"]},
}
for _k, _v in CONFIG_DEFAULTS.items():
    if not hasattr(config, _k):
        setattr(config, _k, _v)

BASE = Path(__file__).resolve().parent
OUT = BASE / "output_weekly"
HISTORY = BASE / "weekly_history.csv"
HIST_FIELDS = ["date", "title", "file", "minutes", "status", "publish_at", "video_id", "experiment"]
TZ = ZoneInfo(getattr(config, "TIMEZONE", "Asia/Seoul"))

# 설정 (config.py 에 같은 이름을 적으면 그게 우선)
PUBLISH_TIME = getattr(config, "WEEKLY_PUBLISH_TIME", "19:00")      # 일요일 공개 시간 (대본이 정하면 그걸 따름)
WAIT_MINUTES = getattr(config, "WEEKLY_WAIT_MINUTES", 150)          # 대본 기다리는 최대 시간
REPO = getattr(config, "GITHUB_REPO", "canlove2255-create/canlove2255-create.github.io")
PREFIX = getattr(config, "SCRIPT_BRANCH_PREFIX", "claude/")


def load_keys():
    """keys.txt (쇼츠랑 같은 파일)의 키를 읽어. 이름=값 줄만."""
    import os
    for name in ("keys.txt", "keys.txt.txt"):
        f = BASE / name
        if not f.exists():
            continue
        for enc in ("utf-8-sig", "cp949"):
            try:
                text = f.read_text(encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            continue
        for line in text.splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                if v.strip().strip('"').strip("'"):
                    os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    if not os.environ.get("GOOGLE_TTS_API_KEY"):
        print("   (keys.txt 에서 GOOGLE_TTS_API_KEY 를 못 찾았어. 찾은 파일: "
              + ", ".join(p.name for p in BASE.glob("keys*")) + ")")


def _notify(msg):
    try:
        import uploader
        if hasattr(uploader, "notify"):
            return uploader.notify(msg)
    except Exception:
        pass
    print(msg)


def log(msg):
    line = f"[{datetime.now(TZ):%Y-%m-%d %H:%M}] {msg}"
    print(line)
    with open(BASE / "weekly_log.txt", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def _history():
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


def this_sunday():
    now = datetime.now(TZ)
    return (now + timedelta(days=(6 - now.weekday()) % 7)).date() if now.weekday() == 6 else \
        (now - timedelta(days=now.weekday() + 1)).date()


# ───────── 대본 받기 ─────────
def fetch_weekly(date, wait_minutes=0):
    """GitHub main → claude/ 브랜치 순서로 scripts/weekly/날짜.json 을 찾아."""
    import requests
    local = BASE / "scripts" / "weekly" / f"{date}.json"
    if local.exists():
        return json.loads(local.read_text(encoding="utf-8-sig"))
    path = f"scripts/weekly/{date}.json"
    waited = 0
    while True:
        why = ""
        try:
            urls = [("main", f"https://raw.githubusercontent.com/{REPO}/main/{path}")]
            try:
                names = []
                for page in range(1, 11):
                    r = requests.get(f"https://api.github.com/repos/{REPO}/branches",
                                     params={"per_page": 100, "page": page}, timeout=30)
                    if r.status_code != 200:
                        break
                    batch = [b["name"] for b in r.json()]
                    names += batch
                    if len(batch) < 100:
                        break
                # 최근 브랜치가 뒤쪽일 때가 많아서 거꾸로
                urls += [(n, f"https://raw.githubusercontent.com/{REPO}/{n}/{path}")
                         for n in reversed(names) if n.startswith(PREFIX)]
            except Exception as e:
                why = f"브랜치 목록 못 받음: {e} / "
            for name, u in urls:
                r = requests.get(u, params={"t": int(time.time())}, timeout=30)
                if r.status_code == 200:
                    data = r.json()
                    if data.get("chapters"):
                        local.parent.mkdir(parents=True, exist_ok=True)
                        local.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                        print(f"   주간 대본 받음 ({name})")
                        return data
            why += "아직 없음"
        except Exception as e:
            why += f"연결 문제: {e}"
        if waited >= wait_minutes:
            raise RuntimeError(f"주간 대본을 못 받았어: {why} ({path})")
        print(f"   주간 대본 기다리는 중... ({waited}분, {why})")
        time.sleep(300)
        waited += 5


# ───────── 검사 ─────────
def validate(wk):
    probs = []
    chs = wk.get("chapters") or []
    if not 3 <= len(chs) <= 8:
        probs.append(f"챕터 수가 이상함 ({len(chs)}개)")
    if not wk.get("title") or len(wk["title"]) > 90:
        probs.append("제목이 없거나 너무 김")
    for i, ch in enumerate(chs, 1):
        good = [x for x in ch.get("sources", []) if str(x.get("url", "")).startswith("http")]
        if len({x.get("outlet") for x in good}) < 2:
            probs.append(f"{i}장 '{ch.get('headline', '')}': 링크 있는 출처 2곳 미만")
        if len(ch.get("lines") or []) < 3:
            probs.append(f"{i}장: 문장이 너무 적음")
        if ch.get("category") == "증시":
            bad = [w for w in ("매수", "매도 추천", "사세요", "파세요", "목표가", "오를 것", "급등 예상")
                   if any(w in l.replace("순매수", "").replace("순매도", "") for l in ch["lines"])]
            if bad:
                probs.append(f"{i}장: 투자 권유로 보일 말 " + ", ".join(bad))
    chars = sum(len(l) for ch in chs for l in ch.get("lines", []))
    if chars < 900:
        probs.append(f"대본이 너무 짧음 ({chars}자)")
    return probs


# ───────── 설명란 ─────────
def ts(sec):
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def description(wk):
    out = (wk.get("description_lead") or wk.get("intro", [""])[0]).strip()
    times = wk.get("_chapter_times") or []
    if len(times) >= 3:
        out += "\n\n" + "\n".join(f"{ts(t)} {name}" for t, name in times)
    out += f"\n\n({wk.get('as_of', '')} 보도 기준 정리)"
    for i, ch in enumerate(wk["chapters"], 1):
        out += f"\n\n[{i}] {ch['headline']} 출처"
        for s in ch.get("sources", [])[:4]:
            out += f"\n- {s.get('outlet', '')}: {s.get('url', '')}"
    credits = []
    for ch in wk["chapters"]:
        credits += [p["credit"] for p in ch.get("_people", []) if p.get("credit")]
        for ph in ch.get("_photos") or []:
            line = (ph or {}).get("credit_ko", "") + (f" ({ph['page']})" if (ph or {}).get("page") else "")
            if line.strip():
                credits.append(line)
        if (ch.get("_chart") or {}).get("credit"):
            credits.append(ch["_chart"]["credit"])
    credits = list(dict.fromkeys(credits))
    tail = "\n\n※ 배경 사진은 이해를 돕기 위한 자료사진으로, 해당 뉴스의 실제 현장 사진이 아닙니다." \
           "\n※ 기사 내용을 요약한 영상입니다. 앵커 서하·지온은 AI로 만든 가상 인물이고, 목소리도 AI 음성입니다."
    if any(ch.get("category") == "증시" for ch in wk["chapters"]):
        tail += "\n※ 투자 권유가 아닌 정보 전달 목적입니다."
    tags = ["#뉴스", "#주간뉴스", "#정치"] + ["#" + t.replace(" ", "").lstrip("#") for t in wk.get("tags", [])[:5]]
    tail += "\n\n" + " ".join(dict.fromkeys(tags))
    room = 4900 - len(out) - len(tail)
    cred = ""
    for c in credits:
        if len(cred) + len(c) + 1 > room - 20:
            cred += "\n(사진 출처 일부 생략: 위키미디어 공용 자유 라이선스)"
            break
        cred += "\n" + c
    return (out + ("\n" + cred if cred else "") + tail)[:4990]


def build_tags(wk):
    import uploader
    tags = list(wk.get("tags", []))
    for ch in wk["chapters"]:
        tags += ch.get("tags", [])[:3]
    tags = ["주간뉴스", "이번주뉴스", "뉴스정리"] + tags
    if hasattr(uploader, "build_tags"):
        return uploader.build_tags({"category": "정치", "tags": tags})
    out, used = [], 0
    for t in dict.fromkeys(t.lstrip("#").replace(",", "").strip() for t in tags + ["뉴스", "정치", "정치뉴스"]):
        if t and used + len(t) + 3 <= 480:
            out.append(t)
            used += len(t) + 3
    return out


def publish_time(wk):
    """대본이 정한 공개 시간(자동학습) → 없으면 설정값. 오늘 이미 지났으면 바로 공개(None)."""
    t = str(wk.get("publish_time") or PUBLISH_TIME)
    try:
        hh, mm = map(int, t.split(":"))
    except ValueError:
        hh, mm = map(int, PUBLISH_TIME.split(":"))
    now = datetime.now(TZ)
    when = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return when if when > now + timedelta(minutes=30) else None


def upload(youtube, mp4, wk, when, hold, thumb):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    status = {"selfDeclaredMadeForKids": False, "containsSyntheticMedia": bool(getattr(config, "AI_DISCLOSURE", True)),
              "embeddable": True, "license": "youtube"}
    if hold:
        status["privacyStatus"] = "private"
    elif when:
        status["privacyStatus"] = "private"
        status["publishAt"] = when.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    else:
        status["privacyStatus"] = "public"
    body = {"snippet": {"title": wk["title"].replace("<", "").replace(">", "")[:95],
                        "description": description(wk), "tags": build_tags(wk),
                        "categoryId": getattr(config, "CATEGORY_ID", "25"), "defaultLanguage": "ko",
                        "defaultAudioLanguage": "ko"},
            "status": status}
    media = MediaFileUpload(str(mp4), chunksize=8 * 1024 * 1024, resumable=True)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp, tries = None, 0
    while resp is None:
        try:
            st, resp = req.next_chunk()
            if st:
                print(f"   업로드 중... {int(st.progress() * 100)}%")
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and tries < 6:
                tries += 1
                time.sleep(2 ** tries)
                continue
            raise
        except (ConnectionError, TimeoutError, OSError):
            if tries < 6:
                tries += 1
                time.sleep(2 ** tries)
                continue
            raise
    vid = resp["id"]
    if thumb and Path(thumb).exists():
        try:
            youtube.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
            log("썸네일 넣음")
        except Exception as e:
            log(f"썸네일은 못 넣음 (채널 전화번호 인증이 안 돼 있으면 그래: youtube.com/verify): {str(e)[:150]}")
    return vid, resp.get("snippet", {}).get("channelTitle", "?")


# ───────── 실행 ─────────
def run(args):
    import uploader
    import weekly_render as WR
    import tts

    date = this_sunday() if not args.date else datetime.strptime(args.date, "%Y-%m-%d").date()
    work = OUT / f"{date}"
    work.mkdir(parents=True, exist_ok=True)
    log(f"주간 정리 시작 ({date})")

    youtube = None
    if not (args.test or args.no_upload):
        try:
            youtube = uploader.get_youtube(interactive=not args.auto)
        except RuntimeError:
            if not args.auto:
                raise
            log("로그인 만료 → 알림 띄우고 30분 동안 로그인 기다림")
            import threading
            threading.Thread(target=_notify, daemon=True, args=(
                "유튜브 로그인이 만료됐어. 브라우저 창에서 뉴스 채널로 다시 로그인해 줘 (30분 안에).",)).start()
            youtube = uploader.get_youtube(interactive=True, wait_seconds=1800)

    if args.test:
        wk = json.loads((BASE / "weekly_sample.json").read_text(encoding="utf-8"))
    elif args.file:
        wk = json.loads(Path(args.file).read_text(encoding="utf-8-sig"))
    else:
        wk = fetch_weekly(date, WAIT_MINUTES if args.auto else 0)
    (work / "weekly_script.json").write_text(json.dumps(wk, ensure_ascii=False, indent=2), encoding="utf-8")
    probs = [] if args.test else validate(wk)
    for p in probs:
        log(f"경고: {p}")

    mp4 = work / "weekly.mp4"
    speak = tts.fake_speak if args.test else tts.speak
    log(f"영상 만드는 중: {wk['title']} (챕터 {len(wk['chapters'])}개, 15~30분 걸릴 수 있어)")
    total = WR.render(wk, mp4, speak)
    thumb = WR.thumbnail(wk, work / "thumbnail.jpg")
    (work / "description.txt").write_text(description(wk), encoding="utf-8")
    log(f"영상 완성 {total / 60:.1f}분 → {mp4}")
    if total < 240:
        probs.append(f"영상이 너무 짧음 ({total / 60:.1f}분)")
    if args.test or args.no_upload:
        print(f"\n여기까지! 폴더: {work}")
        try:
            import os
            os.startfile(str(work))
        except Exception:
            pass
        return

    first = not any(r.get("status") in ("scheduled", "public", "held") for r in _history())
    if first and getattr(config, "WEEKLY_FIRST_PRIVATE", True):
        probs.append("첫 주간 영상이라 한 번 보고 공개해 줘 (다음 주부터는 자동 공개)")
    hold = bool(probs)
    when = None if hold else publish_time(wk)
    row = {"date": str(date), "title": wk["title"], "file": str(mp4.relative_to(BASE)),
           "minutes": f"{total / 60:.1f}", "status": "", "publish_at": "", "video_id": "",
           "experiment": wk.get("experiment", "")}
    try:
        vid, chname = upload(youtube, mp4, wk, when, hold, thumb)
    except Exception as e:
        row["status"] = "failed"
        add_history(row)
        log(f"업로드 실패: {str(e)[:300]}")
        _notify(f"주간 정리 영상 업로드 실패: {str(e)[:150]}")
        return
    row.update(video_id=vid, status="held" if hold else "scheduled",
               publish_at="" if hold else (when or datetime.now(TZ)).strftime("%Y-%m-%d %H:%M"))
    add_history(row)
    state = "비공개 보관 (이유: " + ", ".join(probs) + ")" if hold else \
        (f"{when:%m/%d %H:%M} 공개 예약" if when else "바로 공개")
    log(f"[{chname} 채널] {state}: {wk['title']} https://youtu.be/{vid}")
    if hold:
        _notify("주간 정리 영상을 비공개로 올렸어. 스튜디오에서 보고 괜찮으면 공개해 줘.\n"
                        + ", ".join(probs)[:200])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--file")
    ap.add_argument("--date", help="YYYY-MM-DD (기본: 이번 일요일)")
    args = ap.parse_args()
    load_keys()
    import traceback
    try:
        run(args)
    except Exception as e:
        err = traceback.format_exc()
        (BASE / "weekly_error_log.txt").write_text(f"{datetime.now(TZ):%Y-%m-%d %H:%M:%S}\n{err}", encoding="utf-8")
        log(f"멈춤: {e} (weekly_error_log.txt 를 Claude한테 보내줘)")
        if args.auto:
            try:
                import uploader
                _notify(f"주간 정리 영상 자동 실행이 멈췄어: {str(e)[:150]}")
            except Exception:
                pass
        else:
            print(err)
    if not args.auto:
        try:
            input("\n엔터를 누르면 창이 닫혀요...")
        except EOFError:
            pass


if __name__ == "__main__":
    main()
