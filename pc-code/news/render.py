# -*- coding: utf-8 -*-
"""뉴스 대본(JSON 한 개) → 세로 쇼츠 mp4.
그래픽은 코드로 그리고, 배경 사진은 자유 라이선스(위키미디어 커먼즈, Pexels)만, 증시는 추이 차트도 넣어."""
import math
import re
import subprocess
import sys
import wave
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import config
try:                                    # 옛날 config.py 라도 멈추지 않게
    import config_defaults
    config_defaults.fill(config)
except ImportError:
    pass

W, H, FPS = 1080, 1920, 30
SR = 24000
BASE = Path(__file__).resolve().parent

ACCENT = {"정치": (79, 124, 255), "화제": (255, 122, 69), "증시": (34, 197, 94)}
BG = (11, 16, 32)
WHITE = (245, 247, 252)
GREY = (150, 160, 185)

FONT_CANDIDATES = {
    True: [BASE / "fonts" / "bold.ttf", BASE / "fonts" / "bold.otf",
           "C:/Windows/Fonts/malgunbd.ttf",
           "/System/Library/Fonts/AppleSDGothicNeo.ttc",
           "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
           "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"],
    False: [BASE / "fonts" / "regular.ttf", BASE / "fonts" / "regular.otf",
            "C:/Windows/Fonts/malgun.ttf",
            "/System/Library/Fonts/AppleSDGothicNeo.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"],
}
_font_cache = {}


def font(size, bold=True):
    key = (size, bold)
    if key not in _font_cache:
        for p in FONT_CANDIDATES[bold]:
            if Path(p).exists():
                idx = 6 if str(p).endswith("AppleSDGothicNeo.ttc") and bold else 0
                try:
                    _font_cache[key] = ImageFont.truetype(str(p), size, index=idx)
                    break
                except OSError:
                    continue
        else:
            sys.exit("한글 글꼴을 못 찾았어. fonts 폴더에 bold.ttf, regular.ttf 를 넣어줘.")
    return _font_cache[key]


def has_batchim(word):
    ch = word.strip()[-1:] if word.strip() else ""
    if "가" <= ch <= "힣":
        return (ord(ch) - 0xAC00) % 28 != 0
    return False


def topic_particle(word):
    return f"{word}{'은' if has_batchim(word) else '는'}"


# ───────── AI 앵커 ─────────
_warned = set()


def anchor_for(story):
    key = config.ANCHOR_BY_CATEGORY.get(story["category"])
    if not key or key not in config.ANCHORS:
        return None
    a = dict(config.ANCHORS[key], key=key, img=None)
    for ext in ("png", "jpg", "jpeg", "webp"):
        p = BASE / "anchors" / f"{key}.{ext}"
        if p.exists():
            a["img"] = p
            break
    if not a["img"] and key not in _warned:
        print(f"   (anchors 폴더에 {key}.png 가 없어서 {a['name']} 사진 없이 만들어)")
        _warned.add(key)
    return a


def anchor_layer(anchor, accent):
    """왼쪽 아래 동그란 앵커 사진 + 'AI 앵커 서하' 이름표."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not anchor or not anchor["img"]:
        return None
    size = 190
    im = Image.open(anchor["img"]).convert("RGB")
    w, h = im.size
    side = min(w, h)
    top = 0 if h > w else (h - side) // 2       # 세로 사진이면 위쪽(얼굴) 기준으로 자르기
    im = im.crop(((w - side) // 2, top, (w - side) // 2 + side, top + side)).resize((size, size), Image.LANCZOS)
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    x, y = 70, H - 200 - size
    d = ImageDraw.Draw(lay)
    d.ellipse((x - 7, y - 7, x + size + 6, y + size + 6), fill=accent + (255,))
    lay.paste(im, (x, y), mask)
    f1, f2 = font(30, False), font(46)
    rounded(d, (x + size + 24, y + 48, x + size + 24 + max(d.textlength("AI 앵커", font=f1),
            d.textlength(anchor["name"], font=f2)) + 48, y + size - 40), 24, fill=(11, 16, 32, 200))
    d.text((x + size + 48, y + 58), "AI 앵커", font=f1, fill=GREY)
    d.text((x + size + 48, y + 92), anchor["name"], font=f2, fill=WHITE)
    return lay


# ───────── 배경 사진 ─────────
# 사고·범죄·재난 뉴스는 실제 현장처럼 보일 수 있어서 배경 사진을 아예 안 씀 (그래픽 배경)
SENSITIVE = ("사고", "사망", "숨져", "숨진", "참사", "화재", "폭발 사고", "폭발로", "붕괴", "추락", "살인", "흉기",
             "폭행", "피해자", "실종", "부상자", "다쳐", "재난", "지진", "산불", "익사", "차량 돌진")
# ('충돌'·'부상'·'불이'는 '여야 충돌', '급부상', '불이익'처럼 정치 기사에도 흔해서 뺌)
DEFAULT_PHOTO_QUERIES = {
    "정치": ["National Assembly Proceeding Hall", "National Assembly of South Korea plenary chamber",
            "Supreme Court of Korea", "Constitutional Court of Korea", "Government Complex Seoul",
            "Cheong Wa Dae", "Gwanghwamun Square", "Yeouido Seoul"],
    "증시": ["Korea Exchange building Yeouido", "Yeouido skyline", "stock market trading screen",
            "Seoul skyline", "Han River Seoul"],
    "화제": ["Seoul skyline", "Seoul cityscape", "Gwanghwamun Square", "Han River Seoul", "Namsan Seoul Tower"],
}
KEYWORD_PHOTO_QUERIES = [
    (("반도체", "하이닉스", "삼성전자"), "semiconductor wafer"),
    (("환율", "달러", "원화"), "South Korean won banknotes"),
    (("한국은행", "기준금리", "금리"), "Bank of Korea headquarters"),
    (("나스닥", "뉴욕", "미국 증시", "다우", "S&P", "엔비디아", "테슬라"), "New York Stock Exchange"),
    (("부동산", "아파트", "집값"), "apartment complex Seoul"),
    (("유가", "원유", "WTI"), "oil refinery"),
    (("비트코인", "가상자산", "코인"), "bitcoin"),
    (("수출", "무역", "관세"), "Busan port containers"),
    (("자동차", "현대차"), "car factory assembly line"),
    # ── 정치·사법 기관 (실제 건물 사진, 위키미디어 커먼즈) ──
    (("헌법재판소", "헌재", "탄핵", "위헌", "헌법소원"), ["Constitutional Court of Korea", "Constitutional Court of Korea building"]),
    (("대법원", "대법관", "대법원장", "사법부", "판결", "재판"), ["Supreme Court of Korea", "Supreme Court of Korea building Seocho"]),
    (("검찰", "검사", "검찰총장", "기소", "수사", "특검", "압수수색"), ["Supreme Prosecutors' Office of Korea", "Seoul Central District Prosecutors' Office"]),
    (("법원", "영장", "구속"), ["Seoul Central District Court", "Seoul High Court"]),
    (("법무부", "법무장관"), ["Government Complex Gwacheon"]),
    (("경찰", "경찰청"), ["Korean National Police Agency building"]),
    (("국회", "여야", "법안", "청문", "본회의", "국정감사", "예산안"), ["National Assembly Proceeding Hall",
                                                           "National Assembly of South Korea plenary chamber",
                                                           "National Assembly Library Korea"]),
    (("대통령", "대통령실", "청와대"), ["Cheong Wa Dae", "Cheong Wa Dae main building"]),
    (("정부", "국무회의", "장관", "총리"), ["Government Complex Seoul", "Government Complex Sejong"]),
    (("외교", "정상회담", "외교부"), ["Ministry of Foreign Affairs Korea building", "Government Complex Seoul"]),
    (("국방", "국방부", "북한"), ["Ministry of National Defense Korea", "Panmunjom"]),
    (("선거", "공천", "지방선거", "선관위", "총선", "대선"), ["ballot box election Korea", "National Election Commission Korea"]),
    (("민주당", "더불어민주당"), ["Democratic Party of Korea headquarters Yeouido"]),
    (("국민의힘",), ["People Power Party headquarters Yeouido"]),
    (("한파", "폭설", "대설"), "Seoul snow winter"),
]


def photo_queries(story):
    """장면에 쓸 사진 검색어 3묶음. 대본 photos(영어 검색어) → 키워드 → 종류별 기본."""
    text = " ".join([story.get("headline", ""), story.get("title", "")] + list(story.get("lines", [])))
    if any(w in text for w in SENSITIVE):
        # 사고·범죄·재난: 현장처럼 보일 수 있는 사진은 안 쓰고, 일반 도시 풍경 실사 자료사진만
        qs = ["Seoul skyline", "Seoul cityscape", "Han River Seoul", "Seoul city hall", "Namsan Seoul Tower"]
        return [qs[i:] for i in range(len(qs))]
    qs = [q for q in (story.get("photos") or []) if isinstance(q, str) and q.strip()]
    for words, q in KEYWORD_PHOTO_QUERIES:
        if any(w in text for w in words):
            for one in ([q] if isinstance(q, str) else q):
                if one not in qs:
                    qs.append(one)
    for q in DEFAULT_PHOTO_QUERIES.get(story.get("category"), DEFAULT_PHOTO_QUERIES["화제"]):
        if q not in qs:
            qs.append(q)
    # 사진 최대 5장: 각자 자기 검색어 먼저, 못 찾으면 뒤 검색어로
    return [qs[i:] for i in range(min(8, len(qs)))]


def get_photos(story):
    if not getattr(config, "USE_PHOTOS", True):
        return []
    qs = photo_queries(story)
    if not qs:
        return []
    # 장면 사진 칸: 뉴스 관련 장소·기관 사진 사이사이에 '그 뉴스 인물'의 실제 사진(위키미디어 자유 라이선스)을 끼움
    slots = [(q, (), True) for q in qs]
    if story.get("category") in ("정치", "증시") and qs and qs[0][0] != "Seoul skyline":
        k = 1
        for p in (story.get("people") or [])[:3]:
            en = (p.get("en") or "").strip()
            name = (p.get("name") or "").strip()
            wiki = re.sub(r"\s*\(.*\)$", "", (p.get("wiki") or "").strip())
            if not (en or name):
                continue
            pq = list(dict.fromkeys(x for x in (en, wiki, name) if x))
            must = list(dict.fromkeys(m for m in (en, wiki, name) if m and len(m) >= 2))              # 사진 제목·분류에 그 이름이 있어야 함 (다른 사람 방지)
            slots.insert(min(k, len(slots)), (pq, must, False))
            k += 2
    slots = slots[:8]
    found, seen = [], set()
    try:
        import photos
        for q, must, fallback in slots:
            try:
                ph = photos.find(q, prefer="commons", avoid=seen, must=must) if must else \
                    photos.find(q, prefer="commons", avoid=seen)
            except TypeError:                                  # 아주 옛 photos.py
                ph = photos.find(q, prefer="commons", avoid=seen)
            if not ph and fallback and hasattr(photos, "cached"):
                c = photos.cached(avoid=seen)
                ph = c[0] if c else None
                if ph:
                    photos._mark_used(ph["id"])
            if ph:
                seen.add(ph["id"])
                found.append(ph)
    except Exception as e:
        print(f"   (배경 사진 단계 일부 건너뜀: {e})")
    print(f"   배경 사진 {len(found)}장")
    return found


def photo_background(path, accent):
    """사진 → 화면보다 조금 큰 어두운 배경 (글자가 잘 보이게 위·아래 더 어둡게)."""
    BW, BH = W + 240, H + 240
    im = Image.open(path).convert("RGB")
    w, h = im.size
    s = max(BW / w, BH / h)
    im = im.resize((max(BW, int(w * s + 0.5)), max(BH, int(h * s + 0.5))), Image.LANCZOS)
    w, h = im.size
    im = im.crop(((w - BW) // 2, (h - BH) // 2, (w - BW) // 2 + BW, (h - BH) // 2 + BH))
    a = np.asarray(im, np.float32)
    y = np.linspace(0, 1, BH)[:, None, None]
    # 사진은 밝게(0.8) 보이고, 맨 위(머리글)·맨 아래(앵커·출처)만 살짝 어둡게. 글자는 카드 위에 올라가서 잘 보여
    shade = 0.80 - 0.35 * np.clip((0.14 - y) / 0.14, 0, 1) - 0.55 * np.clip((y - 0.74) / 0.22, 0, 1)
    tint = np.array(BG, np.float32) * 0.9 + np.array(accent, np.float32) * 0.1
    a = a * shade + tint * (1 - shade)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def photo_index(seg_i, n):
    return seg_i % n if n else None            # 장면마다 사진 바뀜


# ───────── 대본 → 장면 목록 ─────────
# 해설 카드 제목(대본 why_label) → 읽을 말. 매번 같은 틀로 보이지 않게 이야기에 맞는 것을 대본이 고름.
WHY_LABELS = {
    "왜 중요해?": "왜 중요할까요?",
    "비교해 보면": "비교해 보면 이렇습니다.",
    "갈리는 지점": "두 쪽이 갈리는 지점은 이렇습니다.",
    "숫자로 보면": "숫자로 보면 이렇습니다.",
    "다음 순서는": "다음 순서는 이렇습니다.",
}


def why_label(story):
    label = str(story.get("why_label") or "").strip()
    return label if label in WHY_LABELS else "왜 중요해?"


def build_segments(story):
    segs = []
    lines = [l.strip() for l in story["lines"] if l.strip()]
    segs.append({"kind": "hook", "say": lines[0], "text": lines[0]})
    for i, l in enumerate(lines[1:]):
        segs.append({"kind": "line", "say": l, "text": l,
                     "numbers": story.get("numbers") if i == 0 else None,
                     "chart": bool(story.get("_chart")) and i == (1 if len(lines) > 2 else 0)})
    if story.get("sides"):
        say = " ".join(f"{topic_particle(s['who'])} {s['says'].rstrip('.')}." for s in story["sides"])
        segs.append({"kind": "sides", "say": say, "sides": story["sides"]})
    if story.get("why"):
        segs.append({"kind": "why", "say": f"{WHY_LABELS[why_label(story)]} {story['why']}", "text": story["why"],
                     "label": why_label(story)})
    outro = "출처는 설명란에 있습니다."
    if story["category"] == "증시":
        outro += " 투자 권유가 아닌 정보 전달입니다."
    segs.append({"kind": "outro", "say": outro})
    return segs


# ───────── 그리기 도우미 ─────────
def wrap(draw, text, fnt, maxw):
    words, lines, cur = text.split(" "), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if draw.textlength(test, font=fnt) <= maxw:
            cur = test
            continue
        if cur:
            lines.append(cur)
        cur = ""
        for ch in w:                       # 한 단어가 너무 길면 글자 단위로
            if draw.textlength(cur + ch, font=fnt) > maxw and cur:
                lines.append(cur)
                cur = ""
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def text_block(draw, text, fnt, x, y, maxw, fill, gap=1.28, center=False):
    lines = wrap(draw, text, fnt, maxw)
    lh = int(fnt.size * gap)
    for i, ln in enumerate(lines):
        lx = x + (maxw - draw.textlength(ln, font=fnt)) / 2 if center else x
        draw.text((lx, y + i * lh), ln, font=fnt, fill=fill)
    return y + len(lines) * lh


def rounded(draw, box, r, fill, outline=None, width=0):
    draw.rounded_rectangle(box, r, fill=fill, outline=outline, width=width)


def make_background(accent):
    big = Image.new("RGB", (W + 400, H + 400), BG)
    glow = Image.new("RGB", big.size, (0, 0, 0))
    g = ImageDraw.Draw(glow)
    for (cx, cy, r, k) in [(250, 420, 520, 0.55), (1250, 1500, 620, 0.40), (900, 300, 300, 0.25)]:
        g.ellipse((cx - r, cy - r, cx + r, cy + r), fill=tuple(int(c * k) for c in accent))
    glow = glow.filter(ImageFilter.GaussianBlur(160))
    big = Image.fromarray(np.clip(np.asarray(big, np.int16) + np.asarray(glow, np.int16), 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(big)
    for x in range(0, big.width, 90):
        d.line((x, 0, x, big.height), fill=(22, 29, 52), width=1)
    for y in range(0, big.height, 90):
        d.line((0, y, big.width, y), fill=(22, 29, 52), width=1)
    return big


WEEK = "월화수목금토일"


def header(draw, story, accent):
    cat = story["category"]
    f = font(46)
    tw = draw.textlength(cat, font=f)
    rounded(draw, (70, 120, 70 + tw + 60, 196), 38, fill=accent)
    draw.text((100, 128), cat, font=f, fill=(255, 255, 255))
    now = datetime.now()
    date = f"{now.month}.{now.day} ({WEEK[now.weekday()]})"
    fd = font(40, False)
    dw = draw.textlength(date, font=fd)
    rounded(draw, (W - 70 - dw - 28, 122, W - 42, 194), 36, fill=(8, 12, 26, 190))
    draw.text((W - 70 - dw, 136), date, font=fd, fill=(205, 212, 230))


def footer(draw, story):
    f = font(30, False)
    txt = f"{config.CHANNEL_NAME} · {story.get('as_of', '')}"
    draw.text((70, H - 150), txt, font=f, fill=GREY)


def people_cards(d, lay, ppl, accent, y):
    """관련 인물 카드 (사진 또는 이름 첫 글자) 최대 2명."""
    n = len(ppl)
    cw = (W - 140 - 40 * (n - 1)) // n
    ph = 250
    for i, p in enumerate(ppl):
        x = 70 + i * (cw + 40)
        rounded(d, (x, y, x + cw, y + ph + 40), 30, fill=(20, 27, 50, 230), outline=accent + (255,), width=3)
        px, py, ps = x + 20, y + 20, min(ph, cw - 260)
        py = y + 20 + (ph - ps) // 2
        if p.get("img"):
            try:
                im = Image.open(p["img"]).convert("RGB")
                w, h = im.size
                side = min(w, h)
                top = 0 if h > w else (h - side) // 2
                im = im.crop(((w - side) // 2, top, (w - side) // 2 + side, top + side)).resize((ps, ps), Image.LANCZOS)
                m = Image.new("L", (ps, ps), 0)
                ImageDraw.Draw(m).rounded_rectangle((0, 0, ps - 1, ps - 1), 24, fill=255)
                lay.paste(im, (px, py), m)
            except Exception:
                p = dict(p, img=None)
        if not p.get("img"):
            ps = min(170, cw - 260)
            py = y + 20 + (ph - ps) // 2
            d.ellipse((px, py, px + ps, py + ps), fill=accent + (255,))
            ch = p["name"][:1]
            f = font(90)
            d.text((px + (ps - d.textlength(ch, font=f)) / 2, py + 30), ch, font=f, fill=(255, 255, 255))
        tx = px + ps + 24
        tw = x + cw - 20 - tx
        if tw < 140:                       # 칸이 좁으면 이름을 사진 아래로
            tx, tw = x + 20, cw - 40
        ty = y + 60
        text_block(d, p.get("name", ""), font(50), tx, ty, tw, WHITE)
        text_block(d, p.get("role", ""), font(36, False), tx, ty + 80, tw, GREY)
        if p.get("credit"):
            fc = font(20, False)
            line = wrap(d, p["credit"], fc, cw - 20)[0]
            d.text((x + 12, y + ph + 50), line, font=fc, fill=(120, 130, 155))


def person_in(text, story):
    """문장에 이름이 나오는 인물 중 사진 있는 사람."""
    for p in story.get("_people") or []:
        if p.get("img") and p.get("name") and (p["name"] in text or p["name"][:1] + " 후보" in text
                                               or p["name"][:1] + " 대표" in text or p["name"][:1] + " 장관" in text):
            return p
    return None


def person_badge(lay, d, p, accent, y):
    """사진(둥근 사각 300) + 이름·직책 카드."""
    ps = 300
    try:
        im = Image.open(p["img"]).convert("RGB")
    except Exception:
        return
    w, h = im.size
    side = min(w, h)
    top = 0 if h > w else (h - side) // 2
    im = im.crop(((w - side) // 2, top, (w - side) // 2 + side, top + side)).resize((ps, ps), Image.LANCZOS)
    x = 70
    rounded(d, (x - 10, y - 10, W - 60, y + ps + 10), 36, fill=(8, 12, 26, 210), outline=accent + (255,), width=3)
    m = Image.new("L", (ps, ps), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, ps - 1, ps - 1), 28, fill=255)
    lay.paste(im, (x, y), m)
    tx = x + ps + 36
    text_block(d, p.get("name", ""), font(64), tx, y + 70, W - 90 - tx, WHITE)
    text_block(d, p.get("role", ""), font(40, False), tx, y + 160, W - 90 - tx, GREY)
    if p.get("credit"):
        fc = font(18, False)
        d.text((x, y + ps + 14), wrap(d, p["credit"], fc, W - 160)[0], font=fc, fill=(150, 158, 180))


def layer_for(seg, story, accent):
    """장면마다 바뀌는 내용을 투명 레이어 한 장으로."""
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    k = seg["kind"]
    if k == "hook":
        ppl = [p for p in (story.get("_people") or []) if p.get("img")][:2]   # 실제 사진 있는 사람만
        top = 400 if ppl else 470
        fh, fs = font(104 if not ppl else 92), font(58 if not ppl else 52, False)
        nh = len(wrap(d, story["headline"], fh, W - 140))
        ns = len(wrap(d, seg["text"], fs, W - 140))
        bottom = top + nh * int(fh.size * 1.2) + 100 + ns * int(fs.size * 1.28) + 30
        rounded(d, (40, top - 40, W - 40, bottom), 44, fill=(8, 12, 26, 200))
        y = text_block(d, story["headline"], fh, 70, top, W - 140, WHITE, gap=1.2)
        d.rectangle((70, y + 30, 230, y + 42), fill=accent)
        y = text_block(d, seg["text"], fs, 70, y + 100, W - 140, (215, 222, 240))
        if ppl:
            people_cards(d, lay, ppl, accent, max(y + 50, 1040))
    elif k == "line":
        hl = wrap(d, story["headline"], font(54), W - 180)
        rounded(d, (50, 270, W - 50, 270 + len(hl) * 69 + 40), 30, fill=(8, 12, 26, 185))
        y = text_block(d, story["headline"], font(54), 90, 290, W - 180, (200, 208, 228))
        if seg.get("chart") and story.get("_chart"):
            cimg = story["_chart"]["img"]       # 차트는 render 에서 왼쪽→오른쪽으로 그려지듯 따로 붙임
            seg["_chart_pos"] = ((W - cimg.width) // 2, y + 60)
            ty = max(y + 60 + cimg.height + 90, 1080)
        elif seg.get("numbers"):
            ny = y + 70
            for n in seg["numbers"][:3]:
                rounded(d, (70, ny, W - 70, ny + 170), 34, fill=(20, 27, 50, 235),
                        outline=accent + (255,), width=3)
                d.text((115, ny + 28), n.get("label", ""), font=font(40, False), fill=GREY)
                d.text((115, ny + 78), n.get("value", ""), font=font(64), fill=WHITE)
                ch = n.get("change", "")
                col = (255, 92, 92) if ch.startswith("+") else (90, 150, 255) if ch.startswith("-") else WHITE
                fc = font(58)
                d.text((W - 115 - d.textlength(ch, font=fc), ny + 84), ch, font=fc, fill=col)
                ny += 200
            ty = max(ny + 40, 1080)
        else:
            ty = 760
            pp = person_in(seg["text"], story)
            if pp:                                   # 이 문장에 나오는 인물 사진을 크게
                person_badge(lay, d, pp, accent, 440)
                ty = 860
        n = len(wrap(d, seg["text"], font(76), W - 190))
        rounded(d, (50, ty - 50, W - 50, ty + n * int(76 * 1.32) + 40), 40, fill=(8, 12, 26, 205),
                outline=accent + (255,), width=3)
        text_block(d, seg["text"], font(76), 95, ty, W - 190, WHITE, gap=1.32)
    elif k == "sides":
        rounded(d, (40, 390, W - 40, 530), 40, fill=(8, 12, 26, 200))
        text_block(d, "입장은 이렇게 갈려요", font(70), 70, 420, W - 140, WHITE)
        y = 620
        for i, s in enumerate(seg["sides"][:3]):
            col = accent if i % 2 == 0 else (200, 205, 220)
            rounded(d, (70, y, W - 70, y + 330), 40, fill=(20, 27, 50, 235), outline=col + (255,), width=4)
            pp = person_in(s.get("who", ""), story)
            tx = 115
            if pp:                                   # 그 입장을 낸 사람 사진 (원형)
                try:
                    im = Image.open(pp["img"]).convert("RGB")
                    w0, h0 = im.size
                    sd = min(w0, h0)
                    top = 0 if h0 > w0 else (h0 - sd) // 2
                    im = im.crop(((w0 - sd) // 2, top, (w0 - sd) // 2 + sd, top + sd)).resize((150, 150), Image.LANCZOS)
                    m = Image.new("L", (150, 150), 0)
                    ImageDraw.Draw(m).ellipse((0, 0, 149, 149), fill=255)
                    d.ellipse((101, y + 31, 259, y + 189), fill=col + (255,))
                    lay.paste(im, (105, y + 35), m)
                    tx = 290
                except Exception:
                    pass
            d.text((tx, y + 40), s.get("who", ""), font=font(52), fill=col)
            text_block(d, s.get("says", ""), font(56 if tx == 115 else 50, False), tx, y + 125, W - 70 - 45 - tx, WHITE)
            y += 370
    elif k == "why":
        n = len(wrap(d, seg["text"], font(70), W - 250))
        rounded(d, (70, 560, W - 70, 840 + n * int(70 * 1.35)), 48, fill=(8, 12, 26, 215), outline=accent + (255,), width=4)
        d.text((125, 630), seg.get("label") or "왜 중요해?", font=font(66), fill=accent)
        text_block(d, seg["text"], font(70), 125, 780, W - 250, WHITE, gap=1.35)
    elif k == "outro":
        nsrc = len(story["sources"][:4])
        rounded(d, (40, 430, W - 40, 580 + nsrc * 86 + 40 + (140 if story["category"] == "증시" else 70)), 44,
                fill=(8, 12, 26, 205))
        d.text((70, 470), "출처", font=font(64), fill=accent)
        y = 580
        for s in story["sources"][:4]:
            d.text((70, y), "· " + s.get("outlet", ""), font=font(56, False), fill=WHITE)
            y += 86
        y += 40
        d.text((70, y), "기사 링크는 설명란에 있어요", font=font(44, False), fill=GREY)
        if story["category"] == "증시":
            d.text((70, y + 70), "투자 권유가 아닌 정보 전달입니다", font=font(44, False), fill=GREY)
        rounded(d, (70, 1420, W - 70, 1600), 50, fill=accent)
        t = f"{config.CHANNEL_NAME} 구독"
        ft = font(64)
        d.text(((W - d.textlength(t, font=ft)) / 2, 1468), t, font=ft, fill=(255, 255, 255))
    return lay


# ───────── 오디오 ─────────
def make_bgm(n, accent_seed=0):
    """경쾌한 뉴스 배경음: 패드 + 통통 튀는 아르페지오 + 가벼운 비트 (직접 합성, 저작권 없음)."""
    if getattr(config, "BGM_STYLE", "upbeat") == "calm":
        return make_pad(n, accent_seed)
    t = np.arange(n) / SR
    bpm = 104
    beat = 60 / bpm
    out = make_pad(n, accent_seed) * 0.55
    chords = [(220.0, 261.63, 329.63), (196.0, 246.94, 293.66),
              (174.61, 220.0, 261.63), (196.0, 246.94, 329.63)]
    nb = int(n / SR / beat * 2) + 1                       # 8분음표마다
    pl = int(beat / 2 * SR)
    tt = np.arange(pl) / SR
    for k in range(nb):
        a = int(k * beat / 2 * SR)
        if a >= n:
            break
        ch = chords[(int(k * beat / 2 / 4) + accent_seed) % 4]
        f = ch[[0, 1, 2, 1][k % 4]] * 2
        note = (np.sin(2 * np.pi * f * tt) + 0.25 * np.sin(4 * np.pi * f * tt)) * np.exp(-tt * 9) * 0.22
        if k % 2 == 0:                                     # 킥 (4분음표)
            kf = 110 * np.exp(-tt * 18) + 45
            note += np.sin(2 * np.pi * np.cumsum(kf) / SR) * np.exp(-tt * 14) * (0.55 if k % 4 == 0 else 0.3)
        else:                                              # 하이햇 느낌
            note += np.random.default_rng(k).standard_normal(pl) * np.exp(-tt * 70) * 0.06
        m = min(pl, n - a)
        out[a:a + m] += note[:m].astype(np.float32)
    out /= np.max(np.abs(out)) + 1e-9
    return out * 0.075


def make_pad(n, accent_seed=0):
    """잔잔한 패드 배경음 (직접 합성, 저작권 없음)."""
    t = np.arange(n) / SR
    chords = [(220.0, 261.63, 329.63), (196.0, 246.94, 293.66),
              (174.61, 220.0, 261.63), (196.0, 246.94, 329.63)]
    out = np.zeros(n, np.float32)
    seg = int(SR * 4)
    for i in range(0, n, seg):
        f = chords[(i // seg + accent_seed) % 4]
        tt = t[i:i + seg] - t[i]
        env = np.minimum(1, tt / 0.8) * np.minimum(1, (4 - tt) / 0.8)
        s = sum(np.sin(2 * np.pi * fr * tt) + 0.3 * np.sin(2 * np.pi * fr * 2 * tt) for fr in f)
        out[i:i + seg] += (s * env).astype(np.float32)[: len(out[i:i + seg])]
    out /= np.max(np.abs(out)) + 1e-9
    return out * 0.06


def tick(n_total, at, sr=SR):
    n = int(0.08 * sr)
    t = np.arange(n) / sr
    s = np.sin(2 * np.pi * 1400 * t) * np.exp(-t * 60) * 0.12
    out = np.zeros(n_total, np.float32)
    a = int(at * sr)
    out[a:a + n] += s[: max(0, min(n, n_total - a))]
    return out


def build_audio(segs, speak, voice=None):
    pad_before, pad_after = 0.15, 0.30
    clips, t = [], 0.4
    for s in segs:
        v = speak(s["say"], voice) if voice else speak(s["say"])
        s["start"] = t
        s["voice_at"] = t + pad_before
        s["dur"] = pad_before + len(v) / SR + pad_after
        clips.append((s["voice_at"], v))
        t += s["dur"]
    total = t + 0.8
    n = int(total * SR)
    voice = np.zeros(n, np.float32)
    for at, v in clips:
        a = int(at * SR)
        voice[a:a + len(v)] += v[: n - a]
    mix = voice + make_bgm(n)
    for s in segs:
        mix += tick(n, s["start"])
    mix = np.clip(mix, -1, 1)
    return mix, total


def write_wav(path, x):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def ffmpeg_exe():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


# ───────── 영상 ─────────
def credit_layer(ph):
    lay = Image.new("RGBA", (W, 60), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    f = font(22, False)
    txt = "자료사진 · " + ph.get("credit_ko", "")
    line = wrap(d, txt, f, W - 140)[0]
    d.text((70, 18), line, font=f, fill=(185, 192, 210, 230))
    return lay


def _pan(pb, t, k, lt=0.0):
    """천천히 다가가는 줌 + 살짝 흐르는 움직임 (장면 시작 후 lt초)."""
    z = 1.0 + min(lt, 8) * 0.012                         # 8초 동안 약 10% 확대
    bw, bh = int((W + 240) / z), int((H + 240) / z)
    dx = (1 if k % 2 == 0 else -1) * min(lt, 8) * 6
    cx = (W + 240) / 2 + dx
    cy = (H + 240) / 2 + 40 * math.sin(t / 7)
    x0 = int(min(max(cx - bw / 2, 0), W + 240 - bw))
    y0 = int(min(max(cy - bh / 2, 0), H + 240 - bh))
    return pb.crop((x0, y0, x0 + bw, y0 + bh)).resize((W, H), Image.BILINEAR)


def photo_frame(pbgs, segs, si, t):
    n = len(pbgs)
    k = photo_index(si, n)
    st = segs[si].get("start", t - 1.0)
    img = _pan(pbgs[k][0], t, k, t - st)
    if si > 0 and photo_index(si - 1, n) != k and t - st < 0.4:      # 사진 바뀔 때 0.4초 겹쳐 넘기기
        kp = photo_index(si - 1, n)
        pst = segs[si - 1].get("start", st - 3)
        img = Image.blend(_pan(pbgs[kp][0], t, kp, t - pst), img, (t - st) / 0.4)
    frame = img.convert("RGBA")
    frame.alpha_composite(pbgs[k][1], (0, H - 118))
    return frame


def render(story, out_path, speak):
    out_path = Path(out_path)
    accent = ACCENT.get(story["category"], (79, 124, 255))
    segs = build_segments(story)
    try:
        import people
        story["_people"] = people.fetch_people(story, limit=3)
    except Exception as e:
        print(f"   (관련 인물 사진 단계 건너뜀: {e})")
        story["_people"] = []
    story["_photos"] = get_photos(story)
    try:
        import charts
        story["_chart"] = charts.make_chart(story, font)
    except Exception as e:
        print(f"   (차트 단계 건너뜀: {e})")
        story["_chart"] = None
    segs = build_segments(story)                 # 차트가 생겼으면 장면에 반영
    anchor = anchor_for(story)
    audio, total = build_audio(segs, speak, anchor["voice"] if anchor else None)
    wav = out_path.with_suffix(".wav")
    write_wav(wav, audio)

    bg = make_background(accent)
    pbgs = []
    for ph in story["_photos"]:
        try:
            pbgs.append((photo_background(ph["path"], accent), credit_layer(ph)))
        except Exception as e:
            print(f"   (사진 하나 못 열어서 건너뜀: {e})")
    chrome = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(chrome)
    header(cd, story, accent)
    footer(cd, story)
    layers = [layer_for(s, story, accent) for s in segs]
    chart = story.get("_chart")
    alay = anchor_layer(anchor, accent)

    cmd = [ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(wav),
           "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nframes = int(total * FPS)
    si = 0
    for f in range(nframes):
        t = f / FPS
        while si + 1 < len(segs) and t >= segs[si + 1]["start"]:
            si += 1
        if pbgs:
            frame = photo_frame(pbgs, segs, si, t)
        else:
            ox = int(200 + 140 * math.sin(t / 7))
            oy = int(200 + 140 * math.cos(t / 9))
            frame = bg.crop((ox, oy, ox + W, oy + H)).convert("RGBA")
        frame.alpha_composite(chrome)
        if alay is not None and segs[si]["kind"] != "outro" and not (
                segs[si]["kind"] == "sides" and len(segs[si]["sides"]) >= 3):     # 입장 카드 3개면 앵커가 가려서 숨김
            frame.alpha_composite(alay)
        # 장면 들어올 때 0.35초 동안 아래에서 살짝 올라오며 나타남
        p = min(1.0, (t - segs[si]["start"]) / 0.35)
        e = 1 - (1 - p) ** 3
        lay = layers[si]
        if e < 1:
            lay = lay.copy()
            lay.putalpha(lay.getchannel("A").point(lambda a: int(a * e)))
            frame.alpha_composite(lay, (0, int((1 - e) * 40)))
        else:
            frame.alpha_composite(lay)
        if chart and segs[si].get("_chart_pos"):
            cp = min(1.0, max(0.0, (t - segs[si]["start"] - 0.2) / 1.2))   # 1.2초 동안 그려지듯
            cp = 1 - (1 - cp) ** 2
            cw = int(chart["img"].width * cp)
            if cw > 0:
                frame.alpha_composite(chart["img"].crop((0, 0, cw, chart["img"].height)), segs[si]["_chart_pos"])
        # 진행 막대
        d = ImageDraw.Draw(frame)
        d.rectangle((0, H - 18, W, H), fill=(30, 38, 64))
        d.rectangle((0, H - 18, int(W * t / total), H), fill=accent)
        proc.stdin.write(frame.convert("RGB").tobytes())
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg 가 영상을 못 만들었어.")
    wav.unlink(missing_ok=True)
    return total


def still(story, t_index, out_png):
    """미리보기 그림 한 장 (장면 번호)."""
    accent = ACCENT.get(story["category"], (79, 124, 255))
    segs = build_segments(story)
    if story.get("_chart"):
        segs = build_segments(story)
    if story.get("_photos"):
        pbgs = [(photo_background(p["path"], accent), credit_layer(p)) for p in story["_photos"]]
        frame = photo_frame(pbgs, segs, t_index, 1.0)
    else:
        frame = make_background(accent).crop((200, 200, 200 + W, 200 + H)).convert("RGBA")
    c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    cd = ImageDraw.Draw(c)
    header(cd, story, accent)
    footer(cd, story)
    frame.alpha_composite(c)
    al = anchor_layer(anchor_for(story), accent)
    if al is not None and segs[t_index]["kind"] != "outro" and not (
            segs[t_index]["kind"] == "sides" and len(segs[t_index]["sides"]) >= 3):
        frame.alpha_composite(al)
    frame.alpha_composite(layer_for(segs[t_index], story, accent))
    if story.get("_chart") and segs[t_index].get("_chart_pos"):
        frame.alpha_composite(story["_chart"]["img"], segs[t_index]["_chart_pos"])
    frame.convert("RGB").save(out_png)
