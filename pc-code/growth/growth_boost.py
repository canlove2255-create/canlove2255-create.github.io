# -*- coding: utf-8 -*-
"""
두 채널 성장 도우미 (오늘의 1분 뉴스 + Korea Travel Hacks)

매일 한 번 자동으로:
  1) 새 영상을 주제별 재생목록에 넣어요 (없으면 공개 재생목록을 만들어요).
     → 한 편 본 사람이 같은 주제를 이어 보게 돼서 시청 시간·구독이 늘어요.
  2) 설명란에 '구독' 한 줄을 넣어요 (구독 확인 창이 바로 뜨는 링크).
  3) 뉴스 config.py 의 채널 이름이 예전 이름이면 실제 채널 이름으로 고쳐요
     (영상 끝 화면 '○○ 구독' 글씨).

같은 영상은 두 번 손대지 않아요 (growth_state.json 에 기록).
로그: growth_log.txt

사용법 (이 파일을 뉴스 프로그램 폴더 = client_secret.json 있는 폴더에 넣고):
  py -3 growth_boost.py --login     처음 한 번: 두 채널 차례로 로그인
  py -3 growth_boost.py             지금 한 번 실행
  py -3 growth_boost.py --auto      예약 작업용 (로그인 만료면 건너뛰고 기록만)
  py -3 growth_boost.py --dry       실제로 바꾸지 않고 무엇을 할지만 보여줌
"""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
TZ = ZoneInfo("Asia/Seoul")
CLIENT_SECRET = BASE / "client_secret.json"
STATE = BASE / "growth_state.json"
LOG = BASE / "growth_log.txt"
SCOPES = ["https://www.googleapis.com/auth/youtube"]   # 재생목록·설명란 수정에 필요
MAX_UPDATES_PER_RUN = 40                               # 설명란 수정 1건 = 50 units

CHANNELS = {
    "news": {
        "id": "UCbqHR-k1zqMgzinvZW2QW1g",
        "name": "오늘의 1분 뉴스",
        "token": BASE / "token_growth_news.json",
        "cta": ("▶ 하루 1분이면 오늘 뉴스 끝. 구독하고 매일 받아보세요: "
                "https://www.youtube.com/channel/UCbqHR-k1zqMgzinvZW2QW1g?sub_confirmation=1"),
        "cta_mark": "sub_confirmation=1",
        "cta_first": True,          # 설명란 맨 위
        "skip": r"김탄|Kim ?Tan|탄이|강아지|포메|반려견|^\s*\d{4}년\s*\d{1,2}월\s*\d{1,2}일\s*$",   # 날짜만 있는 제목 = 폰으로 올린 강아지 영상
        "playlists": [
            # (재생목록 제목, 설명, 제목에서 찾을 말)
            ("증시 1분 정리 | 코스피·코스닥·환율",
             "코스피·코스닥 마감, 환율, 반도체 대형주 움직임을 1분으로 정리합니다. 투자 권유가 아닌 정보 전달 목적입니다.",
             r"코스피|코스닥|증시|환율|나스닥|다우|S&P|주가|반도체 대형주|오전장|마감"),
            ("정치 1분 정리 | 여야 입장 비교",
             "국회·정부·대통령실 주요 정치 뉴스를 사실 위주로 1분에 정리하고, 여야 입장을 나란히 비교합니다.",
             r"정치|총선|선거|지지율|청와대|조국|국회|여야|대통령|장관|탄핵|특검|의원|헌재|헌법재판소|대법원|정부|청문회|국민의힘|민주당|정당|총리|대통령실|정상회의|정상회담|외교|통일|북한|입장은"),
            ("오늘의 화제 1분 뉴스",
             "오늘 가장 많이 이야기되는 사회·생활 뉴스를 1분으로 정리합니다.",
             r".*"),
        ],
    },
    "travel": {
        "id": "UCtPt4qM0FvWSU1MMpg4_Hdg",
        "name": "Korea Travel Hacks",
        "token": BASE / "token_growth_travel.json",
        "cta": ("▶ A new Korea travel spot every day. Subscribe: "
                "https://www.youtube.com/channel/UCtPt4qM0FvWSU1MMpg4_Hdg?sub_confirmation=1"),
        "cta_mark": "sub_confirmation=1",
        "cta_first": False,         # 첫 줄(Linktree·제휴 안내)은 그대로 두고 바로 아래
        "skip": r"$^",
        "playlists": [
            ("Daegu Travel Guide | Things to Do, Food & Where to Stay",
             "Daegu, South Korea: markets, night views, food streets and stays, one spot per short. Real photos, practical tips.",
             r"Daegu|대구"),
            ("Korea Travel Tips for First-Timers",
             "Cash, subway, restaurants, apps and other things to know before your first trip to Korea.",
             r"Cash|Subway|Restaurant|FAQ|Rules|T-?money|eSIM|SIM card|Apps?\b|Airport|Daiso|Mistakes?|Etiquette|Tipping"),
            ("Korea Travel Spots | Seoul, Busan, Gyeongju, Jeju & More",
             "Famous places to visit in South Korea, one spot per short: what to see, how to get there, and practical tips.",
             r".*"),
        ],
    },
}


def log(msg):
    line = f"[{datetime.now(TZ):%Y-%m-%d %H:%M}] {msg}"
    print(line)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def load_state():
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {}


def save_state(st):
    STATE.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")


# ───────── 로그인 ─────────
def get_youtube(key, interactive):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    ch = CHANNELS[key]
    tok = ch["token"]
    creds = None
    if tok.exists():
        creds = Credentials.from_authorized_user_file(str(tok), SCOPES)
    if creds and not creds.valid and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None
    if not creds or not creds.valid:
        if not interactive:
            raise RuntimeError("로그인 안 됨/만료 → growth_1_login_windows.bat 을 실행해서 이 채널로 다시 로그인해 줘")
        if not CLIENT_SECRET.exists():
            sys.exit("client_secret.json 이 이 폴더에 없어요. 뉴스 프로그램 폴더에 넣어 주세요.")
        print(f"\n브라우저가 열리면 '{ch['name']}' 채널을 골라서 로그인해 줘.")
        flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
        creds = flow.run_local_server(port=0, prompt="consent select_account", timeout_seconds=1800)
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    got = yt.channels().list(part="id,snippet,contentDetails", mine=True).execute().get("items", [])
    me = next((c for c in got if c["id"] == ch["id"]), None)
    if not me:
        names = ", ".join(c["snippet"]["title"] for c in got) or "없음"
        if tok.exists():
            tok.unlink()
        raise RuntimeError(f"다른 채널로 로그인됨 ({names}). '{ch['name']}' 로 다시 로그인해 줘.")
    tok.write_text(creds.to_json(), encoding="utf-8")
    return yt, me["contentDetails"]["relatedPlaylists"]["uploads"]


# ───────── 영상·재생목록 ─────────
def recent_videos(yt, uploads_id, n=50):
    items = yt.playlistItems().list(part="contentDetails", playlistId=uploads_id,
                                    maxResults=n).execute().get("items", [])
    ids = [i["contentDetails"]["videoId"] for i in items]
    if not ids:
        return []
    return yt.videos().list(part="snippet,status", id=",".join(ids)).execute().get("items", [])


def my_playlists(yt):
    out, tok = {}, None
    while True:
        r = yt.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=tok).execute()
        for p in r.get("items", []):
            out[p["snippet"]["title"]] = p["id"]
        tok = r.get("nextPageToken")
        if not tok:
            return out


def ensure_playlist(yt, have, title, desc, dry):
    if title in have:
        return have[title]
    if dry:
        log(f"  (dry) 재생목록 만들 예정: {title}")
        have[title] = f"DRY-{len(have)}"
        return have[title]
    r = yt.playlists().insert(part="snippet,status", body={
        "snippet": {"title": title[:150], "description": desc[:5000]},
        "status": {"privacyStatus": "public"}}).execute()
    log(f"  재생목록 만듦: {title}")
    have[title] = r["id"]
    return r["id"]


def pick_playlist(ch, title):
    for pl_title, desc, pat in ch["playlists"]:
        if re.search(pat, title, re.I):
            return pl_title, desc
    return None


def add_cta(ch, desc):
    if ch["cta_mark"] in desc:
        return None
    if ch["cta_first"] or not desc.strip():
        return (ch["cta"] + "\n\n" + desc).strip()[:4990]
    first, _, rest = desc.partition("\n\n")
    return (first + "\n\n" + ch["cta"] + ("\n\n" + rest if rest else "")).strip()[:4990]


def undo_skipped(yt, ch, cs, v, have, dry):
    """제외 대상(강아지 영상 등)인데 예전에 손댄 게 있으면 되돌림: 우리 재생목록에서 빼고 구독 줄 삭제."""
    vid, sn = v["id"], v["snippet"]
    if vid in cs["playlist"]:
        ours = {pid for t, pid in have.items() if any(t == p[0] for p in ch["playlists"])}
        for pid in ours:
            items = yt.playlistItems().list(part="id", playlistId=pid, videoId=vid,
                                            maxResults=5).execute().get("items", [])
            for it in items:
                if not dry:
                    yt.playlistItems().delete(id=it["id"]).execute()
                log(f"  [{ch['name']}] 재생목록에서 뺌(제외 영상): {sn.get('title', '')[:40]}")
        if not dry:
            cs["playlist"].remove(vid)
    desc = sn.get("description", "")
    if ch["cta"] in desc:
        new_desc = re.sub(r"\n*" + re.escape(ch["cta"]) + r"\n*", "\n\n", desc).strip()
        body_sn = {k: sn[k] for k in ("title", "categoryId", "tags",
                                       "defaultLanguage", "defaultAudioLanguage") if k in sn}
        body_sn["description"] = new_desc
        if not dry:
            yt.videos().update(part="snippet", body={"id": vid, "snippet": body_sn}).execute()
        log(f"  [{ch['name']}] 설명란 구독 줄 되돌림(제외 영상): {sn.get('title', '')[:40]}")
    if vid in cs["cta"] and not dry:
        cs["cta"].remove(vid)


def boost_channel(key, auto, dry, st):
    from googleapiclient.errors import HttpError
    ch = CHANNELS[key]
    cs = st.setdefault(key, {"playlist": [], "cta": []})
    log(f"[{ch['name']}] 시작")
    try:
        yt, uploads = get_youtube(key, interactive=False)
        vids = recent_videos(yt, uploads)
        have = my_playlists(yt)
    except Exception as e:
        log(f"[{ch['name']}] 건너뜀: {type(e).__name__}: {str(e)[:300]}")
        return
    added = updated = 0
    for v in vids:
        vid, sn = v["id"], v["snippet"]
        title = sn.get("title", "")
        if re.search(ch["skip"], title, re.I):
            undo_skipped(yt, ch, cs, v, have, dry)
            continue
        # 1) 재생목록
        if vid not in cs["playlist"]:
            pick = pick_playlist(ch, title)
            if pick:
                try:
                    pid = ensure_playlist(yt, have, pick[0], pick[1], dry)
                    if not dry:
                        yt.playlistItems().insert(part="snippet", body={"snippet": {
                            "playlistId": pid,
                            "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
                    log(f"  [{ch['name']}] 재생목록 '{pick[0][:20]}…' ← {title[:40]}")
                    added += 1
                except HttpError as e:
                    if e.resp.status == 409 or "videoAlreadyInPlaylist" in str(e):
                        pass
                    elif "quota" in str(e).lower():
                        log("  오늘 할당량 끝 → 내일 이어서")
                        break
                    else:
                        log(f"  재생목록 실패 ({title[:30]}): {str(e)[:160]}")
                        continue
                if not dry:
                    cs["playlist"].append(vid)
        # 2) 설명란 구독 한 줄
        if vid not in cs["cta"] and updated < MAX_UPDATES_PER_RUN:
            new_desc = add_cta(ch, sn.get("description", ""))
            if new_desc is None:
                cs["cta"].append(vid)
            else:
                body_sn = {k: sn[k] for k in ("title", "categoryId", "tags",
                                               "defaultLanguage", "defaultAudioLanguage") if k in sn}
                body_sn["description"] = new_desc
                try:
                    if not dry:
                        yt.videos().update(part="snippet", body={"id": vid, "snippet": body_sn}).execute()
                        cs["cta"].append(vid)
                    updated += 1
                except HttpError as e:
                    if "quota" in str(e).lower():
                        log("  오늘 할당량 끝 → 내일 이어서")
                        break
                    log(f"  설명란 수정 실패 ({title[:30]}): {str(e)[:160]}")
        if not dry:
            save_state(st)
    log(f"[{ch['name']}] 재생목록 추가 {added}개, 설명란 구독 문구 {updated}개" + (" (dry, 실제 변경 없음)" if dry else ""))


def fix_news_channel_name(dry):
    cfg = BASE / "config.py"
    if not cfg.exists():
        return
    txt = cfg.read_text(encoding="utf-8")
    new = re.sub(r'^CHANNEL_NAME\s*=\s*"오늘뉴스 1분"', 'CHANNEL_NAME = "오늘의 1분 뉴스"', txt, flags=re.M)
    if new != txt:
        if not dry:
            (BASE / "config_before_growth.py").write_text(txt, encoding="utf-8")
            cfg.write_text(new, encoding="utf-8")
        log("뉴스 끝 화면 채널 이름 → '오늘의 1분 뉴스' (예전 파일: config_before_growth.py)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--only", choices=list(CHANNELS))
    a = ap.parse_args()
    keys = [a.only] if a.only else list(CHANNELS)
    if a.login:
        for k in keys:
            t = CHANNELS[k]["token"]
            if t.exists():
                t.unlink()
            try:
                get_youtube(k, interactive=True)
                print(f"OK: {CHANNELS[k]['name']} 로그인 완료")
            except Exception as e:
                print(f"실패: {e}")
        print("\n로그인 끝! 이제 growth_2_schedule_windows.bat 을 한 번 실행해 줘.")
        return
    log("성장 도우미 시작")
    fix_news_channel_name(a.dry)
    st = load_state()
    import traceback
    for k in keys:
        try:
            boost_channel(k, a.auto, a.dry, st)
        except Exception as e:
            log(f"[{CHANNELS[k]['name']}] 오류: {type(e).__name__}: {str(e)[:300]}")
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(traceback.format_exc() + "\n")
    log("성장 도우미 끝")


if __name__ == "__main__":
    main()
