# -*- coding: utf-8 -*-
"""유튜브 업로드 (뉴스 채널용 로그인 token 을 따로 저장)."""
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import config
try:                                    # 옛날 config.py 라도 멈추지 않게
    import config_defaults
    config_defaults.fill(config)
except ImportError:
    pass

BASE = Path(__file__).resolve().parent
CLIENT_SECRET = BASE / "client_secret.json"
TOKEN = BASE / "token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]
TZ = ZoneInfo(config.TIMEZONE)
LOGIN_DATE = BASE / "login_date.txt"   # 마지막 로그인 날짜 (테스트 모드는 7일 뒤 만료)


def login_age_days():
    try:
        d = datetime.fromisoformat(LOGIN_DATE.read_text().strip())
        return (datetime.now(TZ) - d).total_seconds() / 86400
    except Exception:
        return None


def notify(msg):
    """컴퓨터 화면에 알림 창 띄우기 (예약 실행 중에도 보이게)."""
    print(msg)
    try:
        if sys.platform.startswith("win"):
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, msg, "뉴스 쇼츠", 0x40 | 0x40000)
        elif sys.platform == "darwin":
            import subprocess
            subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "뉴스 쇼츠"'])
    except Exception:
        pass


def get_youtube(interactive=True, wait_seconds=None):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    if not CLIENT_SECRET.exists():
        sys.exit("client_secret.json 이 없어. 여행 채널 폴더에 있는 그 파일을 이 폴더에도 복사해 줘.")
    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None
    if not creds or not creds.valid:
        if not interactive:
            raise RuntimeError("유튜브 로그인이 만료됐어. relogin 파일을 실행해서 다시 로그인해 줘.")
        print("\n브라우저가 열리면 '뉴스 채널'을 골라서 로그인해 줘 (여행 채널 말고!).")
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
        try:
            creds = flow.run_local_server(port=0, prompt="consent select_account",
                                          timeout_seconds=wait_seconds)
        except Exception:
            creds = None
        if not creds or not getattr(creds, "valid", False):
            raise RuntimeError("로그인을 못 했어 (시간 초과). relogin 파일을 실행해서 다시 로그인해 줘.")
        LOGIN_DATE.write_text(datetime.now(TZ).isoformat())
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def next_slot(taken):
    """오늘 남은 config.SLOTS 중 20분 이상 남은 가장 빠른 시간.
    오늘 시간이 다 지났으면 None (= 바로 공개). 뉴스라서 다음 날로 넘기지 않아."""
    now = datetime.now(TZ)
    d = now.date()
    for s in config.SLOTS:
        hh, mm = map(int, s.split(":"))
        t = datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ)
        if t > now + timedelta(minutes=20) and t not in taken:
            return t
    return None


def description(story):
    lines = [l for l in story["lines"]]
    out = "\n".join(lines)
    if story.get("why"):
        out += f"\n\n{str(story.get('why_label') or '왜 중요해?').strip()} {story['why']}"
    out += f"\n\n({story.get('as_of', '')} 보도 기준 요약)\n\n출처"
    for s in story["sources"]:
        out += f"\n- {s.get('outlet', '')}: {s.get('url', '')}"
    if story["category"] == "증시":
        out += "\n\n※ 투자 권유가 아닌 정보 전달 목적입니다. 투자 판단과 책임은 본인에게 있습니다."
    credits = [p["credit"] for p in story.get("_people", []) if p.get("credit")]
    if story.get("_photos"):
        credits.append("※ 배경 사진은 이해를 돕기 위한 자료사진으로, 이 뉴스의 실제 현장 사진이 아닙니다.")
    for ph in story.get("_photos") or []:          # 배경 사진 (자료사진) 출처
        line = ph.get("credit_ko", "") + (f" ({ph['page']})" if ph.get("page") else "")
        if line and line not in credits:
            credits.append(line)
    if (story.get("_chart") or {}).get("credit"):
        credits.append(story["_chart"]["credit"])
    if credits:
        out += "\n\n" + "\n".join(credits)
    out += "\n※ 기사 내용을 요약한 영상입니다. 앵커 서하·지온은 AI로 만든 가상 인물이고, 목소리도 AI 음성입니다."
    tags = ["#뉴스", "#쇼츠", f"#{story['category']}"] + [
        "#" + t.replace(" ", "").lstrip("#") for t in story.get("tags", [])[:4]]
    out += "\n\n" + " ".join(dict.fromkeys(tags))
    return out[:4900]


def build_tags(story):
    """그 뉴스 태그 → 종류별 키워드 → 공통 키워드 순서로, 유튜브 500자 한도 안에서 채움."""
    limit = getattr(config, "TAG_LIMIT", 480)
    cands = [t.lstrip("#").strip() for t in story.get("tags", [])][:10]
    cands += getattr(config, "TAGS_BY_CATEGORY", {}).get(story["category"], [])
    cands += getattr(config, "TAGS_COMMON", ["뉴스"]) + [story["category"]]
    out, used, seen = [], 0, set()
    for t in cands:
        t = t.replace("<", "").replace(">", "").replace(",", "")[:100]
        if not t or t in seen:
            continue
        cost = len(t) + (2 if " " in t else 0) + (1 if out else 0)   # 띄어쓰기 있으면 따옴표 2자, 쉼표 1자
        if used + cost > limit:
            continue
        out.append(t); seen.add(t); used += cost
    return out


def upload(youtube, video_path, story, publish_at=None, hold=False):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    status = {
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": bool(config.AI_DISCLOSURE),
        "embeddable": True,
        "license": "youtube",
    }
    if hold:
        status["privacyStatus"] = "private"      # 비공개로만. 스튜디오에서 직접 공개
    elif publish_at:
        status["privacyStatus"] = "private"
        status["publishAt"] = publish_at.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    else:
        status["privacyStatus"] = "public"
    title = story["title"].replace("<", "").replace(">", "")[:95]
    body = {
        "snippet": {
            "title": title,
            "description": description(story),
            "tags": build_tags(story),
            "categoryId": config.CATEGORY_ID,
            "defaultLanguage": config.LANGUAGE,
            "defaultAudioLanguage": config.LANGUAGE,
        },
        "status": status,
    }
    media = MediaFileUpload(str(video_path), chunksize=8 * 1024 * 1024, resumable=True)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    resp, tries = None, 0
    while resp is None:
        try:
            st, resp = req.next_chunk()
            if st:
                print(f"   업로드 중... {int(st.progress() * 100)}%")
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and tries < 5:
                tries += 1
                time.sleep(2 ** tries)
                continue
            raise
        except (ConnectionError, TimeoutError, OSError):
            if tries < 5:
                tries += 1
                time.sleep(2 ** tries)
                continue
            raise
    sn = resp.get("snippet", {})
    return resp["id"], sn.get("channelTitle", "?")
