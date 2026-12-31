# -*- coding: utf-8 -*-
"""
Korea Travel Hacks - 영어 꿀팁 쇼츠 자동 제작 + 예약 업로드

하는 일 (하루 한 번 자동 실행):
  1. GitHub 에서 Claude 가 써 둔 대본(travel-scripts/YYYY-MM-DD.json)을 받는다.
     (오늘~3일 뒤 날짜 중 아직 안 올린 것)
  2. Kokoro AI 음성(영어) + 그 관광지 실사 사진으로 쇼츠를 만든다 (render_spots.py).
  3. Korea Travel Hacks 채널에 '비공개 + 예약 공개'로 올린다 (대본에 적힌 09:00 / 22:00).

사용법 (upload_shorts.py 와 같은 폴더에서):
  python travel_auto.py --test 2026-12-21   # 그 날짜 영상만 만들어 보기 (업로드 안 함)
  python travel_auto.py                     # 받을 수 있는 대본을 전부 만들고 예약 업로드
  python travel_auto.py --auto              # 작업 스케줄러용 (질문 없이, 로그는 travel_auto_log.txt)
"""
import argparse
import csv
import json
import re
import shutil
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

# ───────── 설정 ─────────
TZ = ZoneInfo("Asia/Seoul")
GITHUB_REPO = "canlove2255-create/canlove2255-create.github.io"
SCRIPT_DIR = "travel-scripts"          # 저장소 안 대본 폴더
LOOKAHEAD_DAYS = 3                     # 오늘부터 며칠 뒤 대본까지 미리 올릴지
VOICE = "af_heart"                     # Kokoro 목소리 (Mina)
SPEED = 1.1
ADD_AFFILIATE_ENDING = True            # 마지막에 제휴 안내 한 장면 자동 추가 (자막+음성)
AFFILIATE_SAY = "Travel links in my profile. Some are affiliate links."  # 2026-12-20 짧게(25초 목표). 자세한 제휴 안내는 설명란 첫 줄
AFFILIATE_LABEL = "Link in profile"
# 대본의 ending 값 → 마지막 장면 (문구, 라벨). 주제와 맞는 링크 하나만 안내. 제휴·가족 운영 공개 문구를 꼭 포함.
ENDINGS = {
    "esim": ("Korea eSIM link in my profile. It's an affiliate link.", "eSIM link in profile"),
    "arex": ("Airport train link in my profile. It's an affiliate link.", "Train link in profile"),
    "pickup": ("Airport pickup link in my profile. It's an affiliate link.", "Pickup link in profile"),
    "food": ("Seoul food tour link in my profile. It's an affiliate link.", "Food tour in profile"),
    "night": ("Seoul night tour link in my profile. It's an affiliate link.", "Night tour in profile"),
    "stay": ("My family runs ENON STAY in Daegu. Link in my profile.", "Family-run stay in Daegu"),
}
DESC_FIRST_LINE = ("Korea travel essentials (eSIM, airport train, tours): linktr.ee/koreatravelhacks.tips. "
                   "Tap the channel name for the link. Some are affiliate links; I may earn a commission "
                   "at no extra cost to you.")
DESC_AI_LINE = "Mina & Leo are AI characters, and the voice is AI-generated."
STYLE = "spots"   # "spots" = 관광지 소개(그 장소 실사 사진 장면당 2장, 흐린 사진 배경, ENON STAY 영상과 같은 느낌)
                  # "clean" = 베이지 배경 + 사진 1장 / "neon" = 예전 Mina & Leo 네온 화면
                  # (대본에 place 가 없는 예전 꿀팁 대본은 spots 대신 clean 으로 만듦)
DESC_AI_LINE_CLEAN = "The voice is AI-generated. Photos are free-licensed stock or Wikimedia Commons images."
MODEL_URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
# ───────────────────────

MODEL_DIR = BASE / "kokoro"
LOCAL_SCRIPTS = BASE / "travel-scripts"
OUT = BASE / "auto-videos"
HISTORY = BASE / "travel_history.csv"
PIN_TODO = BASE / "pinned_todo.csv"
LOG = BASE / "travel_auto_log.txt"
HFIELDS = ["date", "id", "title", "publish_at", "video_id", "status", "file"]


def log(msg):
    line = f"[{datetime.now(TZ):%Y-%m-%d %H:%M}] {msg}"
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def notify(msg):
    """윈도우 알림 창 (다른 컴퓨터에서는 그냥 출력)."""
    print(msg)
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, msg, "Korea Travel Hacks", 0x40000)
    except Exception:
        pass


# ───────── 기록 ─────────
def load_history():
    if not HISTORY.exists():
        return []
    with open(HISTORY, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def add_history(row):
    new = not HISTORY.exists()
    with open(HISTORY, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HFIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def done_keys():
    return {(h["date"], h["id"]) for h in load_history() if h.get("status") == "uploaded"}


# ───────── 중복 업로드 막기 (2026-12-31: 같은 제목이 두 번 올라간 일) ─────────
def _norm(t):
    return re.sub(r"[^0-9a-z가-힣]+", "", str(t or "").lower())


def channel_titles(youtube, pages=4):
    """채널에 이미 올라간(비공개·예약 포함) 최근 영상 제목. 실패하면 빈 집합."""
    seen = set()
    try:
        ch = youtube.channels().list(part="contentDetails", mine=True).execute()
        pl = ch["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
        token = None
        for _ in range(pages):
            r = youtube.playlistItems().list(part="snippet", playlistId=pl, maxResults=50,
                                             pageToken=token).execute()
            for it in r.get("items", []):
                seen.add(_norm(it["snippet"].get("title")))
            token = r.get("nextPageToken")
            if not token:
                break
    except Exception as e:
        log(f"(채널 영상 목록 못 받음, 기록만으로 중복 확인: {e})")
    return seen


# ───────── 대본 받기 ─────────
def fetch_day(date):
    """그 날짜 대본. 이 폴더 travel-scripts/ 에 있으면 그걸, 없으면 GitHub main → claude/ 브랜치 순서로."""
    local = LOCAL_SCRIPTS / f"{date}.json"
    if local.exists():
        return json.loads(local.read_text(encoding="utf-8-sig"))
    import requests
    branches = ["main"]
    try:
        for page in range(1, 6):
            r = requests.get(f"https://api.github.com/repos/{GITHUB_REPO}/branches",
                             params={"per_page": 100, "page": page}, timeout=30)
            if r.status_code != 200:
                break
            batch = [b["name"] for b in r.json()]
            branches += [b for b in batch if b.startswith("claude/")]
            if len(batch) < 100:
                break
    except Exception as e:
        print(f"   (브랜치 목록 못 받음: {e})")
    for b in branches:
        url = f"https://raw.githubusercontent.com/{GITHUB_REPO}/{b}/{SCRIPT_DIR}/{date}.json"
        try:
            r = requests.get(url, params={"t": int(time.time())}, timeout=30)
        except Exception:
            continue
        if r.status_code == 200:
            try:
                data = r.json()
            except ValueError:
                continue
            if data.get("tips"):
                LOCAL_SCRIPTS.mkdir(exist_ok=True)
                local.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                print(f"   {date} 대본 받음 ({b})")
                return data
    return None


def validate(tip):
    p = []
    for k in ("id", "title", "hook", "desc", "scenes", "time"):
        if not tip.get(k):
            p.append(f"{k} 없음")
    if len(tip.get("title", "")) > 100:
        p.append("제목 100자 초과")
    if "<" in tip.get("title", "") or ">" in tip.get("title", ""):
        p.append("제목에 < >")
    sc = tip.get("scenes") or []
    if not 4 <= len(sc) <= 8:
        p.append(f"장면 수 {len(sc)}개")
    if not re.fullmatch(r"\d\d:\d\d", tip.get("time", "")):
        p.append("time 형식")
    return p


# ───────── 음성 ─────────
_kokoro = None


def ensure_model():
    MODEL_DIR.mkdir(exist_ok=True)
    import requests
    for name in ("kokoro-v1.0.onnx", "voices-v1.0.bin"):
        f = MODEL_DIR / name
        if f.exists() and f.stat().st_size > 1_000_000:
            continue
        print(f"   AI 음성 파일 받는 중 (처음 한 번만, 약 350MB): {name}")
        tmp = f.with_suffix(".part")
        with requests.get(MODEL_URL + name, stream=True, timeout=60) as r:
            r.raise_for_status()
            with open(tmp, "wb") as out:
                for chunk in r.iter_content(1 << 20):
                    out.write(chunk)
        tmp.replace(f)


def speak(text, path):
    global _kokoro
    import soundfile as sf
    if _kokoro is None:
        ensure_model()
        from kokoro_onnx import Kokoro
        _kokoro = Kokoro(str(MODEL_DIR / "kokoro-v1.0.onnx"), str(MODEL_DIR / "voices-v1.0.bin"))
    a, sr = _kokoro.create(text, voice=VOICE, speed=SPEED, lang="en-us")
    sf.write(str(path), a, sr)


def to_render_tip(tip):
    """대본(JSON) → 렌더러 형식. scenes: [visual, text, emoji, label] (+ say 는 음성용)."""
    t = dict(tip)
    scenes, says = [], []
    for s in tip["scenes"]:
        scenes.append([s.get("visual", ""), s["text"], s.get("emoji", "📌"), s["label"]])
        says.append(s.get("say") or s["text"])
    if ADD_AFFILIATE_ENDING:
        end_say, end_label = ENDINGS.get(str(tip.get("ending") or ""), (AFFILIATE_SAY, AFFILIATE_LABEL))
        scenes.append(["", end_say, "🔗", end_label])
        says.append(end_say)
    t["scenes"] = scenes
    t["_says"] = says
    t["_photo_q"] = [s.get("photo", "") for s in tip["scenes"]] + ([""] if ADD_AFFILIATE_ENDING else [])
    t["_photo_lists"] = [list(s.get("photos") or ([s["photo"]] if s.get("photo") else [])) for s in tip["scenes"]] \
        + ([[]] if ADD_AFFILIATE_ENDING else [])
    t.setdefault("accent", "cyan")
    t.setdefault("slug", re.sub(r"[^a-z0-9]+", "-", t["title"].lower()).strip("-")[:40])
    return t


def style_for(tip):
    if STYLE == "spots" and not tip.get("place"):
        return "clean"
    return STYLE


def make_video(date, tip):
    if style_for(tip) == "spots":
        import render_spots as render_tip
    elif style_for(tip) == "clean":
        import render_clean as render_tip
    else:
        import render_tip
    t = to_render_tip(tip)
    wd = OUT / date / f"_work_{t['id']}"
    wd.mkdir(parents=True, exist_ok=True)
    for i, say in enumerate(t["_says"]):
        speak(say, wd / f"n{i}.wav")
    out = OUT / date / f"{t['id']}-{t['slug']}.mp4"
    sec = render_tip.make_video(t, str(wd), str(out))
    tip["_credits"] = t.get("_credits") or []      # 사진 출처 → 설명란
    shutil.rmtree(wd, ignore_errors=True)
    return out, sec


# ───────── 업로드 ─────────
def description(tip):
    parts = [DESC_FIRST_LINE, tip["desc"]]
    st = style_for(tip)
    if tip.get("story") and st == "neon":
        parts.append(f"Mina & Leo's Korea trip, {tip['story']}")
    parts.append(DESC_AI_LINE if st == "neon" else DESC_AI_LINE_CLEAN)
    if tip.get("_credits"):
        head = "Photos (Wikimedia Commons / Pexels):" if st == "spots" else "Background photos are illustrative."
        parts.append(head + "\n" + "\n".join(tip["_credits"]))
    if tip.get("tags"):
        parts.append(tip["tags"])
    return "\n\n".join(p.strip() for p in parts if p.strip())[:4900]


def get_youtube(interactive):
    """upload_shorts.py 와 같은 로그인(token_travel.json)을 같이 써."""
    import upload_shorts as us
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    if not us.CLIENT_SECRET.exists():
        raise RuntimeError("client_secret.json 이 이 폴더에 없어요.")
    creds = None
    if us.TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(us.TOKEN), us.SCOPES)
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None
    if not creds or not creds.valid:
        if not interactive:
            import threading
            threading.Thread(target=notify, daemon=True, args=(
                "여행 채널 유튜브 로그인이 만료됐어 (7일마다). 열리는 브라우저에서 "
                "'Korea Travel Hacks' 채널로 다시 로그인해 줘 (30분 안에).",)).start()
        flow = InstalledAppFlow.from_client_secrets_file(str(us.CLIENT_SECRET), us.SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent select_account", timeout_seconds=1800)
        if not creds:
            raise RuntimeError("로그인을 못 했어 (시간 초과).")
        (BASE / "travel_login_date.txt").write_text(f"{datetime.now(TZ):%Y-%m-%d %H:%M}", encoding="utf-8")
    youtube = build("youtube", "v3", credentials=creds)
    us.check_channel(youtube)          # 다른 채널이면 여기서 멈춤 (SystemExit)
    us.TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return youtube


def upload(youtube, path, tip, when):
    import upload_shorts as us
    row = {"title": tip["title"], "description": description(tip), "hashtags": "",
           "tags": ",".join(t.lstrip("#") for t in (tip.get("tags") or "").split()),
           "ai": "yes", "paid": str(tip.get("ending") or "") == "stay",   # 가족 운영 숙소 안내
           "publish_at": when.strftime("%Y-%m-%d %H:%M"),
           "file": str(Path(path).relative_to(BASE))}
    return us.upload(youtube, row)


def slot_for(date, tip):
    hh, mm = map(int, tip["time"].split(":"))
    d = datetime.strptime(date, "%Y-%m-%d")
    when = datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ)
    soon = datetime.now(TZ) + timedelta(minutes=45)
    if when < soon:      # 시간이 지났으면 45분 뒤로
        when = (soon + timedelta(minutes=14)).replace(second=0, microsecond=0)
        when = when.replace(minute=(when.minute // 15) * 15)
    return when


# ───────── 실행 ─────────
def run(auto=False, test_date=None):
    if test_date:
        data = fetch_day(test_date)
        if not data:
            sys.exit(f"{test_date} 대본을 못 찾았어요.")
        for tip in data["tips"]:
            print(f"\n▶ 만드는 중: {tip['title']}")
            out, sec = make_video(test_date, tip)
            print(f"   완성 ({sec:.0f}초): {out}")
        print(f"\n테스트 끝! {OUT / test_date} 폴더의 영상을 열어 봐. (업로드는 안 했어)")
        return

    log("여행 쇼츠 자동 실행 시작")
    today = datetime.now(TZ).date()
    done = done_keys()
    jobs = []
    for k in range(LOOKAHEAD_DAYS + 1):
        date = f"{today + timedelta(days=k):%Y-%m-%d}"
        data = fetch_day(date)
        if not data:
            continue
        for tip in data["tips"]:
            if (date, str(tip.get("id"))) in done:
                continue
            jobs.append((date, tip))
    if not jobs:
        log("새로 올릴 대본 없음")
        return
    try:
        youtube = get_youtube(interactive=not auto)
    except SystemExit as e:
        log(f"멈춤: {e}")
        notify(f"여행 쇼츠 자동 실행이 멈췄어: {e}")
        return
    except Exception as e:
        log(f"로그인 실패: {e}")
        notify(f"여행 쇼츠 로그인 실패: {e}\n3_upload_windows.bat 을 한 번 실행해서 다시 로그인해 줘.")
        return
    from googleapiclient.errors import HttpError
    taken = channel_titles(youtube) | {_norm(h.get("title")) for h in load_history()
                                       if h.get("status") == "uploaded"}
    for date, tip in jobs:
        if _norm(tip.get("title")) in taken:
            log(f"건너뜀 ({date} {tip.get('id')}): 같은 제목이 이미 채널에 있음 — {tip.get('title')}")
            add_history({"date": date, "id": tip["id"], "title": tip["title"],
                         "status": "uploaded", "file": "duplicate-skip"})
            continue
        probs = validate(tip)
        if probs:
            log(f"건너뜀 ({date} {tip.get('id')}): {', '.join(probs)}")
            continue
        try:
            out, sec = make_video(date, tip)
            when = slot_for(date, tip)
            vid = upload(youtube, out, tip, when)
        except HttpError as e:
            msg = str(e)
            log(f"업로드 실패 ({tip['title']}): {msg[:200]}")
            if "quota" in msg.lower() or "uploadLimitExceeded" in msg:
                log("오늘 한도에 걸림 → 내일 이어서")
                break
            continue
        except Exception as e:
            log(f"실패 ({tip.get('title')}): {e}")
            continue
        taken.add(_norm(tip.get("title")))
        add_history({"date": date, "id": tip["id"], "title": tip["title"],
                     "publish_at": f"{when:%Y-%m-%d %H:%M}", "video_id": vid,
                     "status": "uploaded", "file": str(out.relative_to(BASE))})
        new = not PIN_TODO.exists()
        with open(PIN_TODO, "a", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(["publish_at", "title", "pinned_comment", "url"])
            w.writerow([f"{when:%Y-%m-%d %H:%M}", tip["title"], tip.get("pin", ""),
                        f"https://youtube.com/shorts/{vid}"])
        log(f"예약 완료 {when:%m/%d %H:%M}: {tip['title']} https://youtube.com/shorts/{vid} ({sec:.0f}초)")
    log("자동 실행 끝")
    lf = BASE / "travel_login_date.txt"
    if lf.exists():
        try:
            age = datetime.now(TZ) - datetime.strptime(lf.read_text().strip(), "%Y-%m-%d %H:%M").replace(tzinfo=TZ)
            if age.days >= 5:
                notify("여행 채널 로그인이 곧 만료돼 (7일 제한). 오늘 3_upload_windows.bat 말고 "
                       "relogin_travel_windows.bat 을 더블클릭해서 다시 로그인해 줘.")
        except ValueError:
            pass


def relogin():
    import upload_shorts as us
    if us.TOKEN.exists():
        us.TOKEN.unlink()
    get_youtube(interactive=True)
    print("다시 로그인 끝! 7일 동안 자동으로 올라가요.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--test", metavar="YYYY-MM-DD")
    ap.add_argument("--relogin", action="store_true")
    a = ap.parse_args()
    if a.relogin:
        relogin()
    else:
        run(auto=a.auto, test_date=a.test)


if __name__ == "__main__":
    main()
