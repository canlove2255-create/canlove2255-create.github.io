# -*- coding: utf-8 -*-
"""영상 배경·풍경 사진을 저작권 걱정 없는 곳에서만 찾아오는 모듈 (뉴스·여행 채널 공용).

  1) 위키미디어 커먼즈 - 키 필요 없음. CC BY / CC BY-SA / CC0 / 퍼블릭 도메인 / 공공누리 제1유형만 씀
  2) Pexels            - 무료 키가 있으면 같이 씀 (keys.txt 에 PEXELS_API_KEY=키). 상업 이용 무료

받은 사진은 photo_cache 폴더에 저장해서 같은 검색어는 다시 안 받아.
인터넷이 안 되거나 사진을 못 찾으면 None 을 돌려주고, 영상은 원래 그래픽 배경으로 만들어져.
"""
import hashlib
import html
import json
import os
import re
import time
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent
CACHE = BASE / "photo_cache"
# 위키미디어는 연락처(URL)가 들어간 User-Agent 를 요구함 (없으면 막힐 수 있음)
UA = {"User-Agent": "ShortsPhotoFetcher/1.1 (https://canlove2255-create.github.io/; personal desktop tool) "
                    "python-requests"}
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
PEXELS_API = "https://api.pexels.com/v1/search"

# 제목에 이런 말이 들어간 파일은 배경으로 안 씀 (로고·지도·도표·사고 현장 등)
BAD_WORDS = ("logo", "map", "diagram", "chart of", "flag", "coat of arms", "emblem", "seal of",
             "icon", "screenshot", "poster", "signature", "accident", "crash", "fire ", "disaster",
             "funeral", "protest", "victim", "corpse", "blood", "nude", "로고", "지도", "사고", "화재",
             "chaplain", "soldier", "army", "ceremony", "students visit", "meeting", "portrait", "selfie")


def _license_ok(name):
    n = (name or "").upper().replace("-", " ")
    if not n or " NC" in n or " ND" in n or "FAIR" in n or "NON FREE" in n:
        return False
    return (n.startswith("CC BY") or n.startswith("CC0") or "PUBLIC DOMAIN" in n
            or n.startswith("PD") or "KOGL TYPE 1" in n or "공공누리 제1유형" in (name or ""))


def _strip(t):
    return html.unescape(re.sub(r"<[^>]+>", "", t or "")).strip()


def _key(name):
    v = os.environ.get(name, "").strip()
    if v:
        return v
    f = BASE / "keys.txt"
    if f.exists():
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            if line.strip().startswith(name + "="):
                return line.split("=", 1)[1].strip()
    return ""


# ───────── 검색 ─────────
def _commons(query, n=40):
    params = {"action": "query", "format": "json", "formatversion": 2,
              "generator": "search", "gsrnamespace": 6, "gsrlimit": n,
              "gsrsearch": f"{query} filetype:bitmap filew:>1199",
              "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 1280}
    r = requests.get(COMMONS_API, params=params, headers=UA, timeout=20)
    r.raise_for_status()
    pages = sorted(r.json().get("query", {}).get("pages", []), key=lambda p: p.get("index", 99))
    out = []
    for p in pages:
        title = p.get("title", "")
        if any(b in title.lower() for b in BAD_WORDS):
            continue
        ii = (p.get("imageinfo") or [{}])[0]
        meta = ii.get("extmetadata", {})
        lic = _strip(meta.get("LicenseShortName", {}).get("value", ""))
        if not _license_ok(lic):
            continue
        cats = _strip(meta.get("Categories", {}).get("value", "")).lower()
        if any(b in cats for b in ("accident", "disaster", "logos", "maps of")):
            continue
        if ii.get("width", 0) < 1000 or ii.get("height", 0) < 700:
            continue
        artist = _strip(meta.get("Artist", {}).get("value", ""))[:50] or "Wikimedia Commons"
        out.append({"id": "c:" + title, "url": ii.get("thumburl") or ii.get("url"), "text": (title + " " + cats)[:600],
                    "credit_ko": f"사진: {artist} / {lic} / Wikimedia Commons",
                    "credit_en": f"Photo: {artist} / {lic} / Wikimedia Commons",
                    "page": ii.get("descriptionurl", ""), "source": "commons"})
    return out


_LIC_RE = re.compile(r"\{\{\s*(?:self\s*\|\s*)?((?:cc-by(?:-sa)?-\d\.\d(?:-[a-z]+)?)|cc-zero|pd-[a-z0-9-]+|kogl[^}|]*)", re.I)


def _wikitext_info(title):
    """파일 페이지 위키텍스트(action=raw)에서 라이선스·저자를 읽음. API가 막혔을 때 씀."""
    r = requests.get("https://commons.wikimedia.org/w/index.php",
                     params={"title": title, "action": "raw"}, headers=UA, timeout=20)
    r.raise_for_status()
    txt = r.text
    m = _LIC_RE.search(txt)
    if not m:
        return None
    raw = m.group(1).lower()
    lic = ""
    if raw.startswith("cc-by"):
        parts = raw.split("-")                       # cc-by-sa-4.0(-kr) -> CC BY-SA 4.0
        ver = next(x for x in parts if re.fullmatch(r"\d\.\d", x))
        lic = "CC " + "-".join(x.upper() for x in parts[1:parts.index(ver)]) + " " + ver
    elif raw == "cc-zero":
        lic = "CC0"
    elif raw.startswith("pd"):
        lic = "Public domain"
    elif "1" in raw:
        lic = "KOGL Type 1"
    if not _license_ok(lic):
        return None
    low = txt.lower()
    if any(b in low for b in ("[[category:accident", "[[category:disaster", "[[category:logos")):
        return None
    am = re.search(r"\|\s*author\s*=\s*(.+)", txt)
    author = am.group(1).strip() if am else ""
    author = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", author)     # [[User:X|X]] -> X
    author = re.sub(r"\[\S+\s+([^\]]+)\]", r"\1", author)                 # [url name] -> name
    author = re.sub(r"\{\{[^}]*\}\}|<[^>]+>|'{2,}", "", author).strip(" .|")
    cats = " ".join(re.findall(r"\[\[Category:([^\]|]+)", txt))
    return lic, (author[:50] or "Wikimedia Commons"), cats


def _commons_html(query, n=12):
    """API가 429 등으로 막혔을 때: 일반 검색 페이지에서 파일 이름을 찾고, 표준 크기(1280px) 썸네일을 씀."""
    from urllib.parse import quote, unquote
    r = requests.get("https://commons.wikimedia.org/w/index.php",
                     params={"search": query, "title": "Special:MediaSearch", "type": "image"},
                     headers=UA, timeout=20)
    r.raise_for_status()
    names = []
    pat = (r'"imageinfo":\[\{"size":\d+,"width":(\d+),"height":(\d+).*?'
           r'"descriptionurl":"https://commons\.wikimedia\.org/wiki/(File:[^"]+)"')
    for m in re.finditer(pat, r.text):
        if int(m.group(1)) < 1000 or int(m.group(2)) < 700:
            continue
        t = unquote(json.loads('"' + m.group(3) + '"')).replace("_", " ")
        if t not in names and re.search(r"\.(jpe?g|png|webp)$", t, re.I):
            names.append(t)
    out = []
    for title in names[:n]:
        if any(b in title.lower() for b in BAD_WORDS):
            continue
        try:
            time.sleep(0.5)                          # 위키미디어에 너무 빨리 묻지 않기
            info = _wikitext_info(title)
        except Exception:
            continue
        if not info:
            continue
        lic, artist, cats = info
        fn = title[5:].replace(" ", "_")
        md = hashlib.md5(fn.encode("utf-8")).hexdigest()
        q = quote(fn)
        url = f"https://upload.wikimedia.org/wikipedia/commons/thumb/{md[0]}/{md[:2]}/{q}/1280px-{q}"
        out.append({"id": "c:" + title, "url": url, "text": (title + " " + cats)[:600],
                    "credit_ko": f"사진: {artist} / {lic} / Wikimedia Commons",
                    "credit_en": f"Photo: {artist} / {lic} / Wikimedia Commons",
                    "page": "https://commons.wikimedia.org/wiki/" + quote(title.replace(" ", "_")),
                    "source": "commons"})
        if len(out) >= 8:
            break
    return out


def _pexels(query, n=12, orientation="portrait"):
    key = _key("PEXELS_API_KEY")
    if not key:
        return []
    r = requests.get(PEXELS_API, params={"query": query, "per_page": n, "orientation": orientation},
                     headers=dict(UA, Authorization=key), timeout=20)
    r.raise_for_status()
    out = []
    for p in r.json().get("photos", []):
        alt = (p.get("alt") or "").lower()
        if any(b in alt for b in BAD_WORDS):
            continue
        who = (p.get("photographer") or "Pexels")[:50]
        out.append({"id": f"p:{p['id']}", "url": p["src"].get("large2x") or p["src"]["original"],
                    "text": (alt + " " + (p.get("url") or "")).lower(),
                    "credit_ko": f"사진: {who} / Pexels", "credit_en": f"Photo: {who} / Pexels",
                    "page": p.get("url", ""), "source": "pexels"})
    return out


def _search(query, prefer):
    order = [_pexels, _commons] if prefer == "pexels" else [_commons, _pexels]
    found = []
    for fn in order:
        try:
            found += fn(query)
        except Exception as e:
            if fn is _commons:                       # API가 막히면(429 등) 일반 검색 페이지로 한 번 더
                try:
                    found += _commons_html(query)
                    continue
                except Exception as e2:
                    e = e2
            print(f"   (사진 검색 실패 '{query}' {fn.__name__.strip('_')}: {str(e)[:80]})")
    return found


# ───────── 캐시·사용 기록 ─────────
RECENT_DAYS = 10          # 최근 며칠 안에 쓴 사진은 다른 사진이 있으면 다시 안 씀
CACHE_DAYS = 7            # 검색 결과는 7일 지나면 새로 검색 (새로 올라온 사진도 쓰게)


def _today():
    import datetime
    return datetime.date.today()


def _used():
    """{"사진 id": {"n": 쓴 횟수, "last": "YYYY-MM-DD"}} (예전 형식 숫자도 읽음)"""
    f = CACHE / "used.json"
    try:
        raw = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return {k: (v if isinstance(v, dict) else {"n": int(v), "last": "2000-01-01"}) for k, v in raw.items()}


def _uses(u, pid):
    return (u.get(pid) or {}).get("n", 0)


def _recent(u, pid):
    import datetime
    last = (u.get(pid) or {}).get("last")
    if not last:
        return False
    try:
        return (_today() - datetime.date.fromisoformat(last)).days < RECENT_DAYS
    except ValueError:
        return False


def _mark_used(pid):
    u = _used()
    e = u.get(pid) or {"n": 0}
    u[pid] = {"n": e.get("n", 0) + 1, "last": _today().isoformat()}
    (CACHE / "used.json").write_text(json.dumps(u, ensure_ascii=False), encoding="utf-8")


def _candidates(query, prefer):
    h = hashlib.md5(f"{prefer}|{query}".encode("utf-8")).hexdigest()[:16]
    f = CACHE / f"q_{h}.json"
    if f.exists():
        old = json.loads(f.read_text(encoding="utf-8"))
        if time.time() - f.stat().st_mtime < CACHE_DAYS * 86400:
            return old
        try:
            new = _search(query, prefer)
        except Exception:
            new = []
        if not new:                        # 새로 못 찾으면 예전 결과 그대로
            return old
        f.write_text(json.dumps(new, ensure_ascii=False), encoding="utf-8")
        return new
    c = _search(query, prefer)
    if c:                                  # 못 찾았으면 저장 안 하고 다음에 다시 시도
        f.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
    return c


def _download(c):
    name = hashlib.md5(c["id"].encode("utf-8")).hexdigest()[:16] + ".jpg"
    p = CACHE / name
    if not p.exists():
        if "wikimedia.org" in c["url"]:
            time.sleep(1.5)                                    # 위키미디어 서버 예절: 천천히 받기
        url = c["url"]
        if "upload.wikimedia.org" in url and "/thumb/" in url:
            # 위키미디어는 2025년부터 정해진 썸네일 크기(1280 등)만 허용 → 예전에 저장된 1600px 주소도 1280으로
            url = re.sub(r"/(\d+)px-([^/]+)$", r"/1280px-\2", url)
        r = None
        for attempt in range(3):
            try:
                r = requests.get(url, headers=UA, timeout=40)
            except requests.exceptions.ConnectionError:
                if attempt == 2:
                    raise
                time.sleep(3 * (attempt + 1))                  # 인터넷이 잠깐 끊긴 경우 다시
                continue
            if r.status_code == 429 and attempt < 2:           # 너무 빨리 받으면 잠깐 쉬었다가
                time.sleep(5 * (attempt + 1))
                continue
            break
        if r.status_code != 200 and "/thumb/" in url:          # 썸네일이 안 되면 원본으로
            orig = url.replace("/thumb/", "/").rsplit("/", 1)[0]
            r = requests.get(orig, headers=UA, timeout=60)
        if r.status_code != 200:
            raise ValueError(f"HTTP {r.status_code} {r.text[:40].strip()!r} {url[:60]}")
        if len(r.content) < 20000:         # 너무 작은 건 깨진 파일로 보고 버림
            raise ValueError("too small")
        p.write_bytes(r.content)
    return p


def _matches(c, must):
    """must(장소 이름 조각) 중 하나라도 사진 제목·분류·설명에 들어 있어야 그 장소 사진으로 봄."""
    if not must:
        return True
    hay = ((c.get("text") or "") + " " + c.get("id", "")).lower().replace("_", " ")
    return any(m.lower() in hay for m in must if m)


def find(queries, prefer="commons", avoid=(), must=()):
    """검색어 목록을 순서대로 시도해서 사진 1장 → {"path", "credit_ko", "credit_en", "page", "id"} 또는 None.
    avoid 에 있는 id 는 건너뜀 (한 영상 안에서 같은 사진 반복 방지). 덜 쓴 사진을 먼저 고름."""
    CACHE.mkdir(exist_ok=True)
    used = _used()
    # 1차: 최근 RECENT_DAYS 일 안에 안 쓴 사진만 / 2차: 그래도 없으면 덜 쓴 순서로
    for fresh_only in (True, False):
        for q in queries:
            q = (q or "").strip()
            if not q:
                continue
            cands = [c for c in _candidates(q, prefer) if c["id"] not in avoid and _matches(c, must)]
            if fresh_only:
                cands = [c for c in cands if not _recent(used, c["id"])]
            cands.sort(key=lambda c: _uses(used, c["id"]))   # 정렬은 안정적이라 같은 횟수면 검색 순위대로
            for c in cands[:4]:
                try:
                    path = _download(c)
                except Exception as e:
                    print(f"   (사진 받기 실패: {type(e).__name__}: {str(e)[:140]})")
                    continue
                _mark_used(c["id"])
                return dict(c, path=path)
    return None


def cached(avoid=(), n=1):
    """인터넷·검색이 안 될 때: 전에 받아둔 실제 사진 중 덜 쓴 것 (사진 출처 정보 포함)."""
    if not CACHE.exists():
        return []
    used, out, seen = _used(), [], set(avoid)
    for f in sorted(CACHE.glob("q_*.json")):
        try:
            cands = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        for c in cands:
            name = hashlib.md5(c["id"].encode("utf-8")).hexdigest()[:16] + ".jpg"
            if c["id"] not in seen and (CACHE / name).exists():
                seen.add(c["id"])
                out.append(dict(c, path=CACHE / name))
    out.sort(key=lambda c: (_recent(used, c["id"]), _uses(used, c["id"])))
    return out[:n]


def find_many(query_lists, prefer="commons", always=False):
    """장면별 검색어 목록들 → 장면별 사진(또는 None) 목록. 같은 사진은 한 번만."""
    out, seen = [], set()
    for qs in query_lists:
        ph = find(qs, prefer, avoid=seen) if qs else None
        if not ph and always:                      # 못 찾으면 전에 받아둔 실제 사진으로
            c = cached(avoid=seen)
            ph = c[0] if c else None
            if ph:
                _mark_used(ph["id"])
        if ph:
            seen.add(ph["id"])
        out.append(ph)
    return out


def credits(photos, lang="ko"):
    """설명란용 출처 줄 (중복 제거)."""
    k = "credit_ko" if lang == "ko" else "credit_en"
    lines = []
    for p in photos:
        if p and p.get(k):
            line = p[k] + (f" ({p['page']})" if p.get("page") else "")
            if line not in lines:
                lines.append(line)
    return lines
