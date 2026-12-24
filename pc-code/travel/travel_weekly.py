# -*- coding: utf-8 -*-
"""
Korea Travel Hacks - 가로 롱폼 (5~8분) 자동 제작 + 예약 업로드. 토요일 = 이번 주 관광지 모음, 수요일 = 실용 가이드.

  1) 토요일 새벽 Claude 예약 작업이 이번 주 여행 쇼츠(Korea Spots + Daegu) 대본과 성과 메모를 보고
     주간 대본(travel-scripts/weekly/날짜.json)을 GitHub에 올려 (무료, 자동학습: 순서·제목·공개 시간 실험).
  2) 이 프로그램이 대본을 받아 → Kokoro AI 음성 + 그 장소 실제 사진(위키미디어·Pexels)으로
     1920x1080 가로 영상 + 썸네일 → 여행 채널에 예약 업로드 (기본 토요일 21:00 KST).
     대본이 없으면 이번 주 쇼츠 대본으로 직접 만들어서라도 올림 (멈추지 않게).
  3) 설명란: 챕터 타임스탬프, 그 주 쇼츠 링크, 제휴 링크, 사진 출처, AI 음성 표시.

사용법 (여행 업로더 폴더 = travel_auto.py 있는 곳):
  python travel_weekly.py --test        샘플 대본 + 가짜 음성으로 영상만 (업로드 안 함, 빠른 확인)
  python travel_weekly.py --test --voice  샘플 대본 + 진짜 AI 음성
  python travel_weekly.py --no-upload   진짜 이번 주 대본으로 영상까지만
  python travel_weekly.py --auto        자동 실행 (작업 스케줄러 / selfheal 용)
  python travel_weekly.py --date 2026-12-26   그 토요일 것으로
"""
import sys

if sys.version_info < (3, 9):
    print("파이썬 3.9 이상이 필요해.")
    sys.exit(1)

import argparse
import csv
import json
import re
import shutil
import time
import traceback
from datetime import date as Date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))

# ───────── 설정 (기본값) ─────────
# 옛 travel_auto.py 에 없는 설정은 전부 여기 기본값으로 채워서 써 (없는 설정 때문에 멈추는 일 없게).
# 바꾸고 싶으면 이 폴더에 travel_weekly_settings.json 을 만들어 {"PUBLISH_TIME": "20:00"} 처럼 적으면 그게 우선.
DEFAULTS = {
    "TIMEZONE": "Asia/Seoul",
    "GITHUB_REPO": "canlove2255-create/canlove2255-create.github.io",
    "BRANCH_PREFIX": "claude/",
    "WEEKLY_DIR": "travel-scripts/weekly",
    "WEEKDAY": 5,                    # 토요일 (월=0) 관광지 모음
    "GUIDE_WEEKDAY": 2,              # 수요일 실용 가이드 (대본 kind="guide"). 끄려면 -1
    # 긴 영상 설명란에 바로 넣는 링크. 대본의 links 에 적힌 것만, 적힌 순서로 (links 가 아예 없으면 esim, arex).
    "LINKS": {
        "esim": ("Korea eSIM (data from day 1)", "https://airalo.tpk.lv/gM2SNoGa"),
        "arex": ("Airport train to Seoul (AREX)", "https://klook.tpk.lv/8tchX7BE"),
        "pickup": ("Airport pickup", "https://klook.tpk.lv/8r7BAaQH"),
        "food": ("Seoul food tour", "https://klook.tpk.lv/nbRWS2rh"),
        "night": ("Seoul night tour", "https://klook.tpk.lv/L4tEb6KJ"),
    },
    "STAY_LINE": ("Staying in Daegu? ENON STAY is run by my family (full disclosure): "
                  "https://www.airbnb.com/rooms/1504139761878869505"),
    "PUBLISH_TIME": "21:00",         # KST. 대본의 publish_time 이 있으면 그게 우선 (자동학습)
    "WAIT_MINUTES": 0,               # 대본 기다리는 시간 (없으면 쇼츠 대본으로 직접 만듦)
    "MAX_SPOTS": 8,
    "MIN_SPOTS": 3,
    "PHOTOS_PER_SPOT": 5,
    "VOICE": "af_heart",
    "SPEED": 1.05,
    "CATEGORY_ID": "19",             # Travel & Events
    "FIRST_PRIVATE": False,          # True 면 첫 영상만 비공개로 올림
    "AI_DISCLOSURE": True,
    "DESC_FIRST_LINE": ("Korea travel essentials (eSIM, airport train, tours): https://linktr.ee/koreatravelhacks.tips "
                        "Some are affiliate links; I may earn a commission at no extra cost to you."),
    "DESC_AI_LINE": "The voice is AI-generated. Photos are free-licensed Wikimedia Commons / Pexels images "
                    "(credits below).",
    "TAGS_COMMON": ["korea travel", "south korea", "things to do in korea", "korea travel guide",
                    "korea itinerary", "daegu", "visit korea", "korea trip"],
}


def _load_settings():
    s = dict(DEFAULTS)
    try:
        import travel_auto as TA            # 여행 쇼츠 설정 중 같은 이름이 있으면 그 값
        for k in ("GITHUB_REPO", "VOICE"):
            if hasattr(TA, k) and getattr(TA, k):
                s[k] = getattr(TA, k)
    except Exception:
        pass
    f = BASE / "travel_weekly_settings.json"
    if f.exists():
        try:
            s.update(json.loads(f.read_text(encoding="utf-8-sig")))
        except Exception as e:
            print(f"   (travel_weekly_settings.json 을 못 읽어서 기본값으로: {e})")
    return s


S = _load_settings()
TZ = ZoneInfo(S["TIMEZONE"])
OUT = BASE / "weekly-videos"
HISTORY = BASE / "travel_weekly_history.csv"
HFIELDS = ["date", "title", "file", "minutes", "spots", "status", "publish_at", "video_id", "source", "experiment"]
LOG = BASE / "travel_weekly_log.txt"


def log(msg):
    line = f"[{datetime.now(TZ):%Y-%m-%d %H:%M}] {msg}"
    print(line, flush=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def notify(msg):
    try:
        import travel_auto as TA
        if hasattr(TA, "notify"):
            return TA.notify(msg)
    except Exception:
        pass
    print(msg)


def history():
    if not HISTORY.exists():
        return []
    with open(HISTORY, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def add_history(row):
    new = not HISTORY.exists()
    with open(HISTORY, "a", encoding="utf-8-sig" if new else "utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=HFIELDS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def week_date(arg=None):
    """이번 영상 날짜 = 오늘이 가이드 요일(수)이면 오늘, 아니면 가장 최근 토요일(오늘이 토요일이면 오늘)."""
    if arg:
        return datetime.strptime(arg, "%Y-%m-%d").date()
    today = datetime.now(TZ).date()
    if today.weekday() == int(S["GUIDE_WEEKDAY"]):
        return today
    return today - timedelta(days=(today.weekday() - int(S["WEEKDAY"])) % 7)


# ───────── 대본 받기 ─────────
def _branches():
    import requests
    names = []
    for page in range(1, 11):
        r = requests.get(f"https://api.github.com/repos/{S['GITHUB_REPO']}/branches",
                         params={"per_page": 100, "page": page}, timeout=30)
        if r.status_code != 200:
            break
        batch = [b["name"] for b in r.json()]
        names += batch
        if len(batch) < 100:
            break
    return ["main"] + [n for n in reversed(names) if n.startswith(S["BRANCH_PREFIX"])]


def fetch_weekly(d, wait_minutes=0):
    local = BASE / S["WEEKLY_DIR"] / f"{d}.json"
    if local.exists():
        return json.loads(local.read_text(encoding="utf-8-sig")), "local"
    import requests
    path = f"{S['WEEKLY_DIR']}/{d}.json"
    waited = 0
    while True:
        why = "아직 없음"
        try:
            try:
                branches = _branches()
            except Exception as e:
                branches = ["main"]
                why = f"브랜치 목록 못 받음({e}) / 아직 없음"
            for b in branches:
                try:
                    r = requests.get(f"https://raw.githubusercontent.com/{S['GITHUB_REPO']}/{b}/{path}",
                                     params={"t": int(time.time())}, timeout=30)
                except Exception:
                    continue
                if r.status_code == 200:
                    try:
                        data = r.json()
                    except ValueError:
                        continue
                    if data.get("chapters"):
                        local.parent.mkdir(parents=True, exist_ok=True)
                        local.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
                        return data, b
        except Exception as e:
            why = f"연결 문제: {e}"
        if waited >= wait_minutes:
            log(f"긴 영상 대본 없음 ({why})")
            return None, why
        print(f"   주간 대본 기다리는 중... ({waited}분)")
        time.sleep(300)
        waited += 5


CTA = re.compile(r"^(save this|follow|subscribe|like and|share this)", re.I)
FACTY = re.compile(r"[₩$€]|\d|exit|line \d|station|free|open|hours?|min", re.I)


def _say(scene):
    return (scene.get("say") or scene.get("text") or "").strip()


def build_from_shorts(d):
    """주간 대본이 없을 때: 그 주(지난 토~금) 쇼츠 대본으로 주간 대본을 만들어. 사람 손 없이도 매주 올라가게."""
    import travel_auto as TA
    spots, seen = [], set()
    for k in range(7, 0, -1):
        day = f"{d - timedelta(days=k):%Y-%m-%d}"
        try:
            data = TA.fetch_day(day)
        except Exception as e:
            print(f"   ({day} 쇼츠 대본 못 받음: {e})")
            data = None
        for tip in (data or {}).get("tips", []):
            place = (tip.get("place") or "").strip()
            if str(tip.get("topic", "spot")).lower() == "tip":     # 지하철·편의점 같은 실용 꿀팁은 관광지 모음에서 뺌
                continue
            if not place or place.lower() in seen:
                continue
            seen.add(place.lower())
            spots.append((day, tip))
    spots = spots[: int(S["MAX_SPOTS"])]
    if not spots:
        return None
    chapters = []
    for day, tip in spots:
        scenes = tip.get("scenes") or []
        lines, facts = [], []
        for sc in scenes:
            txt = (sc.get("text") or "").strip()
            if not txt or CTA.match(txt):
                continue
            lines.append({"text": txt, "say": _say(sc)})
            lab = (sc.get("label") or "").strip()
            if lab and FACTY.search(lab) and len(facts) < 2:
                facts.append({"label": "Tip", "value": lab})
        photos = []
        for sc in scenes:
            for q in sc.get("photos") or ([sc["photo"]] if sc.get("photo") else []):
                if q and q not in photos:
                    photos.append(q)
        chapters.append({"date": day, "id": str(tip.get("id", "")), "place": tip["place"],
                         "place_ko": tip.get("place_ko", ""), "region": tip.get("region", ""),
                         "series": tip.get("series", ""), "lines": lines, "facts": facts,
                         "photos": photos, "place_keywords": tip.get("place_keywords") or []})
    wk = {"date": f"{d}", "chapters": chapters, "_auto": True,
          "experiment": "auto-built from shorts (no weekly script)",
          "outro": ["That's this week's Korea spots.",
                    "Every spot was also a Short on this channel. The links are in the description.",
                    "Subscribe for a new Korea spot every day."]}
    auto_texts(wk, d, chapters)
    return wk


def auto_texts(wk, d, chapters):
    """쇼츠로 만든 주간 대본의 제목·소개 문장 (사진 없는 장소를 뺀 뒤 다시 부름)."""
    n = len(chapters)
    names = [c["place"] for c in chapters]
    regions = list(dict.fromkeys(c["region"] for c in chapters if c.get("region")))
    title = f"{n} Korea Spots This Week: {names[0]}" + (f", {names[1]} & More" if n > 1 else "")
    if len(title) > 88:
        title = f"{n} Korea Spots This Week: {names[0]} & More"
    first, last = d - timedelta(days=7), d - timedelta(days=1)
    span = (f"from {regions[0]} to {regions[-1]}" if len(regions) > 1 else f"in {regions[0]}") if regions else ""
    wk.update({
        "title": title + " | Korea Travel Guide" if len(title) < 76 else title,
        "screen_title": f"{n} Korea Spots This Week",
        "week_label": f"{first:%b} {first.day} - {last:%b} {last.day}",
        "thumb_text": [f"{n} KOREA SPOTS", "THIS WEEK"],
        "intro": [f"Here are {NUM_WORDS[n] if n <= 10 else n} places in Korea from this week{', ' + span if span else ''}.",
                  "For each one, you get how to get there and one tip that saves you time."],
        "description_lead": f"This week's Korea travel spots in one video: {', '.join(names)}. "
                            "How to get there, prices and the best time to go.",
        "tags": list(dict.fromkeys(names + regions))[:10],
    })


# ───────── 검사 ─────────
def words(wk):
    n = 0
    for part in [wk.get("intro") or [], wk.get("outro") or []] + [c.get("lines") or [] for c in wk["chapters"]]:
        for ln in part:
            n += len(str(ln.get("say") or ln.get("text") if isinstance(ln, dict) else ln).split())
    return n


def validate(wk):
    probs = []
    chs = wk.get("chapters") or []
    if not int(S["MIN_SPOTS"]) <= len(chs) <= 10:
        probs.append(f"장소 수가 이상함 ({len(chs)}개)")
    if not wk.get("title") or len(wk["title"]) > 100:
        probs.append("제목이 없거나 100자 넘음")
    for i, c in enumerate(chs, 1):
        if not c.get("place"):
            probs.append(f"{i}번 장소 이름 없음")
        if len(c.get("lines") or []) < 2:
            probs.append(f"{i}번 '{c.get('place', '')}': 문장이 너무 적음")
    if words(wk) < 250:
        probs.append(f"대본이 너무 짧음 ({words(wk)}단어)")
    return probs


# ───────── 사진 ─────────
GENERIC = {"park", "village", "culture", "cultural", "market", "temple", "street", "the", "of", "tower",
           "station", "mountain", "mt", "beach", "palace", "lake", "korea", "south", "city", "night",
           "alley", "road", "hill", "island", "traditional", "museum", "square", "bridge", "and", "old",
           "grand", "national", "folk", "food", "cable", "car", "observatory", "view", "garden", "pond"}


def place_keywords(c):
    if c.get("place_keywords"):
        return [k.lower() for k in c["place_keywords"]]
    region = (c.get("region") or "").lower()
    out = []
    for w in re.findall(r"[A-Za-z][A-Za-z'-]+", c.get("place") or ""):
        w = w.lower().strip("'")
        if len(w) >= 4 and w not in GENERIC and w != region and w not in out:
            out.append(w)
    ko = (c.get("place_ko") or "").strip()
    if ko:
        out += [ko, ko[:2]] if len(ko) > 2 else [ko]
    return out


def _find(photos, queries, avoid, must):
    try:
        return photos.find(queries, prefer="commons", avoid=avoid, must=must)
    except TypeError:                       # 옛 photos.py (must 없음)
        return photos.find(queries, "commons", avoid)


def pick_photos(c, seen):
    import photos
    must = place_keywords(c)
    qs = [q for q in (c.get("photos") or []) if q]
    qs += [q for q in [c.get("place"), f"{c.get('place', '')} {c.get('region', '')}".strip(), c.get("place_ko")]
           if q and q not in qs]
    got = []
    tries = 0
    while len(got) < int(S["PHOTOS_PER_SPOT"]) and tries < int(S["PHOTOS_PER_SPOT"]) + 2:
        tries += 1
        # 검색어를 돌려가며: 같은 검색어만 쓰면 비슷한 사진만 나와서
        order = qs[len(got) % max(1, len(qs)):] + qs[:len(got) % max(1, len(qs))]
        ph = _find(photos, order, seen, must)
        if not ph:
            break
        seen.add(ph["id"])
        got.append(ph)
    return got


# ───────── 음성 ─────────
def make_speak(fake=False):
    if fake:
        import numpy as np
        import soundfile as sf

        def speak(text, path):
            n = max(1, len(text.split()))
            sf.write(str(path), np.zeros(int(24000 * (0.4 + n * 0.36)), np.float32), 24000)
        return speak
    import travel_auto as TA
    if hasattr(TA, "VOICE"):
        TA.VOICE = S["VOICE"]
    if hasattr(TA, "SPEED"):
        TA.SPEED = float(S["SPEED"])
    return TA.speak


def _line(x):
    if isinstance(x, dict):
        t = str(x.get("text") or x.get("say") or "").strip()
        return t, str(x.get("say") or t).strip()
    return str(x).strip(), str(x).strip()


NUM_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


def card_say(c, k, n):
    """장 카드에서 읽을 말."""
    if c.get("say_title"):
        return c["say_title"]
    where = f", in {c['region']}" if c.get("region") and c["region"].lower() not in c["place"].lower() else ""
    if k == 1:
        return f"Number one. {c['place']}{where}."
    if k == n:
        return f"And finally, number {NUM_WORDS[k] if k <= 10 else k}. {c['place']}{where}."
    return f"Number {NUM_WORDS[k] if k <= 10 else k}. {c['place']}{where}."


def build_segments(wk, wd, speak):
    segs = []
    n = len(wk["_chapters"])

    def add(kind, ch, text, say):
        i = len(segs)
        wav = wd / f"s{i:03d}.wav"
        speak(say, wav)
        segs.append({"kind": kind, "ch": ch, "text": text, "wav": str(wav)})

    for x in (wk.get("intro") or [wk.get("screen_title") or "Here are this week's Korea spots."]):
        t, s = _line(x)
        if t:
            add("intro", None, t, s)
    for ci, c in enumerate(wk["_chapters"]):
        say = card_say(c, c["num"], n)
        add("card", ci, "", say)
        for x in c.get("lines") or []:
            t, s = _line(x)
            if t:
                add("line", ci, t, s)
        print(f"   음성 {ci + 1}/{n}: {c['place']}", flush=True)
    for x in wk.get("outro") or []:
        t, s = _line(x)
        if t:
            add("outro", None, t, s)
    return segs


# ───────── 설명란 ─────────
def ts(sec):
    sec = int(sec)
    return f"{sec // 60}:{sec % 60:02d}"


def shorts_links(wk):
    """그 주 쇼츠 링크 (travel_history.csv 에서). 롱폼 → 쇼츠, 쇼츠 → 채널로 서로 이어지게."""
    hist = []
    f = BASE / "travel_history.csv"
    if f.exists():
        try:
            with open(f, encoding="utf-8-sig", newline="") as fh:
                hist = [r for r in csv.DictReader(fh) if r.get("video_id")]
        except Exception:
            hist = []
    out = []
    for c in wk["_chapters"]:
        vid = ""
        for r in hist:
            if c.get("date") and c.get("id") and r.get("date") == c["date"] and str(r.get("id")) == str(c["id"]):
                vid = r["video_id"]
            elif not vid and c["place"].lower() in (r.get("title") or "").lower():
                vid = r["video_id"]
        if vid:
            out.append(f"{c['num']:02d} {c['place']}: https://youtube.com/shorts/{vid}")
    return out


def description(wk):
    parts = [S["DESC_FIRST_LINE"], (wk.get("description_lead") or "").strip()]
    picks = [S["LINKS"][k] for k in wk.get("links", ["esim", "arex"]) or [] if k in S["LINKS"]]
    if picks:
        parts.append("Affiliate links (I may earn a commission at no extra cost to you):\n"
                     + "\n".join(f"{name}: {url}" for name, url in picks))
    if shows_stay(wk):
        parts.append(S["STAY_LINE"])
    times = wk.get("_chapter_times") or []
    if len(times) >= 3:
        parts.append("\n".join(f"{ts(t)} {name}" for t, name in times))
    links = shorts_links(wk)
    if links:
        parts.append("Watch each spot as a Short:\n" + "\n".join(links))
    src = []
    for c in wk["_chapters"]:
        for u in (c.get("sources") or [])[:2]:
            u = u.get("url") if isinstance(u, dict) else u
            if u and str(u).startswith("http") and u not in src:
                src.append(u)
    if src:
        parts.append("Info checked with:\n" + "\n".join(src[:12]))
    parts.append(S["DESC_AI_LINE"] if S.get("AI_DISCLOSURE", True) else "")
    tags = "#koreatravel #southkorea #koreatrip " + " ".join(
        "#" + re.sub(r"[^A-Za-z0-9]", "", t).lower() for t in (wk.get("tags") or [])[:4] if re.sub(r"[^A-Za-z0-9]", "", t))
    head = "\n\n".join(p.strip() for p in parts if p and p.strip())
    room = 4900 - len(head) - len(tags) - 30
    cred = []
    for c in wk["_chapters"]:
        for p in c.get("_photos") or []:
            line = (p.get("credit_en") or "") + (f" ({p['page']})" if p.get("page") else "")
            if line.strip() and line not in cred:
                cred.append(line)
    ctext = ""
    for line in cred:
        if len(ctext) + len(line) + 1 > room - 60:
            ctext += "\n(more photo credits: Wikimedia Commons, free licenses)"
            break
        ctext += "\n" + line
    return (head + ("\n\nPhotos:" + ctext if ctext else "") + "\n\n" + tags)[:4990]


def build_tags(wk):
    tags = list(wk.get("tags") or []) + [c["place"] for c in wk["_chapters"]] + list(S["TAGS_COMMON"])
    out, used = [], 0
    for t in dict.fromkeys(str(t).lstrip("#").replace(",", " ").strip() for t in tags):
        if t and used + len(t) + 3 <= 480:
            out.append(t)
            used += len(t) + 3
    return out


def shows_stay(wk):
    """가족 운영 숙소 안내가 들어가는 영상인지 (설명란 줄 + 유료 프로모션 표시)."""
    return bool(wk.get("stay_link")) or any(str(c.get("region") or "").lower() == "daegu" for c in wk["_chapters"])


def publish_time(wk, d):
    t = str(wk.get("publish_time") or S["PUBLISH_TIME"])
    try:
        hh, mm = map(int, t.split(":"))
    except ValueError:
        hh, mm = map(int, str(DEFAULTS["PUBLISH_TIME"]).split(":"))
    when = datetime(d.year, d.month, d.day, hh, mm, tzinfo=TZ)
    return when if when > datetime.now(TZ) + timedelta(minutes=30) else None


def upload(youtube, mp4, wk, when, hold, thumb):
    from googleapiclient.errors import HttpError
    if shows_stay(wk):
        try:
            return _upload(youtube, mp4, wk, when, hold, thumb, True)
        except HttpError as e:
            if "paidproduct" not in str(e).lower().replace("_", ""):
                raise
            log("(유료 프로모션 표시를 유튜브가 안 받아서 표시 없이 올림)")
    return _upload(youtube, mp4, wk, when, hold, thumb, False)


def _upload(youtube, mp4, wk, when, hold, thumb, paid):
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload
    status = {"selfDeclaredMadeForKids": False, "containsSyntheticMedia": bool(S.get("AI_DISCLOSURE", True)),
              "embeddable": True, "license": "youtube"}
    if hold:
        status["privacyStatus"] = "private"
    elif when:
        status["privacyStatus"] = "private"
        status["publishAt"] = when.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    else:
        status["privacyStatus"] = "public"
    body = {"snippet": {"title": wk["title"].replace("<", "").replace(">", "")[:100],
                        "description": description(wk), "tags": build_tags(wk),
                        "categoryId": str(S["CATEGORY_ID"]), "defaultLanguage": "en",
                        "defaultAudioLanguage": "en"},
            "status": status}
    media = MediaFileUpload(str(mp4), chunksize=8 * 1024 * 1024, resumable=True)
    part = "snippet,status"
    if paid:
        body["paidProductPlacementDetails"] = {"hasPaidProductPlacement": True}
        part += ",paidProductPlacementDetails"
    req = youtube.videos().insert(part=part, body=body, media_body=media)
    resp, tries = None, 0
    while resp is None:
        try:
            st, resp = req.next_chunk()
            if st:
                print(f"   업로드 중... {int(st.progress() * 100)}%", flush=True)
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
            log(f"(썸네일은 못 넣음 - 채널 전화번호 인증 youtube.com/verify 가 필요할 수 있음: {str(e)[:120]})")
    return vid


# ───────── 실행 ─────────
def prepare(wk, wd):
    """장소마다 사진 찾기 (사진 0장인 장소는 빼고 번호 다시)."""
    seen, chs, dropped = set(), [], []
    for c in wk["chapters"][: int(S["MAX_SPOTS"]) + 2]:
        try:
            got = pick_photos(c, seen)
        except Exception as e:
            print(f"   ({c.get('place')} 사진 찾기 문제: {type(e).__name__}: {str(e)[:120]})")
            got = []
        if not got and wk.get("kind") != "guide":
            dropped.append(c.get("place", "?"))
            continue
        c = dict(c)
        c["photos_q"] = c.get("photos")
        c["photos"] = got
        c["_photos"] = got
        chs.append(c)
        print(f"   사진 {len(got)}장: {c['place']}", flush=True)
        if len(chs) >= int(S["MAX_SPOTS"]):
            break
    if wk.get("kind") == "guide":          # 가이드는 설명 순서가 중요 → 장을 빼지 않고 다른 장 사진을 빌려 씀
        pool = [p for c in chs for p in c["photos"]]
        if not pool:
            return [c.get("place", "?") for c in chs]
        for i, c in enumerate(chs):
            if not c["photos"]:
                c["photos"] = c["_photos"] = [pool[(i + j) % len(pool)] for j in range(min(3, len(pool)))]
    for k, c in enumerate(chs, 1):
        c["num"] = k
    n0, n = len(wk["chapters"]), len(chs)
    if n != n0:                            # 제목의 장소 수도 맞춤 ("7 Korea Spots" → "6 Korea Spots")
        pat = re.compile(rf"\b(Top\s+)?{n0}(\s+(?:Korea|Korean|Must|Best|Places|Spots|KOREA|PLACES|SPOTS))", re.I)
        for key in ("title", "screen_title"):
            if wk.get(key):
                wk[key] = pat.sub(lambda m: (m.group(1) or "") + str(n) + m.group(2), wk[key])
        if wk.get("thumb_text"):
            wk["thumb_text"] = [pat.sub(lambda m: (m.group(1) or "") + str(n) + m.group(2), str(x))
                                for x in wk["thumb_text"]]
        words_n = {3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight", 9: "Nine", 10: "Ten"}
        if n0 in words_n and n in words_n:
            wk["intro"] = [(x.replace(words_n[n0], words_n[n]).replace(words_n[n0].lower(), words_n[n].lower())
                            .replace(f" {n0} ", f" {n} ") if isinstance(x, str) else x) for x in wk.get("intro") or []]
    wk["_chapters"] = chs
    if wk.get("_auto") and chs:
        auto_texts(wk, datetime.strptime(wk["date"], "%Y-%m-%d").date(), chs)
    return dropped


def run(args):
    d = week_date(args.date)
    work = OUT / f"{d}"
    work.mkdir(parents=True, exist_ok=True)
    log(f"여행 주간 롱폼 시작 ({d})")

    if not (args.test or args.no_upload or args.file):
        done = [r for r in history() if r.get("date") == f"{d}" and r.get("status") in ("scheduled", "public", "held")]
        if done:
            log(f"{d} 주간 영상은 이미 올렸음 ({done[-1].get('video_id')}) → 끝")
            return

    source = "sample"
    if args.test:
        wk = json.loads((BASE / "travel_weekly_sample.json").read_text(encoding="utf-8"))
    elif args.file:
        wk, source = json.loads(Path(args.file).read_text(encoding="utf-8-sig")), "file"
    else:
        wk, source = fetch_weekly(d, int(S["WAIT_MINUTES"]) if args.auto else 0)
        if wk:
            log(f"주간 대본 받음 ({source})")
        elif d.weekday() == int(S["GUIDE_WEEKDAY"]):
            print("[RETRY_LATER] 수요일 가이드 대본이 아직 없음", flush=True)
            return
        else:
            log("이번 주 쇼츠 대본으로 직접 만듦")
            wk = build_from_shorts(d)
            source = "shorts"
            if not wk:
                log("이번 주 쇼츠 대본도 못 찾아서 이번 주는 건너뜀")
                return
    (work / "weekly_script.json").write_text(json.dumps(wk, ensure_ascii=False, indent=2), encoding="utf-8")
    probs = validate(wk)
    for p in probs:
        log(f"경고: {p}")

    dropped = prepare(wk, work)
    if dropped:
        log(f"사진을 못 찾아서 뺀 장소: {', '.join(dropped)}")
    if len(wk.get("_chapters") or []) < int(S["MIN_SPOTS"]):
        raise RuntimeError(f"사진 있는 장소가 {len(wk.get('_chapters') or [])}개뿐이라 영상을 못 만듦 (인터넷·위키미디어 확인)")

    import travel_weekly_render as R
    wd = work / "_voice"
    if wd.exists():
        shutil.rmtree(wd, ignore_errors=True)
    wd.mkdir(parents=True, exist_ok=True)
    speak = make_speak(fake=args.test and not args.voice)
    log(f"음성 만드는 중: {wk['title']} (장소 {len(wk['_chapters'])}곳)")
    segs = build_segments(wk, wd, speak)
    mp4 = work / "weekly.mp4"
    log("영상 만드는 중 (10~30분 걸릴 수 있어)")
    total, times = R.render(wk, segs, mp4, str(wd))
    wk["_chapter_times"] = times
    thumb = R.thumbnail(wk, str(work / "thumbnail.jpg"))
    (work / "description.txt").write_text(description(wk), encoding="utf-8")
    shutil.rmtree(wd, ignore_errors=True)
    log(f"영상 완성 {total / 60:.1f}분 → {mp4}")
    if total < 180:
        probs.append(f"영상이 너무 짧음 ({total / 60:.1f}분)")
    if args.test or args.no_upload:
        print(f"\n여기까지! 폴더: {work}")
        try:
            import os
            os.startfile(str(work))
        except Exception:
            pass
        return

    import travel_auto as TA
    try:
        youtube = TA.get_youtube(interactive=not args.auto)
    except SystemExit as e:
        raise RuntimeError(f"유튜브 채널 확인에서 멈춤: {e}")
    first = not any(r.get("status") in ("scheduled", "public", "held") for r in history())
    if first and S.get("FIRST_PRIVATE"):
        probs.append("첫 주간 영상이라 한 번 보고 공개해 줘")
    hold = bool(probs)
    when = None if hold else publish_time(wk, d)
    row = {"date": f"{d}", "title": wk["title"], "file": str(mp4.relative_to(BASE)), "minutes": f"{total / 60:.1f}",
           "spots": " | ".join(c["place"] for c in wk["_chapters"]), "status": "", "publish_at": "",
           "video_id": "", "source": source, "experiment": wk.get("experiment", "")}
    try:
        vid = upload(youtube, mp4, wk, when, hold, thumb)
    except Exception as e:
        row["status"] = "failed"
        add_history(row)
        raise RuntimeError(f"업로드 실패: {str(e)[:300]}")
    row.update(video_id=vid, status="held" if hold else "scheduled",
               publish_at="" if hold else (when or datetime.now(TZ)).strftime("%Y-%m-%d %H:%M"))
    add_history(row)
    (BASE / "travel_weekly_last.json").write_text(json.dumps(
        {k: v for k, v in row.items()} | {"chapters": [{"t": t, "name": n} for t, n in times]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    state = ("비공개 보관 (이유: " + ", ".join(probs) + ")") if hold else \
        (f"{when:%m/%d %H:%M} 공개 예약" if when else "바로 공개")
    log(f"[여행 채널] {state}: {wk['title']} https://youtu.be/{vid}")
    if hold:
        notify("여행 주간 영상을 비공개로 올렸어. 스튜디오에서 보고 괜찮으면 공개해 줘.\n" + ", ".join(probs)[:200])


def main():
    for st in (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--voice", action="store_true", help="--test 때 진짜 AI 음성")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--auto", action="store_true")
    ap.add_argument("--file")
    ap.add_argument("--date", help="YYYY-MM-DD (기본: 가장 최근 토요일)")
    args = ap.parse_args()
    code = 0
    try:
        run(args)
    except Exception as e:
        err = traceback.format_exc()
        (BASE / "travel_weekly_error_log.txt").write_text(f"{datetime.now(TZ):%Y-%m-%d %H:%M:%S}\n{err}",
                                                          encoding="utf-8")
        log(f"멈춤: {e}")
        print(err)
        if args.auto:
            notify(f"여행 주간 영상 자동 실행이 멈췄어: {str(e)[:150]}")
        code = 1
    if not args.auto:
        try:
            input("\n엔터를 누르면 창이 닫혀요...")
        except EOFError:
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
