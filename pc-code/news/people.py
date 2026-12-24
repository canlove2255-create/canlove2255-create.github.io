# -*- coding: utf-8 -*-
"""뉴스 관련 인물 사진을 위키백과/위키미디어 공용에서 찾아와.
자유 라이선스(CC BY, CC BY-SA, CC0, 퍼블릭 도메인, 공공누리 제1유형) 사진만 쓰고,
없으면 사진 없이 이름 카드로 나와. 받은 사진은 people_cache 폴더에 저장해서 다시 받지 않아."""
import html
import json
import re
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent
CACHE = BASE / "people_cache"
UA = {"User-Agent": "NewsShortsMaker/1.0 (personal desktop tool)"}
KO_API = "https://ko.wikipedia.org/w/api.php"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"


def _license_ok(name):
    n = (name or "").upper().replace("-", " ")
    if not n or " NC" in n or " ND" in n or "FAIR" in n or "NON FREE" in n:
        return False
    return (n.startswith("CC BY") or n.startswith("CC0") or "PUBLIC DOMAIN" in n
            or n.startswith("PD") or "KOGL TYPE 1" in n or "공공누리 제1유형" in name)


def _strip(htmltext):
    return html.unescape(re.sub(r"<[^>]+>", "", htmltext or "")).strip()


def _get(url, params):
    r = requests.get(url, params=dict(params, format="json", formatversion=2), headers=UA, timeout=20)
    r.raise_for_status()
    return r.json()


def _file_info(filename):
    for api in (COMMONS_API, KO_API):
        data = _get(api, {"action": "query", "titles": f"File:{filename}", "prop": "imageinfo",
                          "iiprop": "url|extmetadata", "iiurlwidth": 600})
        pages = data.get("query", {}).get("pages", [])
        if pages and pages[0].get("imageinfo"):
            ii = pages[0]["imageinfo"][0]
            meta = ii.get("extmetadata", {})
            return {"url": ii.get("thumburl") or ii.get("url"),
                    "license": _strip(meta.get("LicenseShortName", {}).get("value", "")),
                    "artist": _strip(meta.get("Artist", {}).get("value", ""))[:60],
                    "page": ii.get("descriptionurl", "")}
    return None


# 이름으로 찾을 때 첫 문단에 이 중 하나는 있어야 같은 사람으로 봄
ROLE_WORDS = {"정치": ("정치인", "국회의원", "장관", "대통령", "총리", "위원장", "대표", "의원", "시장", "도지사",
              "정당인", "법조인", "검사", "판사", "외교관", "관료", "공무원", "비서실장", "수석"),
              "증시": ("기업인", "경영인", "회장", "대표이사", "최고경영자", "CEO", "총재", "장관", "경제학자")}
GENERIC = {"후보자", "후보", "전", "현", "신임", "대표", "위원", "의원", "장관", "씨"}


def _find_title(p, category):
    """대본 wiki 가 비었을 때: 공인(정치·증시 뉴스)만, 이름+직책으로 위키백과 문서를 찾아 확인."""
    if category not in ROLE_WORDS:
        return ""
    name, role = p.get("name", "").strip(), p.get("role", "").strip()
    if len(name) < 2:
        return ""
    try:
        res = _get(KO_API, {"action": "query", "list": "search", "srsearch": f"{name} {role}".strip(),
                            "srlimit": 5, "srnamespace": 0})
        titles = [r["title"] for r in res.get("query", {}).get("search", [])
                  if r["title"] == name or r["title"].startswith(name + " (")]
        if not titles:
            return ""
        data = _get(KO_API, {"action": "query", "titles": "|".join(titles), "prop": "extracts|pageprops",
                             "exintro": 1, "explaintext": 1, "exchars": 600})
        words = set(ROLE_WORDS[category]) | {w for w in role.replace("·", " ").split() if len(w) >= 2 and w not in GENERIC}
        hits = []
        for pg in data.get("query", {}).get("pages", []):
            if "disambiguation" in (pg.get("pageprops") or {}):
                continue
            ext = pg.get("extract", "")
            if name in ext and any(w in ext for w in words):
                hits.append(pg["title"])
        if len(hits) == 1:                 # 딱 하나만 맞을 때만 (애매하면 사진 안 씀)
            return hits[0]
    except Exception as e:
        print(f"   ({name} 위키 문서 찾기 실패: {str(e)[:60]})")
    return ""


def fetch_person(p, category=""):
    """p = {"name", "role", "wiki"} → 같은 dict 에 img(경로 또는 None), credit 추가."""
    out = dict(p, img=None, credit="")
    title = (p.get("wiki") or "").strip()
    if not title:                        # 대본에 위키 제목이 없으면 이름+직책으로 확인된 문서만 씀 (동명이인 방지)
        title = _find_title(p, category)
        if not title:
            return out
    CACHE.mkdir(exist_ok=True)
    safe = re.sub(r'[\\/:*?"<>|]', "_", title)
    meta_f = CACHE / f"{safe}.json"
    if meta_f.exists():
        meta = json.loads(meta_f.read_text(encoding="utf-8"))
        img = CACHE / meta["img"] if meta.get("img") else None
        out.update(img=img if img and img.exists() else None, credit=meta.get("credit", ""))
        return out
    meta = {"img": None, "credit": ""}
    try:
        data = _get(KO_API, {"action": "query", "titles": title, "prop": "pageimages",
                             "piprop": "name", "redirects": 1})
        pages = data.get("query", {}).get("pages", [])
        fname = pages[0].get("pageimage") if pages else None
        info = _file_info(fname) if fname else None
        if info and info["url"] and _license_ok(info["license"]):
            r = requests.get(info["url"], headers=UA, timeout=30)
            r.raise_for_status()
            ext = ".png" if info["url"].lower().endswith(".png") else ".jpg"
            (CACHE / f"{safe}{ext}").write_bytes(r.content)
            meta["img"] = f"{safe}{ext}"
            who = info["artist"] or "Wikimedia Commons"
            meta["credit"] = f"사진: {who} / {info['license']} / Wikimedia Commons"
            meta["page"] = info["page"]
        elif info:
            print(f"   ({p['name']} 사진은 라이선스({info['license'] or '정보 없음'})가 맞지 않아서 이름 카드로 넣어)")
    except Exception as e:
        print(f"   ({p['name']} 사진을 못 찾아서 이름 카드로 넣어: {e})")
        return out                      # 연결 문제면 저장 안 하고 다음에 다시 시도
    meta_f.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    out.update(img=CACHE / meta["img"] if meta["img"] else None, credit=meta["credit"])
    return out


def fetch_people(story, limit=2):
    return [fetch_person(p, story.get("category", "")) for p in (story.get("people") or [])[:limit] if p.get("name")]
