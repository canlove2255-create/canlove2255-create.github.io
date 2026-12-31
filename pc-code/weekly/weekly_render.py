# -*- coding: utf-8 -*-
"""주간 정리 롱폼(가로 16:9, 5~8분) 영상 만들기.
쇼츠용 render.py 의 글꼴·사진·배경음·인물 사진 기능을 그대로 빌려 써."""
import math
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import config
import render as R

W, H = 1920, 1080
FPS = 24
SR = R.SR
WHITE, GREY = R.WHITE, R.GREY
PANEL = (8, 12, 26)
DEFAULT_ANCHORS = {"seoha": {"name": "서하", "voice": "ko-KR-Neural2-A"},
                   "jion": {"name": "지온", "voice": "ko-KR-Neural2-C"}}
DEFAULT_BY_CAT = {"정치": "seoha", "화제": "seoha", "증시": "jion"}
ANCHORS = getattr(config, "ANCHORS", None) or DEFAULT_ANCHORS
BY_CAT = getattr(config, "ANCHOR_BY_CATEGORY", None) or DEFAULT_BY_CAT
CHANNEL = getattr(config, "CHANNEL_NAME", "오늘의 1분 뉴스")


def anchor_for(cat):
    key = BY_CAT.get(cat, "seoha")
    a = dict(ANCHORS.get(key) or DEFAULT_ANCHORS.get(key) or DEFAULT_ANCHORS["seoha"], key=key, img=None)
    for ext in ("png", "jpg", "jpeg", "webp"):
        p = R.BASE / "anchors" / f"{key}.{ext}"
        if p.exists():
            a["img"] = p
            break
    return a


def person_in(text, ch):
    """문장에 이름이 나오는 인물 중 사진 있는 사람 (render.py 버전과 상관없이)."""
    for p in ch.get("_people") or []:
        n = p.get("name") or ""
        if p.get("img") and n and (n in text or any(n[:1] + w in text for w in (" 후보", " 대표", " 장관", " 대통령"))):
            return p
    return None


def _bgm(n):
    style = getattr(config, "WEEKLY_BGM", "calm")
    fn = getattr(R, "make_pad", None) if style == "calm" else getattr(R, "make_bgm", None)
    fn = fn or getattr(R, "make_bgm", None) or getattr(R, "make_pad", None)
    try:
        return fn(n) * (0.8 if style == "calm" else 1.0)
    except Exception:
        return np.zeros(n, np.float32)


def _tick(n, at):
    try:
        return R.tick(n, at)
    except Exception:
        return np.zeros(n, np.float32)


ORD = ["첫", "두", "세", "네", "다섯", "여섯", "일곱", "여덟"]


def accent_of(cat):
    return R.ACCENT.get(cat, (79, 124, 255))


# ───────── 대본 → 장면 ─────────
def build_segments(wk):
    segs = []
    intro = [l.strip() for l in wk.get("intro", []) if l.strip()] or ["이번 주 정치 소식을 정리해 드립니다."]
    segs.append({"kind": "title", "say": intro[0], "text": intro[0], "ch": -1})
    toc_say = " ".join(intro[1:]) or f"이번 주 주요 소식 {len(wk['chapters'])}가지를 차례대로 짚어 보겠습니다."
    segs.append({"kind": "toc", "say": toc_say, "ch": -1})
    for ci, ch in enumerate(wk["chapters"]):
        lines = [l.strip() for l in ch["lines"] if l.strip()]
        o = ORD[ci] if ci < len(ORD) else f"{ci + 1}번째"
        o = "첫 번째" if ci == 0 else f"{o} 번째"
        say_title = ch.get("say_title") or ch["headline"]
        segs.append({"kind": "chapter", "say": f"{o} 소식, {say_title.rstrip('.')}.", "ch": ci})
        num_at = 1 if len(lines) > 2 else 0
        chart_at = 2 if len(lines) > 3 else len(lines) - 1
        for li, l in enumerate(lines):
            segs.append({"kind": "line", "say": l, "text": l, "ch": ci,
                         "numbers": ch.get("numbers") if (li == num_at and ch.get("numbers")) else None,
                         "chart": bool(ch.get("_chart")) and li == chart_at})
        if ch.get("sides"):
            say = " ".join(f"{(R.topic_particle(s["who"]) if hasattr(R, "topic_particle") else s["who"] + "은")} {s['says'].rstrip('.')}." for s in ch["sides"])
            segs.append({"kind": "sides", "say": say, "sides": ch["sides"], "ch": ci})
        if ch.get("why"):
            segs.append({"kind": "why", "say": "정리하면, " + ch["why"], "text": ch["why"], "ch": ci})
    outro = [l.strip() for l in wk.get("outro", []) if l.strip()] or [
        "이번 주 정리는 여기까지입니다.", "기사 출처는 모두 설명란에 있습니다."]
    segs.append({"kind": "outro", "say": " ".join(outro), "ch": -2})
    # numbers/chart 가 있는 장면이 연달아 겹치지 않게 차트가 있으면 numbers 는 다른 문장에
    return segs


# ───────── 그리기 ─────────
def crop_square(path, size, top_bias=True):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    side = min(w, h)
    top = 0 if (h > w and top_bias) else (h - side) // 2
    return im.crop(((w - side) // 2, top, (w - side) // 2 + side, top + side)).resize((size, size), Image.LANCZOS)


def paste_round(lay, im, xy, radius=None):
    s = im.size[0]
    m = Image.new("L", im.size, 0)
    if radius is None:
        ImageDraw.Draw(m).ellipse((0, 0, s - 1, s - 1), fill=255)
    else:
        ImageDraw.Draw(m).rounded_rectangle((0, 0, s - 1, im.size[1] - 1), radius, fill=255)
    lay.paste(im, xy, m)


def photo_bg(path, accent):
    """가로 사진 → 화면보다 조금 큰 배경. 아래쪽(자막)·위쪽(머리글)은 어둡게."""
    BW, BH = W + 200, H + 120
    im = Image.open(path).convert("RGB")
    w, h = im.size
    s = max(BW / w, BH / h)
    im = im.resize((max(BW, int(w * s + 0.5)), max(BH, int(h * s + 0.5))), Image.LANCZOS)
    w, h = im.size
    im = im.crop(((w - BW) // 2, (h - BH) // 2, (w - BW) // 2 + BW, (h - BH) // 2 + BH))
    a = np.asarray(im).astype(np.uint16)
    y = np.linspace(0, 1, BH)[:, None, None]
    shade = 0.78 - 0.30 * np.clip((0.12 - y) / 0.12, 0, 1) - 0.45 * np.clip((y - 0.62) / 0.33, 0, 1)
    shade = (shade * 256).astype(np.uint16)
    tint = (np.array(R.BG, np.float32) * 0.9 + np.array(accent, np.float32) * 0.1).astype(np.uint16)
    out = (a * shade + tint[None, None, :] * (256 - shade)) >> 8
    return Image.fromarray(out.astype(np.uint8))


def plain_bg(accent):
    big = R.make_background(accent)          # 1480x2320 세로 → 가로로 잘라 씀
    big = big.resize((W + 200, int(big.height * (W + 200) / big.width)))
    return big.crop((0, 0, W + 200, H + 120))


def pan(pb, lt, k):
    z = 1.0 + min(lt, 12) * 0.006
    bw, bh = int((W + 200) / z), int((H + 120) / z)
    dx = (1 if k % 2 == 0 else -1) * min(lt, 12) * 5
    cx, cy = (W + 200) / 2 + dx, (H + 120) / 2
    x0 = int(min(max(cx - bw / 2, 0), W + 200 - bw))
    y0 = int(min(max(cy - bh / 2, 0), H + 120 - bh))
    return pb.crop((x0, y0, x0 + bw, y0 + bh)).resize((W, H), Image.BILINEAR)


def chrome(d, wk, seg, accent):
    f = R.font(34)
    label = getattr(config, "WEEKLY_LABEL", "이번 주 정치 정리")
    tw = d.textlength(label, font=f)
    R.rounded(d, (56, 40, 56 + tw + 48, 100), 30, fill=accent + (255,))
    d.text((80, 49), label, font=f, fill=(255, 255, 255))
    ci = seg["ch"]
    if ci >= 0:
        ch = wk["chapters"][ci]
        t = f"{ci + 1}/{len(wk['chapters'])}  {ch['headline']}"
        ft = R.font(32, False)
        R.rounded(d, (56 + tw + 64, 40, 56 + tw + 64 + d.textlength(t, font=ft) + 44, 100), 30,
                  fill=PANEL + (190,))
        d.text((56 + tw + 86, 51), t, font=ft, fill=(220, 226, 240))
    fd = R.font(32, False)
    wtxt = wk.get("week_label", "")
    if wtxt:
        dw = d.textlength(wtxt, font=fd)
        R.rounded(d, (W - 56 - dw - 44, 40, W - 56, 100), 30, fill=PANEL + (190,))
        d.text((W - 56 - dw - 22, 51), wtxt, font=fd, fill=(205, 212, 230))
    d.text((60, H - 54), f"{CHANNEL} · {wk.get('as_of', '')}", font=R.font(22, False), fill=GREY)


def anchor_badge(lay, d, anchor, accent):
    if not anchor or not anchor.get("img"):
        return False
    size = 150
    x, y = 60, H - 140 - size
    d.ellipse((x - 6, y - 6, x + size + 5, y + size + 5), fill=accent + (255,))
    paste_round(lay, crop_square(anchor["img"], size), (x, y))
    f1, f2 = R.font(22, False), R.font(30)
    d.text((x + 6, y + size + 12), f"AI 앵커 {anchor['name']}", font=f1, fill=(220, 226, 240))
    return True


def subtitle(d, text, accent, left):
    f = R.font(54)
    x0, x1 = left, W - 60
    lines = R.wrap(d, text, f, x1 - x0 - 80)
    lh = int(54 * 1.3)
    y1 = H - 96
    y0 = y1 - len(lines) * lh - 56
    R.rounded(d, (x0, y0, x1, y1), 30, fill=PANEL + (215,), outline=accent + (255,), width=3)
    for i, ln in enumerate(lines):
        d.text((x0 + 40, y0 + 26 + i * lh), ln, font=f, fill=WHITE)
    return y0


def person_panel(lay, d, p, accent, x, y, size=360):
    try:
        im = crop_square(p["img"], size)
    except Exception:
        return
    R.rounded(d, (x - 14, y - 14, x + size + 14, y + size + 150), 30, fill=PANEL + (215,),
              outline=accent + (255,), width=3)
    paste_round(lay, im, (x, y), radius=22)
    R.text_block(d, p.get("name", ""), R.font(50), x, y + size + 18, size, WHITE)
    R.text_block(d, p.get("role", ""), R.font(32, False), x, y + size + 84, size, GREY)
    if p.get("credit"):
        fc = R.font(16, False)
        d.text((x - 6, y + size + 156), R.wrap(d, p["credit"], fc, size + 20)[0], font=fc, fill=(160, 168, 190))


def people_row(lay, d, ppl, accent, y):
    n = len(ppl)
    cw = 420
    x = (W - (n * cw + (n - 1) * 40)) // 2
    for p in ppl:
        R.rounded(d, (x, y, x + cw, y + 190), 28, fill=PANEL + (215,), outline=accent + (255,), width=3)
        tx = x + 24
        if p.get("img"):
            try:
                paste_round(lay, crop_square(p["img"], 150), (x + 20, y + 20))
                tx = x + 190
            except Exception:
                pass
        ny = R.text_block(d, p.get("name", ""), R.font(40), tx, y + 40, x + cw - 20 - tx, WHITE, gap=1.15)
        R.text_block(d, p.get("role", ""), R.font(28, False), tx, ny + 8, x + cw - 20 - tx, GREY)
        x += cw + 40


def layer_for(seg, wk, accent, anchor):
    lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    chrome(d, wk, seg, accent)
    k = seg["kind"]
    has_anchor = k in ("line", "why", "sides") and not (k == "sides" and len(seg["sides"]) >= 3)
    left = 60
    if has_anchor and anchor_badge(lay, d, anchor, accent):
        left = 250
    if k == "title":
        R.rounded(d, (120, 230, W - 120, 830), 50, fill=PANEL + (205,))
        wl = wk.get("week_label", "")
        f1 = R.font(48, False)
        d.text(((W - d.textlength(wl, font=f1)) / 2, 290), wl, font=f1, fill=accent)
        big = wk.get("screen_title") or getattr(config, "WEEKLY_LABEL", "이번 주 정치 정리")
        fb = R.font(120)
        y = R.text_block(d, big, fb, 200, 380, W - 400, WHITE, gap=1.15, center=True)
        d.rectangle((W // 2 - 90, y + 30, W // 2 + 90, y + 42), fill=accent)
        R.text_block(d, seg["text"], R.font(50, False), 220, y + 80, W - 440, (215, 222, 240), center=True)
    elif k == "toc":
        R.rounded(d, (120, 150, W - 120, H - 110), 44, fill=PANEL + (210,))
        d.text((190, 200), "이번 주 핵심", font=R.font(64), fill=accent)
        y = 330
        n = len(wk["chapters"])
        step = min(96, (H - 200 - y) // max(n, 1))
        for i, ch in enumerate(wk["chapters"]):
            R.rounded(d, (190, y, 262, y + 64), 18, fill=accent + (255,))
            num = f"{i + 1}"
            fn = R.font(42)
            d.text((226 - d.textlength(num, font=fn) / 2, y + 6), num, font=fn, fill=(255, 255, 255))
            d.text((300, y + 4), ch["headline"], font=R.font(48), fill=WHITE)
            y += step
    elif k == "chapter":
        ch = wk["chapters"][seg["ch"]]
        ppl = [p for p in (ch.get("_people") or []) if p.get("img")][:3]
        top = 200 if ppl else 300
        R.rounded(d, (160, top, W - 160, top + 470), 50, fill=PANEL + (205,))
        num = f"{seg['ch'] + 1:02d}"
        d.text((230, top + 50), num, font=R.font(150), fill=accent)
        tx = 230 + d.textlength(num, font=R.font(150)) + 50
        y = R.text_block(d, ch["headline"], R.font(92), tx, top + 70, W - 220 - tx, WHITE, gap=1.15)
        if ch.get("title"):
            R.text_block(d, ch["title"], R.font(42, False), tx, max(y + 30, top + 260), W - 220 - tx,
                         (205, 212, 230))
        if ppl:
            people_row(lay, d, ppl, accent, top + 520)
    elif k == "line":
        ch = wk["chapters"][seg["ch"]]
        y0 = subtitle(d, seg["text"], accent, left)
        if seg.get("chart") and ch.get("_chart"):
            cimg = ch["_chart"]["img"]
            seg["_chart_pos"] = (W - 60 - cimg.width, max(130, y0 - 30 - cimg.height))
        elif seg.get("numbers"):
            nums = seg["numbers"][:3]
            ny = 140
            for n in nums:
                R.rounded(d, (W - 760, ny, W - 60, ny + 150), 30, fill=(20, 27, 50, 235),
                          outline=accent + (255,), width=3)
                d.text((W - 720, ny + 22), n.get("label", ""), font=R.font(34, False), fill=GREY)
                d.text((W - 720, ny + 66), n.get("value", ""), font=R.font(58), fill=WHITE)
                c = n.get("change", "")
                col = (255, 92, 92) if c.startswith("+") else (90, 150, 255) if c.startswith("-") else WHITE
                fc = R.font(50)
                d.text((W - 100 - d.textlength(c, font=fc), ny + 72), c, font=fc, fill=col)
                ny += 170
        else:
            pp = person_in(seg["text"], ch)
            if pp:
                person_panel(lay, d, pp, accent, W - 60 - 14 - 340, 150, size=340)
    elif k == "sides":
        R.rounded(d, (60, 130, W - 60, 230), 34, fill=PANEL + (205,))
        d.text((100, 146), "입장은 이렇게 갈려요", font=R.font(60), fill=WHITE)
        ch = wk["chapters"][seg["ch"]]
        sides = seg["sides"][:3]
        n = len(sides)
        x_start = left if n < 3 else 60
        cw = (W - 60 - x_start - 40 * (n - 1)) // n
        for i, s in enumerate(sides):
            x = x_start + i * (cw + 40)
            col = accent if i % 2 == 0 else (200, 205, 220)
            pp0 = person_in(s.get("who", ""), ch)
            fw, fs = R.font(52), R.font(46, False)
            need = (190 if pp0 else 0) + len(R.wrap(d, s.get("who", ""), fw, cw - 80)) * int(52 * 1.28) + 24 \
                + len(R.wrap(d, s.get("says", ""), fs, cw - 80)) * int(46 * 1.35) + 80
            R.rounded(d, (x, 280, x + cw, min(H - 100, 280 + max(need, 300))), 36, fill=(20, 27, 50, 235),
                      outline=col + (255,), width=4)
            ty = 320
            pp = person_in(s.get("who", ""), ch)
            if pp:
                try:
                    d.ellipse((x + 36, ty - 4, x + 198, ty + 158), fill=col + (255,))
                    paste_round(lay, crop_square(pp["img"], 154), (x + 40, ty))
                    ty += 190
                except Exception:
                    pass
            ty = R.text_block(d, s.get("who", ""), R.font(52), x + 40, ty, cw - 80, col)
            R.text_block(d, s.get("says", ""), R.font(46, False), x + 40, ty + 24, cw - 80, WHITE, gap=1.35)
    elif k == "why":
        f = R.font(66)
        n = len(R.wrap(d, seg["text"], f, W - 520))
        top = 300
        R.rounded(d, (left + 40, top, W - 140, top + 200 + n * int(66 * 1.35)), 48, fill=PANEL + (215,),
                  outline=accent + (255,), width=4)
        d.text((left + 110, top + 50), "정리하면", font=R.font(58), fill=accent)
        R.text_block(d, seg["text"], f, left + 110, top + 160, W - 300 - left, WHITE, gap=1.35)
    elif k == "outro":
        R.rounded(d, (200, 220, W - 200, 860), 50, fill=PANEL + (210,))
        R.text_block(d, "이번 주 정리는 여기까지", R.font(88), 240, 290, W - 480, WHITE, center=True)
        R.text_block(d, "기사 출처와 챕터는 설명란에 있어요", R.font(46, False), 240, 430, W - 480, GREY, center=True)
        t = f"{CHANNEL} 구독"
        ft = R.font(70)
        bw = d.textlength(t, font=ft) + 140
        R.rounded(d, ((W - bw) / 2, 560, (W + bw) / 2, 720), 70, fill=accent + (255,))
        d.text(((W - d.textlength(t, font=ft)) / 2, 598), t, font=ft, fill=(255, 255, 255))
        R.text_block(d, "매일 1분 뉴스 쇼츠 + 주말엔 한 주 정리", R.font(40, False), 240, 770, W - 480,
                     (205, 212, 230), center=True)
    return lay


def credit_strip(ph):
    lay = Image.new("RGBA", (W, 40), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    f = R.font(20, False)
    txt = "자료사진 · " + ph.get("credit_ko", "")
    line = R.wrap(d, txt, f, W // 2)[0]
    d.text((W - 60 - d.textlength(line, font=f), 10), line, font=f, fill=(185, 192, 210, 230))
    return lay


# ───────── 재료 모으기 ─────────
def gather(wk):
    """장(챕터)마다 인물 사진·자료사진·차트 준비."""
    import photos
    _orig = photos._pexels
    photos._pexels = lambda q, n=12, orientation="landscape": _orig(q, n, orientation)   # 가로 사진
    try:
        import people
    except Exception:
        people = None
    try:
        import charts
    except Exception:
        charts = None
    for i, ch in enumerate(wk["chapters"]):
        print(f"   [{i + 1}/{len(wk['chapters'])}] {ch['headline']}: 사진·인물·차트 준비")
        ch.setdefault("category", "정치")
        try:
            ch["_people"] = people.fetch_people(ch, limit=3) if people else []
        except Exception as e:
            print(f"   (인물 사진 건너뜀: {e})")
            ch["_people"] = []
        ch["_photos"] = R.get_photos(ch)[:4]
        try:
            ch["_chart"] = charts.make_chart(ch, R.font) if (charts and hasattr(charts, "make_chart")) else None
        except Exception as e:
            print(f"   (차트 건너뜀: {e})")
            ch["_chart"] = None
    photos._pexels = _orig


def plan_backgrounds(segs, wk):
    """장면마다 쓸 배경 사진 번호. 장 안에서 문장 2개마다 다음 사진."""
    pool, by_ch = [], {}
    for ci, ch in enumerate(wk["chapters"]):
        by_ch[ci] = []
        for ph in ch.get("_photos") or []:
            if ph and ph.get("path"):
                by_ch[ci].append(len(pool))
                pool.append(ph)
    first = next((v[0] for v in by_ch.values() if v), None)
    count = {}
    for s in segs:
        ci = s["ch"]
        if ci < 0:
            s["bg"] = first
            continue
        lst = by_ch.get(ci) or []
        c = count.get(ci, 0)
        s["bg"] = lst[(c // 2) % len(lst)] if lst else first
        count[ci] = c + 1
    return pool


# ───────── 오디오 ─────────
def build_audio(segs, wk, speak):
    clips, t = [], 0.5
    for s in segs:
        ci = s["ch"]
        cat = wk["chapters"][ci].get("category", "정치") if ci >= 0 else "정치"
        voice = anchor_for(cat).get("voice")
        v = speak(s["say"], voice) if voice else speak(s["say"])
        pre = 0.5 if s["kind"] == "chapter" else 0.15
        post = 0.6 if s["kind"] in ("chapter", "why") else 0.3
        s["start"], s["dur"] = t, pre + len(v) / SR + post
        clips.append((t + pre, v))
        t += s["dur"]
    total = t + 1.0
    n = int(total * SR)
    voice = np.zeros(n, np.float32)
    for at, v in clips:
        a = int(at * SR)
        voice[a:a + len(v)] += v[: n - a]
    bgm = _bgm(n)
    mix = voice + bgm
    for s in segs:
        if s["kind"] in ("chapter", "title"):
            mix += _tick(n, s["start"])
    return np.clip(mix, -1, 1), total


# ───────── 영상 ─────────
def render(wk, out_path, speak):
    out_path = Path(out_path)
    gather(wk)
    segs = build_segments(wk)
    accent = accent_of("정치")
    audio, total = build_audio(segs, wk, speak)
    wav = out_path.with_suffix(".wav")
    R.write_wav(wav, audio)

    pool = plan_backgrounds(segs, wk)
    pbgs = []
    for ph in pool:
        try:
            pbgs.append((photo_bg(ph["path"], accent), credit_strip(ph)))
        except Exception as e:
            print(f"   (사진 하나 못 열어서 대신 그래픽 배경: {e})")
            pbgs.append(None)
    fallback = plain_bg(accent)
    anchors = {}
    for s in segs:
        ci = s["ch"]
        cat = wk["chapters"][ci].get("category", "정치") if ci >= 0 else "정치"
        if cat not in anchors:
            anchors[cat] = anchor_for(cat)
        s["_anchor"] = anchors[cat]
    print("   화면 그리는 중...")
    layers = [layer_for(s, wk, accent_of(wk["chapters"][s["ch"]].get("category", "정치")
                                            if s["ch"] >= 0 else "정치"), s["_anchor"]) for s in segs]
    # 진행 막대 (장마다 눈금)
    ch_starts = {}
    for s in segs:
        if s["kind"] == "chapter":
            ch_starts[s["ch"]] = s["start"]
    wk["_chapter_times"] = [(0.0, "오프닝")] + [(ch_starts[i], c["headline"]) for i, c in enumerate(wk["chapters"])
                                              if i in ch_starts]

    cmd = [R.ffmpeg_exe(), "-y", "-loglevel", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
           "-i", str(wav),
           "-c:v", "libx264", "-preset", getattr(config, "WEEKLY_PRESET", "veryfast"), "-crf", "21",
           "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
           str(out_path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    nframes = int(total * FPS)
    si = 0
    bar_bg = Image.new("RGBA", (W, 10), (30, 38, 64, 255))
    bd = ImageDraw.Draw(bar_bg)
    for st in ch_starts.values():
        x = int(W * st / total)
        bd.rectangle((x - 2, 0, x + 2, 10), fill=(230, 235, 245, 255))
    try:
        for f in range(nframes):
            t = f / FPS
            while si + 1 < len(segs) and t >= segs[si + 1]["start"]:
                si += 1
            s = segs[si]
            lt = t - s["start"]
            k = s["bg"]
            pb = pbgs[k] if (k is not None and k < len(pbgs)) else None
            if pb:
                # 같은 사진이 이어지면 줌을 이어서
                j = si
                while j > 0 and segs[j - 1]["bg"] == k:
                    j -= 1
                img = pan(pb[0], t - segs[j]["start"], k)
                if si > 0 and segs[si - 1]["bg"] != k and lt < 0.5:
                    pk = segs[si - 1]["bg"]
                    prev = pbgs[pk] if (pk is not None and pk < len(pbgs)) else None
                    if prev:
                        jj = si - 1
                        while jj > 0 and segs[jj - 1]["bg"] == pk:
                            jj -= 1
                        img = Image.blend(pan(prev[0], t - segs[jj]["start"], pk), img, lt / 0.5)
                frame = img.convert("RGBA")
                frame.alpha_composite(pb[1], (0, H - 40 - 12))
            else:
                ox = int(100 + 80 * math.sin(t / 9))
                frame = fallback.crop((ox, 60, ox + W, 60 + H)).convert("RGBA")
            p = min(1.0, lt / 0.35)
            e = 1 - (1 - p) ** 3
            lay = layers[si]
            if e < 1:
                lay = lay.copy()
                lay.putalpha(lay.getchannel("A").point(lambda a: int(a * e)))
                frame.alpha_composite(lay, (0, int((1 - e) * 30)))
            else:
                frame.alpha_composite(lay)
            ch = wk["chapters"][s["ch"]] if s["ch"] >= 0 else None
            if ch and ch.get("_chart") and s.get("_chart_pos"):
                cp = min(1.0, max(0.0, (lt - 0.2) / 1.2))
                cp = 1 - (1 - cp) ** 2
                cw = int(ch["_chart"]["img"].width * cp)
                if cw > 0:
                    frame.alpha_composite(ch["_chart"]["img"].crop((0, 0, cw, ch["_chart"]["img"].height)),
                                          s["_chart_pos"])
            frame.alpha_composite(bar_bg, (0, H - 10))
            ImageDraw.Draw(frame).rectangle((0, H - 10, int(W * t / total), H),
                                            fill=accent_of("정치") + (255,))
            proc.stdin.write(frame.convert("RGB").tobytes())
            if f % (FPS * 30) == 0:
                print(f"   영상 {int(t // 60)}분 {int(t % 60):02d}초 / {int(total // 60)}분 {int(total % 60):02d}초")
    finally:
        proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg 가 영상을 못 만들었어.")
    wav.unlink(missing_ok=True)
    wk["_segs"] = segs
    return total


# ───────── 썸네일 (1280x720) ─────────
def thumbnail(wk, out_png):
    TW, TH = 1280, 720
    accent = accent_of("정치")
    ph = None
    for ch in wk["chapters"]:
        for p in ch.get("_photos") or []:
            if p and p.get("path"):
                ph = p
                break
        if ph:
            break
    if ph:
        bg = photo_bg(ph["path"], accent).resize((TW + 133, TH + 80)).crop((66, 40, 66 + TW, 40 + TH))
    else:
        bg = plain_bg(accent).resize((TW + 133, TH + 80)).crop((66, 40, 66 + TW, 40 + TH))
    im = bg.convert("RGBA")
    shade = Image.new("RGBA", (TW, TH), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for x in range(TW):
        a = int(200 * max(0.0, 1 - x / (TW * 0.75)))
        sd.line((x, 0, x, TH), fill=(6, 10, 22, a))
    im.alpha_composite(shade)
    d = ImageDraw.Draw(im)
    # 오른쪽: 이번 주 가장 큰 인물 사진 (있으면)
    person = None
    for ch in wk["chapters"]:
        person = next((p for p in (ch.get("_people") or []) if p.get("img")), None)
        if person:
            break
    if person:
        try:
            s = 430
            pim = crop_square(person["img"], s)
            x, y = TW - s - 50, TH - s - 60
            d.rounded_rectangle((x - 8, y - 8, x + s + 8, y + s + 8), 30, fill=accent + (255,))
            paste_round(im, pim, (x, y), radius=24)
        except Exception:
            person = None
    label = wk.get("week_label", "")
    f = R.font(40)
    tw = d.textlength(label, font=f)
    d.rounded_rectangle((48, 44, 48 + tw + 50, 112), 34, fill=accent + (255,))
    d.text((73, 54), label, font=f, fill=(255, 255, 255))
    lines = [l for l in (wk.get("thumb_text") or [])][:3] or [wk.get("screen_title", "이번 주 정치 정리")]
    maxw = (TW - 520) if person else TW - 120
    y = 160
    for i, l in enumerate(lines):
        size = 104
        while size > 56 and d.textlength(l, font=R.font(size)) > maxw:
            size -= 4
        col = (255, 221, 64) if i == 0 else (255, 255, 255)
        fl = R.font(size)
        for dx, dy in ((-4, 0), (4, 0), (0, -4), (0, 4), (3, 3), (-3, -3), (3, -3), (-3, 3)):
            d.text((56 + dx, y + dy), l, font=fl, fill=(0, 0, 0))
        d.text((56, y), l, font=fl, fill=col)
        y += int(size * 1.22)
    im.convert("RGB").save(out_png, quality=90)
    return out_png


def still(wk, idx, out_png, speak):
    """미리보기 한 장 (장면 번호 idx). gather 와 build_audio 가 끝난 wk 를 씀."""
    segs = wk["_segs"]
    accent = accent_of("정치")
    pool = plan_backgrounds(segs, wk)
    s = segs[idx]
    if s["bg"] is not None:
        frame = pan(photo_bg(pool[s["bg"]]["path"], accent), 1.0, s["bg"]).convert("RGBA")
        frame.alpha_composite(credit_strip(pool[s["bg"]]), (0, H - 52))
    else:
        frame = plain_bg(accent).crop((100, 60, 100 + W, 60 + H)).convert("RGBA")
    frame.alpha_composite(layer_for(s, wk, accent, s.get("_anchor")))
    ch = wk["chapters"][s["ch"]] if s["ch"] >= 0 else None
    if ch and ch.get("_chart") and s.get("_chart_pos"):
        frame.alpha_composite(ch["_chart"]["img"], s["_chart_pos"])
    frame.convert("RGB").save(out_png)
