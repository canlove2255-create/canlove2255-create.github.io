# -*- coding: utf-8 -*-
"""증시 쇼츠용 차트.

  1) 지수·환율·종목 '최근 1개월 추이' 꺾은선 차트 - 데이터는 Yahoo Finance 공개 차트 데이터 (키 필요 없음)
     어떤 걸 그릴지는 대본의 chart.symbol, 없으면 제목·숫자에서 코스피/환율/나스닥 같은 말을 찾아서 정함
  2) 데이터를 못 받으면 대본 numbers 의 등락률로 막대 차트 (인터넷 필요 없음)
  둘 다 안 되면 None → 차트 없이 원래 화면.
"""
import json
import re
import time
from datetime import datetime
from pathlib import Path

import requests
from PIL import Image, ImageDraw

BASE = Path(__file__).resolve().parent
CACHE = BASE / "chart_cache"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/131.0 Safari/537.36"}
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}"

# 글자 → (심볼, 화면 이름, 소수 자리)
SYMBOLS = [
    (("코스피", "KOSPI"), "^KS11", "코스피", 2),
    (("코스닥", "KOSDAQ"), "^KQ11", "코스닥", 2),
    (("원·달러", "원/달러", "원달러", "환율", "달러"), "KRW=X", "원·달러 환율", 1),
    (("나스닥", "NASDAQ"), "^IXIC", "나스닥", 2),
    (("S&P", "에스앤피"), "^GSPC", "S&P 500", 2),
    (("다우",), "^DJI", "다우존스", 2),
    (("닛케이", "니케이"), "^N225", "닛케이225", 2),
    (("삼성전자",), "005930.KS", "삼성전자", 0),
    (("SK하이닉스", "하이닉스"), "000660.KS", "SK하이닉스", 0),
    (("엔비디아",), "NVDA", "엔비디아", 2),
    (("테슬라",), "TSLA", "테슬라", 2),
    (("비트코인",), "BTC-USD", "비트코인(달러)", 0),
    (("국제 금값", "금값", "금 가격"), "GC=F", "금 선물(달러)", 1),
    (("유가", "WTI"), "CL=F", "WTI 유가(달러)", 2),
]

UP, DOWN = (255, 92, 92), (90, 150, 255)       # 한국식: 오르면 빨강, 내리면 파랑


def pick_symbol(story):
    c = story.get("chart") or {}
    if c.get("symbol"):
        return c["symbol"], c.get("name") or c["symbol"], int(c.get("decimals", 2))
    text = " ".join([story.get("headline", ""), story.get("title", "")] +
                    [n.get("label", "") for n in story.get("numbers") or []])
    best = None                                    # 제목 앞쪽에 먼저 나온 것 우선
    for words, sym, name, dec in SYMBOLS:
        for w in words:
            i = text.find(w)
            if i >= 0 and (best is None or i < best[0]):
                best = (i, sym, name, dec)
    return (best[1], best[2], best[3]) if best else None


def fetch_series(sym, rng="1mo"):
    """→ [(datetime, close), ...] 또는 None. 같은 날 다시 받지 않게 저장."""
    CACHE.mkdir(exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9]", "_", sym)
    f = CACHE / f"{safe}_{rng}_{datetime.now():%Y%m%d}.json"
    if f.exists():
        data = json.loads(f.read_text(encoding="utf-8"))
    else:
        data = None
        for host in ("query1", "query2"):
            try:
                r = requests.get(YAHOO.replace("query1", host).format(sym=sym),
                                 params={"range": rng, "interval": "1d"}, headers=UA, timeout=20)
                if r.status_code == 200:
                    data = r.json()
                    break
            except Exception as e:
                print(f"   (차트 데이터 받기 실패 {sym}: {str(e)[:60]})")
            time.sleep(1)
        if not data:
            return None
        f.write_text(json.dumps(data), encoding="utf-8")
    try:
        res = data["chart"]["result"][0]
        ts = res["timestamp"]
        closes = res["indicators"]["quote"][0]["close"]
        pts = [(datetime.fromtimestamp(t), c) for t, c in zip(ts, closes) if c is not None]
        return pts if len(pts) >= 5 else None
    except Exception:
        return None


def _fmt(v, dec):
    return f"{v:,.{dec}f}"


def _pct(s):
    m = re.search(r"([+-−]?\d+(?:\.\d+)?)\s*%", s or "")
    if not m:
        return None
    return float(m.group(1).replace("−", "-"))


def line_chart(story, font, w=940, h=620):
    sel = pick_symbol(story)
    if not sel:
        return None
    sym, name, dec = sel
    pts = fetch_series(sym)
    if not pts:
        return None
    vals = [v for _, v in pts]
    first, last = vals[0], vals[-1]
    ch = (last / first - 1) * 100
    col = UP if ch >= 0 else DOWN
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 36, fill=(14, 20, 40, 235), outline=col + (255,), width=3)
    d.text((40, 30), f"{name} 최근 1개월", font=font(40), fill=(245, 247, 252))
    txt = f"{_fmt(last, dec)}"
    d.text((40, 90), txt, font=font(62), fill=(245, 247, 252))
    tw = d.textlength(txt, font=font(62))
    d.text((40 + tw + 24, 108), f"{'▲' if ch >= 0 else '▼'} {abs(ch):.2f}% (한 달)", font=font(38), fill=col)
    # 그래프 영역
    gx0, gy0, gx1, gy1 = 40, 190, w - 150, h - 90
    lo, hi = min(vals), max(vals)
    pad = (hi - lo) * 0.08 or 1
    lo, hi = lo - pad, hi + pad
    for k in range(4):
        y = gy0 + (gy1 - gy0) * k / 3
        d.line((gx0, y, gx1, y), fill=(255, 255, 255, 30), width=1)
        v = hi - (hi - lo) * k / 3
        d.text((gx1 + 14, y - 16), _fmt(v, 0 if dec == 0 or v > 1000 else dec), font=font(26, False),
               fill=(150, 160, 185))
    xy = [(gx0 + (gx1 - gx0) * i / (len(vals) - 1), gy1 - (gy1 - gy0) * (v - lo) / (hi - lo))
          for i, v in enumerate(vals)]
    fill = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fill)
    fd.polygon(xy + [(xy[-1][0], gy1), (xy[0][0], gy1)], fill=col + (60,))
    img.alpha_composite(fill)
    d.line(xy, fill=col + (255,), width=7, joint="curve")
    lx, ly = xy[-1]
    d.ellipse((lx - 12, ly - 12, lx + 12, ly + 12), fill=(255, 255, 255, 255), outline=col + (255,), width=5)
    f2 = font(26, False)
    d.text((gx0, gy1 + 16), f"{pts[0][0]:%m.%d}", font=f2, fill=(150, 160, 185))
    e = f"{pts[-1][0]:%m.%d}"
    d.text((gx1 - d.textlength(e, font=f2), gy1 + 16), e, font=f2, fill=(150, 160, 185))
    src = "데이터: Yahoo Finance (일별 종가)"
    d.text((w - 40 - d.textlength(src, font=font(22, False)), h - 40), src, font=font(22, False),
           fill=(120, 130, 155))
    return {"img": img, "credit": f"차트 데이터: Yahoo Finance ({name}, {pts[0][0]:%Y-%m-%d}~{pts[-1][0]:%Y-%m-%d} 일별 종가)",
            "kind": "line"}


def bar_chart(story, font, w=940, h=620):
    items = [(n.get("label", ""), _pct(n.get("change", ""))) for n in story.get("numbers") or []]
    items = [(l, p) for l, p in items if l and p is not None][:4]
    if len(items) < 2:
        return None
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 36, fill=(14, 20, 40, 235), outline=(90, 100, 130, 255), width=3)
    d.text((40, 30), "오늘 등락률 한눈에", font=font(44), fill=(245, 247, 252))
    m = max(abs(p) for _, p in items) or 1
    mid = w // 2 + 60
    half = w - 60 - mid
    d.line((mid, 120, mid, h - 50), fill=(255, 255, 255, 60), width=2)
    rowh = (h - 170) // len(items)
    for i, (label, p) in enumerate(items):
        y = 130 + i * rowh
        bh = min(70, rowh - 30)
        col = UP if p >= 0 else DOWN
        L = int(half * abs(p) / m)
        f = font(34)
        lab = label if d.textlength(label, font=f) < mid - 60 else label[:8] + "…"
        d.text((40, y + bh / 2 - 22), lab, font=f, fill=(215, 222, 240))
        if p >= 0:
            d.rounded_rectangle((mid, y, mid + max(L, 8), y + bh), 14, fill=col + (255,))
        else:
            d.rounded_rectangle((mid - max(L, 8), y, mid, y + bh), 14, fill=col + (255,))
        t = f"{p:+.2f}%"
        ft = font(34)
        tx = mid + max(L, 8) + 14 if p >= 0 else mid + 14
        d.text((min(tx, w - 30 - d.textlength(t, font=ft)), y + bh / 2 - 22), t, font=ft, fill=col)
    return {"img": img, "credit": "", "kind": "bar"}


def _num(v):
    try:
        return float(str(v).replace(",", "").replace("%", "").strip())
    except ValueError:
        return None


def script_chart(story, font, w=940, h=620):
    """대본에 적힌 숫자로 막대 차트 (여론조사·표결 결과·의석 수 등).
    대본 형식: "chart": {"title": "탄핵 찬반 여론", "unit": "%", "source": "한국갤럽 12월 2주",
                         "items": [{"label": "찬성", "value": 58}, {"label": "반대", "value": 35}]}"""
    c = story.get("chart") or {}
    items = [(str(i.get("label", ""))[:14], _num(i.get("value"))) for i in c.get("items") or []]
    items = [(l, v) for l, v in items if l and v is not None and v >= 0][:5]
    if len(items) < 2 or not c.get("source"):        # 출처 없는 숫자는 안 그림
        return None
    unit = str(c.get("unit", ""))[:4]
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, w - 1, h - 1), 36, fill=(14, 20, 40, 235), outline=(90, 100, 130, 255), width=3)
    title = str(c.get("title") or "숫자로 보면")[:22]
    d.text((40, 30), title, font=font(46), fill=(245, 247, 252))
    m = max(v for _, v in items) or 1
    cols = [(79, 124, 255), (255, 92, 92), (255, 190, 60), (34, 197, 94), (180, 120, 255)]
    x0, x1 = 250, w - 60
    top, bottom = 120, h - 70
    rowh = (bottom - top) // len(items)
    for i, (label, v) in enumerate(items):
        y = top + i * rowh + 8
        bh = min(64, rowh - 24)
        f = font(36)
        lab = label if d.textlength(label, font=f) < x0 - 60 else label[:6] + "…"
        d.text((40, y + bh / 2 - 24), lab, font=f, fill=(215, 222, 240))
        t = (f"{v:,.1f}".rstrip("0").rstrip(".")) + unit
        ft = font(36)
        L = int((x1 - x0 - d.textlength(t, font=ft) - 20) * v / m)
        col = cols[i % len(cols)]
        d.rounded_rectangle((x0, y, x0 + max(L, 10), y + bh), 14, fill=col + (255,))
        d.text((x0 + max(L, 10) + 16, y + bh / 2 - 24), t, font=ft, fill=(245, 247, 252))
    src = "자료: " + str(c["source"])[:40]
    fs = font(24, False)
    d.text((w - 40 - d.textlength(src, font=fs), h - 46), src, font=fs, fill=(150, 160, 185))
    return {"img": img, "credit": f"그래프 자료: {c['source']}", "kind": "script"}


def make_chart(story, font):
    """차트 dict({img, credit, kind}) 또는 None.
    대본에 chart.items 가 있으면 그걸로(정치 여론조사·표결 등), 증시는 추이 차트 → 등락률 막대 순."""
    if (story.get("chart") or {}).get("off"):
        return None
    fns = [script_chart] + ([line_chart, bar_chart] if story.get("category") == "증시" else [])
    for fn in fns:
        try:
            c = fn(story, font)
            if c:
                return c
        except Exception as e:
            print(f"   (차트 건너뜀: {str(e)[:80]})")
    return None
