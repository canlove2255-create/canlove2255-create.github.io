# -*- coding: utf-8 -*-
"""
아들 게임 쇼츠(KH Game Lab) 예약 업로드. 영상은 이미 완성돼 저장소에 있고, 여기서는 받아서 올리기만 함.

  python game_upload.py --auto      매일 자동 실행 (selfheal 의 GameShorts 작업)
  python game_upload.py --dry-run   로그인·업로드 없이 목록과 영상 파일만 확인
  python game_upload.py --login     게임 채널 로그인

목록: 저장소 game-shorts/queue.json (비어 있으면 아무것도 안 함, 로그인도 안 물어봄)
  {"items": [{"slug", "video_url", "size", "title", "description", "tags": [], "publish_at": "2027-01-06 17:30"}]}
로그인(client_secret.json)은 여행 업로더와 같이 쓰고, 토큰은 token_game.json 으로 따로 둠.
"""
import argparse
import csv
import json
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

import upload_shorts as us

BASE = Path(__file__).resolve().parent
TZ = us.TZ
RAW = "https://raw.githubusercontent.com/canlove2255-create/canlove2255-create.github.io"
BRANCHES = ["claude/project-thread-61c0mn", "main"]      # 먼저 있는 쪽을 씀
CHANNEL_ID, CHANNEL_NAME = "UCyHVBIEAzPKRsa56k94f0Gg", "KH Game Lab"   # 이 채널에만 올라가게 잠금
TOKEN = BASE / "token_game.json"
HISTORY = BASE / "game_history.csv"
ASKED = BASE / "game_login_asked.txt"
LOG = BASE / "game_upload_log.txt"
VIDEOS = BASE / "game-videos"
FIELDS = ["slug", "title", "publish_at", "video_id", "uploaded_at"]
MAX_PER_RUN = 3
CATEGORY_ID = "20"           # 20 = Gaming


def log(msg):
    line = f"[{datetime.now(TZ):%Y-%m-%d %H:%M}] {msg}"
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def fetch_queue():
    import requests
    for b in BRANCHES:
        r = requests.get(f"{RAW}/{b}/game-shorts/queue.json", params={"t": int(time.time())}, timeout=30)
        if r.status_code == 200:
            return r.json().get("items", [])
        if r.status_code != 404:
            r.raise_for_status()
    return []


def done_slugs():
    if not HISTORY.exists():
        return set()
    with open(HISTORY, encoding="utf-8-sig", newline="") as f:
        return {r["slug"] for r in csv.DictReader(f)}


def add_history(row):
    new = not HISTORY.exists()
    with open(HISTORY, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerow(row)


def download(item):
    """영상 받기. 크기가 목록과 다르면 덜 받은 것이라 오류."""
    import requests
    if not item["video_url"].startswith(RAW + "/"):
        raise RuntimeError(f"모르는 주소라 안 받음: {item['video_url']}")
    VIDEOS.mkdir(exist_ok=True)
    out = VIDEOS / f"{Path(item['slug']).name}.mp4"
    if out.exists() and out.stat().st_size == item["size"]:
        return out
    tmp = out.with_suffix(".part")
    with requests.get(item["video_url"], stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    if tmp.stat().st_size != item["size"]:
        raise RuntimeError(f"영상이 덜 받아짐: {tmp.stat().st_size}/{item['size']}")
    tmp.replace(out)
    return out


def slot(text):
    """공개 시각. 이미 지났거나 너무 가까우면 1시간 뒤로."""
    soon = datetime.now(TZ) + timedelta(hours=1)
    return max(us.parse_time(text), soon).strftime("%Y-%m-%d %H:%M")


def get_youtube(interactive):
    """로그인. 자동 실행이면 로그인 창은 하루 한 번만 띄움. 로그인이 없으면 None."""
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    if not us.CLIENT_SECRET.exists():
        raise RuntimeError("client_secret.json 이 이 폴더에 없음")
    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), us.SCOPES)
        if not creds.valid and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                creds = None
    if not creds or not creds.valid:
        today = f"{datetime.now(TZ):%Y-%m-%d}"
        if not interactive:
            if ASKED.exists() and ASKED.read_text(encoding="utf-8").strip() == today:
                return None
            ASKED.write_text(today, encoding="utf-8")
            import threading
            from travel_auto import notify
            threading.Thread(target=notify, daemon=True, args=(
                f"아들 게임 쇼츠를 올리려면 로그인이 필요해. 열리는 브라우저에서 '{CHANNEL_NAME}' 채널을 골라 줘 (30분 안에).",)).start()
        flow = InstalledAppFlow.from_client_secrets_file(str(us.CLIENT_SECRET), us.SCOPES)
        try:
            creds = flow.run_local_server(port=0, prompt="consent select_account", timeout_seconds=1800)
        except Exception as e:           # 시간 초과·창 닫음. 라이브러리 버전마다 오류 이름이 다름
            print(f"   (로그인 창이 그냥 끝남: {type(e).__name__})")
            return None
        if not creds:
            return None
    youtube = build("youtube", "v3", credentials=creds)
    items = youtube.channels().list(part="snippet", mine=True).execute().get("items") or []
    if CHANNEL_ID not in [c["id"] for c in items]:
        TOKEN.unlink(missing_ok=True)
        names = ", ".join(c["snippet"]["title"] for c in items) or "채널 없음"
        log(f"다른 채널로 로그인됨({names}). 아무것도 안 올림. '{CHANNEL_NAME}' 를 골라야 함")
        return None
    TOKEN.write_text(creds.to_json(), encoding="utf-8")
    return youtube


def uploaded_titles(youtube):
    """채널에 이미 있는 제목들 (예약·비공개 포함). 다른 길로 올라간 영상을 또 올리지 않게."""
    ch = youtube.channels().list(part="contentDetails", id=CHANNEL_ID).execute()["items"][0]
    pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    res = youtube.playlistItems().list(part="snippet", playlistId=pl, maxResults=50).execute()
    return {i["snippet"]["title"].strip(): i["snippet"]["resourceId"]["videoId"] for i in res.get("items", [])}


def upload(youtube, item, path, when):
    us.CATEGORY_ID = CATEGORY_ID
    return us.upload(youtube, {
        "file": str(path.relative_to(BASE)), "title": item["title"], "description": item["description"],
        "hashtags": "", "tags": ",".join(item.get("tags", [])), "ai": "yes", "publish_at": when})


def run(auto=False, dry=False):
    done = done_slugs()
    jobs = [i for i in fetch_queue() if i["slug"] not in done][:MAX_PER_RUN]
    if not jobs:
        log("새로 올릴 게임 쇼츠 없음")
        return
    if dry:
        for i in jobs:
            p = download(i)
            print(f"OK {slot(i['publish_at'])} {i['title']} ({p.stat().st_size / 1e6:.1f}MB)")
        return
    youtube = get_youtube(interactive=not auto)
    if not youtube:
        log("게임 채널 로그인이 아직 없어서 다음에 다시")
        print("[RETRY_LATER]")
        return
    have = uploaded_titles(youtube)
    for i in jobs:
        when = i["publish_at"]
        vid = have.get(i["title"].strip())
        if vid:
            log(f"이미 채널에 있음: {i['title']}")
        else:
            path, when = download(i), slot(i["publish_at"])
            vid = upload(youtube, i, path, when)
            path.unlink(missing_ok=True)
        add_history({"slug": i["slug"], "title": i["title"], "publish_at": when, "video_id": vid,
                     "uploaded_at": f"{datetime.now(TZ):%Y-%m-%d %H:%M}"})
        log(f"예약 완료 {when}: {i['title']} https://youtube.com/shorts/{vid}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--login", action="store_true")
    a = ap.parse_args()
    if a.login:
        sys.exit(0 if get_youtube(interactive=True) else "로그인이 안 됐어. 다시 해 줘.")
    run(auto=a.auto, dry=a.dry_run)


if __name__ == "__main__":
    main()
