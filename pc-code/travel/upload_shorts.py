# -*- coding: utf-8 -*-
"""
Korea Travel Hacks - 쇼츠 예약 업로드 스크립트 (여행 채널 전용)

하는 일:
  queue.csv 에 적힌 영상을 유튜브에 올리고, 하루 1개씩 공개되도록 예약해 둡니다.
  (영상은 '비공개 + 예약 시간'으로 올라가고, 그 시간이 되면 유튜브가 알아서 공개로 바꿔요.
   그래서 컴퓨터를 계속 켜 둘 필요가 없어요.)

사용법 (이 파일이 있는 폴더에서):
  python upload_shorts.py --dry-run   # 미리보기: 로그인/업로드 없이 일정과 오류만 확인
  python upload_shorts.py             # 실제 업로드 (처음 한 번은 브라우저에서 구글 로그인)

같은 폴더에 있어야 하는 것:
  client_secret.json   구글 클라우드에서 받은 OAuth 파일 (절대 남에게/채팅에 보내지 말 것)
  queue.csv            올릴 영상 목록
  videos/              영상 파일 폴더
"""

import argparse
import csv
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

# ───────── 설정 (원하면 여기만 바꾸면 돼) ─────────
TIMEZONE = "Asia/Seoul"      # 아래 시간 기준 시간대
DAILY_TIME = "22:00"         # 매일 공개 시각 (한국 22시 = 미국 동부 오전 8시)
MAX_PER_RUN = 14             # 한 번 실행에 최대 몇 개 올릴지 (일주일치, 하루 2개)
CATEGORY_ID = "19"           # 19 = Travel & Events
LANGUAGE = "en"              # 영상 언어 (영어)
# 이 채널에만 올라가게 잠금 (Korea Travel Hacks, @koreatravelhacks_tips)
EXPECTED_CHANNEL_ID = "UCtPt4qM0FvWSU1MMpg4_Hdg"
EXPECTED_CHANNEL_NAME = "Korea Travel Hacks"
# ─────────────────────────────────────────────

BASE = Path(__file__).resolve().parent
CLIENT_SECRET = BASE / "client_secret.json"
TOKEN = BASE / "token_travel.json"   # 뉴스 채널 토큰과 이름이 달라서 안 섞여요
QUEUE = BASE / "queue.csv"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube.readonly"]  # 어느 채널인지 확인용
FIELDS = ["file", "title", "description", "hashtags", "tags", "ai",
          "publish_at", "status", "video_id"]
TZ = ZoneInfo(TIMEZONE)


def load_queue():
    if not QUEUE.exists():
        sys.exit(f"queue.csv 가 없어요: {QUEUE}")
    with open(QUEUE, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in FIELDS:
            r[k] = (r.get(k) or "").strip()
    return rows


def save_queue(rows):
    tmp = QUEUE.with_suffix(".tmp")
    # utf-8-sig: 엑셀에서 열어도 글자가 안 깨지게
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            out = dict(r)
            if r.get("_auto") and r["status"] != "uploaded":
                out["publish_at"] = ""
            w.writerow(out)
    os.replace(tmp, QUEUE)


def parse_time(text):
    """'2026-12-10 22:00' 같은 글자를 시간으로. 시간대는 TIMEZONE 기준."""
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y/%m/%d %H:%M"):
        try:
            return datetime.strptime(text, fmt).replace(tzinfo=TZ)
        except ValueError:
            pass
    raise ValueError(f"시간 형식이 이상해요: '{text}' (예: 2026-12-10 22:00)")


def plan_schedule(rows):
    """publish_at 이 빈 영상에 '하루 1개' 예약 시간을 채워 넣어요."""
    hh, mm = map(int, DAILY_TIME.split(":"))
    now = datetime.now(TZ)
    taken = set()
    last = now
    for r in rows:
        if r["publish_at"]:
            t = parse_time(r["publish_at"])
            taken.add(t.date())
            if r["status"] == "uploaded":
                last = max(last, t)
    day = last.date()
    for r in rows:
        if r["status"] == "uploaded" or r["publish_at"]:
            continue
        while True:
            slot = datetime(day.year, day.month, day.day, hh, mm, tzinfo=TZ)
            # 최소 1시간 뒤 + 그날 아직 예약 없음
            if slot > now + timedelta(hours=1) and day not in taken:
                break
            day += timedelta(days=1)
        r["publish_at"] = slot.strftime("%Y-%m-%d %H:%M")
        r["_auto"] = True   # 자동으로 정한 시간 (업로드 안 되면 저장 안 함)
        taken.add(day)


def check_row(r):
    problems = []
    path = BASE / r["file"]
    if not r["file"]:
        problems.append("file 칸이 비었어요")
    elif not path.exists():
        problems.append(f"영상 파일을 못 찾았어요: {path}")
    if not r["title"]:
        problems.append("title 칸이 비었어요")
    elif len(r["title"]) > 100:
        problems.append(f"제목이 100자를 넘어요 ({len(r['title'])}자)")
    if "<" in r["title"] or ">" in r["title"]:
        problems.append("제목에 < > 는 못 써요")
    if r["publish_at"]:
        try:
            if parse_time(r["publish_at"]) < datetime.now(TZ) + timedelta(minutes=30):
                problems.append(f"예약 시간이 이미 지났거나 너무 가까워요: {r['publish_at']}")
        except ValueError as e:
            problems.append(str(e))
    if len(build_description(r)) > 5000:
        problems.append("설명이 5000자를 넘어요")
    return problems


def build_description(r):
    desc = r["description"].replace("\\n", "\n")
    if r["hashtags"]:
        desc = f"{desc}\n\n{r['hashtags']}".strip()
    return desc


def build_body(r):
    publish_utc = parse_time(r["publish_at"]).astimezone(ZoneInfo("UTC"))
    tags = [t.strip().lstrip("#") for t in r["tags"].split(",") if t.strip()]
    ai = r["ai"].lower() not in ("no", "n", "false", "0", "아니오", "x")
    return {
        "snippet": {
            "title": r["title"],
            "description": build_description(r),
            "tags": tags,
            "categoryId": CATEGORY_ID,
            "defaultLanguage": LANGUAGE,
            "defaultAudioLanguage": LANGUAGE,
        },
        "status": {
            "privacyStatus": "private",          # 예약하려면 비공개로 올려야 함
            "publishAt": publish_utc.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "selfDeclaredMadeForKids": False,    # 아동용 아님
            "containsSyntheticMedia": ai,        # AI로 만든 사실적인 장면/음성 표시
            "embeddable": True,
            "license": "youtube",
        },
    }


def get_youtube():
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    if not CLIENT_SECRET.exists():
        sys.exit("client_secret.json 이 없어요. 가이드 1단계 마지막에 받은 파일을 이 폴더에 넣어 줘.")
    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            print("로그인이 만료됐어요. 브라우저에서 다시 로그인할게요.")
            creds = None
    if not creds or not creds.valid:
        print(f"\n브라우저가 열리면 구글 계정을 고른 다음, 채널 선택 화면에서 "
              f"'{EXPECTED_CHANNEL_NAME}' 를 골라 줘. (김영주/kim.y.j 아님!)")
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent select_account")
        (BASE / "travel_login_date.txt").write_text(
            datetime.now(TZ).strftime("%Y-%m-%d %H:%M"), encoding="utf-8")
    youtube = build("youtube", "v3", credentials=creds)
    check_channel(youtube)
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return youtube


def check_channel(youtube):
    """로그인한 채널이 여행 채널이 맞는지 확인. 아니면 아무것도 안 올리고 멈춰요."""
    res = youtube.channels().list(part="snippet", mine=True).execute()
    items = res.get("items") or []
    got = [(c["id"], c["snippet"]["title"]) for c in items]
    if any(cid == EXPECTED_CHANNEL_ID for cid, _ in got):
        print(f"채널 확인 OK: {EXPECTED_CHANNEL_NAME} ({EXPECTED_CHANNEL_ID})")
        return
    if TOKEN.exists():
        TOKEN.unlink()
    names = ", ".join(f"{t} ({cid})" for cid, t in got) or "채널 없음"
    sys.exit(f"\n!! 다른 채널로 로그인됐어요: {names}\n"
             f"아무것도 안 올렸어요. 다시 실행해서 채널 선택 화면에서 "
             f"'{EXPECTED_CHANNEL_NAME}' 를 골라 줘.")


def upload(youtube, r):
    """r["paid"] 이면 '유료 프로모션 포함' 표시를 넣고, 유튜브가 그 항목을 안 받으면 표시 없이 올림."""
    from googleapiclient.errors import HttpError
    if r.get("paid"):
        try:
            return _upload(youtube, r, True)
        except HttpError as e:
            if "paidproduct" not in str(e).lower().replace("_", ""):
                raise
            print("   (유료 프로모션 표시를 유튜브가 안 받아서 표시 없이 올림)")
    return _upload(youtube, r, False)


def _upload(youtube, r, paid):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    media = MediaFileUpload(str(BASE / r["file"]), chunksize=8 * 1024 * 1024,
                            resumable=True)
    body, part = build_body(r), "snippet,status"
    if paid:
        body["paidProductPlacementDetails"] = {"hasPaidProductPlacement": True}
        part += ",paidProductPlacementDetails"
    request = youtube.videos().insert(part=part, body=body, media_body=media)
    response, tries = None, 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"   업로드 중... {int(status.progress() * 100)}%")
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
    return response["id"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="업로드 없이 일정과 오류만 확인")
    ap.add_argument("--max", type=int, default=MAX_PER_RUN)
    args = ap.parse_args()

    rows = load_queue()
    plan_schedule(rows)
    todo = [r for r in rows if r["status"] != "uploaded"][: args.max]
    if not todo:
        print("올릴 영상이 없어요. queue.csv 에 새 줄을 추가해 줘.")
        return

    print(f"이번에 올릴 영상 {len(todo)}개 (시간대: {TIMEZONE})")
    bad = False
    for r in todo:
        problems = check_row(r)
        mark = "OK " if not problems else "!! "
        print(f" {mark}{r['publish_at']}  {r['title'] or '(제목 없음)'}")
        for p in problems:
            print(f"      - {p}")
            bad = True
    if bad:
        sys.exit("\n위 문제를 queue.csv 에서 고친 다음 다시 실행해 줘. (아무것도 안 올렸어요)")
    if args.dry_run:
        print("\n미리보기 끝. 괜찮으면 --dry-run 빼고 다시 실행하면 진짜 올라가요.")
        return

    from googleapiclient.errors import HttpError
    youtube = get_youtube()
    for r in todo:
        print(f"\n▶ {r['title']}")
        try:
            vid = upload(youtube, r)
        except HttpError as e:
            msg = str(e)
            if "quota" in msg.lower():
                print("오늘 API 사용량을 다 썼어요. 내일 다시 실행하면 이어서 올라가요.")
            elif "uploadLimitExceeded" in msg:
                print("유튜브 하루 업로드 한도에 걸렸어요. 내일 다시 실행해 줘.")
            else:
                print(f"업로드 실패: {msg}")
            break
        r["status"], r["video_id"] = "uploaded", vid
        save_queue(rows)   # 하나 올릴 때마다 저장 → 중간에 끊겨도 중복 업로드 없음
        print(f"   완료! https://youtube.com/shorts/{vid}  (공개 예약: {r['publish_at']})")
    save_queue(rows)
    print("\n끝! 유튜브 스튜디오 > 콘텐츠 에서 '예약됨'으로 보이면 성공이야.")


if __name__ == "__main__":
    main()
