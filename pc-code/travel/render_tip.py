"""Korea Travel Hacks - tip shorts renderer (dark neon glass style).
usage: render_tip.py <tips.json> <id> <workdir> <out.mp4> [still <t> <png>]
workdir must contain n0..nK.wav narration files.
"""
import sys, os, json, math, random, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import couple
import numpy as np, soundfile as sf
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, FPS = 1080, 1920, 30
_HERE = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(_HERE, 'fonts') + os.sep
def F(sz, w='Black'): return ImageFont.truetype(FD + f'InterDisplay-{w}.otf', sz)
EMO = ImageFont.truetype(FD + 'NotoColorEmoji.ttf', 109)

def FFMPEG():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return 'ffmpeg'

ACC = {'cyan': ((0, 229, 255), (124, 77, 255)), 'violet': ((176, 108, 255), (0, 200, 255)),
       'amber': ((255, 196, 0), (255, 64, 129)), 'lime': ((118, 255, 122), (0, 176, 255)),
       'pink': ((255, 79, 163), (255, 196, 0)), 'orange': ((255, 122, 41), (255, 214, 0))}
WHITE = (255, 255, 255)

def clamp(x, a=0., b=1.): return max(a, min(b, x))
def eob(t):
    t = clamp(t); c1 = 1.70158; c3 = c1 + 1
    return 1 + c3 * (t - 1) ** 3 + c1 * (t - 1) ** 2
def eo(t): t = clamp(t); return 1 - (1 - t) ** 3
def eio(t): t = clamp(t); return t * t * (3 - 2 * t)

_emo = {}
def emoji_img(e, size):
    key = (e, size)
    if key in _emo: return _emo[key]
    im = Image.new('RGBA', (160, 140), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((10, 6), e, font=EMO, embedded_color=True)
    bb = im.getbbox()
    if bb is None:   # 이모지 글꼴이 안 그려지는 컴퓨터: 동그라미로 대신
        im = Image.new('RGBA', (120, 120), (0, 0, 0, 0)); ImageDraw.Draw(im).ellipse([4, 4, 116, 116], fill=(255, 214, 0, 255))
    else:
        im = im.crop(bb)
    s = size / max(im.size)
    im = im.resize((max(1, int(im.width * s)), max(1, int(im.height * s))), Image.LANCZOS)
    im = im.filter(ImageFilter.UnsharpMask(2, 60, 2))
    _emo[key] = im
    return im

def paste(c, spr, cx, cy, scale=1.0, rot=0, alpha=1.0):
    if scale <= 0.01 or alpha <= 0.01: return
    s = spr
    if scale != 1.0: s = s.resize((max(1, int(s.width * scale)), max(1, int(s.height * scale))), Image.BILINEAR)
    if rot: s = s.rotate(rot, resample=Image.BICUBIC, expand=True)
    if alpha < 1.0:
        s = s.copy(); s.putalpha(s.getchannel('A').point(lambda v: int(v * alpha)))
    c.alpha_composite(s, (int(cx - s.width / 2), int(cy - s.height / 2)))

def glow(spr, col, rad=30, strength=1.6):
    pad = rad * 2
    base = Image.new('RGBA', (spr.width + pad * 2, spr.height + pad * 2), (0, 0, 0, 0))
    sh = Image.new('RGBA', spr.size, col + (0,)); sh.putalpha(spr.getchannel('A'))
    base.alpha_composite(sh, (pad, pad))
    g = base.filter(ImageFilter.GaussianBlur(rad))
    a = g.getchannel('A').point(lambda v: min(255, int(v * strength))); g.putalpha(a)
    g.alpha_composite(spr, (pad, pad))
    return g

def text_img(txt, f, fill=WHITE, stroke=0, sfill=(0, 0, 0)):
    d = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    b = d.textbbox((0, 0), txt, font=f, stroke_width=stroke)
    im = Image.new('RGBA', (b[2] - b[0] + 4, b[3] - b[1] + 4), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((-b[0] + 2, -b[1] + 2), txt, font=f, fill=fill, stroke_width=stroke, stroke_fill=sfill)
    return im

def fit_font(txt, maxw, start, minsz=48, w='Black'):
    sz = start
    while sz > minsz:
        f = F(sz, w)
        if ImageDraw.Draw(Image.new('RGBA', (1, 1))).textlength(txt, font=f) <= maxw: return f
        sz -= 4
    return F(minsz, w)

def wrap(txt, f, maxw):
    d = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
    lines, cur = [], ''
    for w in txt.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) <= maxw or not cur: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines

def glass(w, h, r, acc, a_fill=34, border=3):
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, h - 1], r, fill=(255, 255, 255, a_fill))
    # top sheen
    sheen = Image.new('RGBA', (w, h), (0, 0, 0, 0)); sd = ImageDraw.Draw(sheen)
    sd.rounded_rectangle([0, 0, w - 1, h // 2], r, fill=(255, 255, 255, 12))
    mask = Image.new('L', (w, h), 0); ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], r, fill=255)
    sheen.putalpha(Image.composite(sheen.getchannel('A'), Image.new('L', (w, h), 0), mask))
    im.alpha_composite(sheen)
    d.rounded_rectangle([0, 0, w - 1, h - 1], r, outline=acc + (200,), width=border)
    return im

def avatar_badge(img, size, ring):
    av = img.resize((size, size), Image.LANCZOS)
    m = Image.new('L', (size, size), 0); ImageDraw.Draw(m).ellipse([0, 0, size - 1, size - 1], fill=255)
    bg = Image.new('RGBA', (size, size), (30, 34, 70, 255)); bg.alpha_composite(av); bg.putalpha(m)
    out = Image.new('RGBA', (size + 12, size + 12), (0, 0, 0, 0)); d = ImageDraw.Draw(out)
    d.ellipse([0, 0, size + 11, size + 11], fill=ring + (255,)); out.alpha_composite(bg, (6, 6))
    return out

# ---------- photos (free-licensed: Wikimedia Commons / Pexels) ----------
NO_PHOTO_VISUALS = {'', 'save', 'follow', 'link', 'question', 'subscribe'}

def photo_queries(t):
    """scene -> list of search queries. tip['_photo_q'][i] (from the script's scene 'photo') first."""
    given = t.get('_photo_q') or []
    out = []
    for i, sc in enumerate(t['scenes']):
        v = (sc[0] or '').strip()
        q = [given[i]] if i < len(given) and given[i] else []
        if v.lower() not in NO_PHOTO_VISUALS:
            q += [f'{v} Seoul', f'{v} Korea', f'{v}']
        if i == len(t['scenes']) - 1 or (not q):
            q = []
        out.append(q)
    return out

def cover(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * s + .5)), max(h, int(im.height * s + .5))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))

def photo_bg(path):
    """blurred, darkened full-screen background (+80px for slow pan)."""
    im = Image.open(path).convert('RGB')
    small = cover(im, (W + 80) // 4, (H + 80) // 4).filter(ImageFilter.GaussianBlur(6))
    big = small.resize((W + 80, H + 80), Image.BILINEAR)
    a = np.asarray(big, np.float32)
    y = np.linspace(0, 1, H + 80)[:, None, None]
    a = a * (0.42 - 0.18 * y) + np.array((6, 8, 22), np.float32) * (0.58 + 0.18 * y)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).convert('RGBA')

def photo_card(path, acc, w=860, h=640):
    im = cover(Image.open(path).convert('RGB'), w, h).convert('RGBA')
    m = Image.new('L', (w, h), 0); ImageDraw.Draw(m).rounded_rectangle([0, 0, w - 1, h - 1], 48, fill=255)
    im.putalpha(m)
    fr = Image.new('RGBA', (w + 12, h + 12), (0, 0, 0, 0))
    ImageDraw.Draw(fr).rounded_rectangle([0, 0, w + 11, h + 11], 54, fill=acc + (255,))
    fr.alpha_composite(im, (6, 6))
    return glow(fr, acc, 26, 0.7)

class Tip:
    def __init__(self, t, wd):
        self.t = t; self.wd = wd
        self.a1, self.a2 = ACC[t.get('accent', 'cyan')]
        self.series = t.get('series')
        self.snow = self.series == 'Season' or t['slug'] in ('winter-street-food', 'winter-survival')
        self.narr = [sf.read(f'{wd}/n{i}.wav') for i in range(len(t['scenes']))]
        self.sr = self.narr[0][1]
        nd = [len(a) / self.sr for a, _ in self.narr]
        self.LEAD = 0.25
        self.dur = [n + 0.55 for n in nd]
        self.dur[0] = nd[0] + 0.7
        self.dur[-1] = nd[-1] + 1.6
        self.start = np.cumsum([0] + self.dur[:-1]).tolist()
        self.total = sum(self.dur)
        self.nd = nd
        # word timings
        self.words = []
        for i, sc in enumerate(t['scenes']):
            ws = sc[1].split(); tot = sum(len(w) + 1 for w in ws); tt = self.start[i] + self.LEAD
            for w in ws:
                d = nd[i] * (len(w) + 1) / tot
                self.words.append((tt, tt + d, w, i)); tt += d
        random.seed(int(t['id']) if str(t['id']).isdigit() else sum(map(ord, str(t['id']))))
        self.blobs = [(random.random(), random.random(), random.uniform(0.2, 0.5), random.random() * 6.28, random.choice([self.a1, self.a2])) for _ in range(4)]
        self.parts = [(random.random() * W, random.random() * H, random.uniform(1.5, 5), random.uniform(20, 80)) for _ in range(70)]
        self.static_bg = self.make_static_bg()
        self.cache = {}
        self.photos = [None] * len(t['scenes'])
        if t.get('use_photos', True):
            try:
                import photos
                self.photos = photos.find_many(photo_queries(t), prefer='pexels')
                t['_credits'] = photos.credits(self.photos, 'en')
                print(f"   photos: {sum(1 for p in self.photos if p)}/{len(self.photos)} scenes")
            except Exception as e:
                print(f'   (photos skipped: {e})')
        self.pbg, self.pcard = {}, {}
        for i, ph in enumerate(self.photos):
            if not ph: continue
            try:
                self.pbg[i] = photo_bg(ph['path']); self.pcard[i] = photo_card(ph['path'], self.a1)
            except Exception as e:
                print(f'   (photo {i} skipped: {e})')

    # ---------- background ----------
    def make_static_bg(self):
        a = np.linspace(0, 1, H)[:, None]
        top = np.array((8, 10, 28)); bot = np.array((3, 3, 10))
        arr = (top * (1 - a) + bot * a)[:, None, :].repeat(W, 1).astype(np.uint8)
        im = Image.fromarray(arr, 'RGB').convert('RGBA')
        # perspective grid floor
        g = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(g)
        hy = 1450
        for i in range(-12, 13):
            d.line([(W / 2 + i * 30, hy), (W / 2 + i * 260, H)], fill=self.a1 + (40,), width=2)
        for k in range(1, 12):
            y = hy + (H - hy) * (k / 11) ** 2
            d.line([(0, y), (W, y)], fill=self.a1 + (int(15 + 30 * k / 11),), width=2)
        im.alpha_composite(g)
        # fine dot grid top
        g2 = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d2 = ImageDraw.Draw(g2)
        for x in range(30, W, 60):
            for y in range(30, hy, 60):
                d2.point((x, y), fill=(255, 255, 255, 28))
        im.alpha_composite(g2)
        return im

    def bg(self, t):
        si = self.scene_index(t)
        if si in self.pbg:
            ox = int(40 + 36 * math.sin(t * 0.25)); oy = int(40 + 36 * math.cos(t * 0.2))
            c = self.pbg[si].crop((ox, oy, ox + W, oy + H))
            cr = self.cache.get(('credit', si))
            if cr is None:
                txt = self.photos[si].get('credit_en', '')
                cr = text_img(txt[:90], F(24, 'Medium'), (255, 255, 255, 150))
                self.cache[('credit', si)] = cr
            c.alpha_composite(cr, ((W - cr.width) // 2, H - 70))
            return c
        c = self.static_bg.copy()
        sw, sh = W // 6, H // 6
        b = Image.new('RGBA', (sw, sh), (0, 0, 0, 0)); d = ImageDraw.Draw(b)
        for (x, y, r, ph, col) in self.blobs:
            cx = (x + 0.12 * math.sin(t * 0.35 + ph)) * sw
            cy = (y * 0.8 + 0.08 * math.cos(t * 0.3 + ph)) * sh
            rr = r * sw
            d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=col + (70,))
        b = b.filter(ImageFilter.GaussianBlur(28)).resize((W, H), Image.BILINEAR)
        c.alpha_composite(b)
        d = ImageDraw.Draw(c)
        for (x, y, s, sp) in self.parts:
            if self.snow:
                yy = (y + t * sp * 2.2) % H; xx = x + 18 * math.sin(t + y)
                d.ellipse([xx - s, yy - s, xx + s, yy + s], fill=(255, 255, 255, 150))
            else:
                yy = (y - t * sp) % H
                a = int(60 + 60 * math.sin(t * 2 + x))
                d.ellipse([x - s / 2, yy - s / 2, x + s / 2, yy + s / 2], fill=self.a1 + (a,))
        return c

    # ---------- chrome ----------
    def chrome(self, c, t, si):
        d = ImageDraw.Draw(c)
        n = len(self.t['scenes']); gap = 10; x0 = 50; seg = (W - 100 - gap * (n - 1)) / n
        for i in range(n):
            x = x0 + i * (seg + gap)
            d.rounded_rectangle([x, 60, x + seg, 68], 4, fill=(255, 255, 255, 50))
            p = 1 if i < si else (clamp((t - self.start[i]) / self.dur[i]) if i == si else 0)
            if p > 0: d.rounded_rectangle([x, 60, x + seg * p, 68], 4, fill=self.a1 + (255,))
        if 'brand' not in self.cache:
            f = F(34, 'Bold')
            txt = 'KOREA TRAVEL HACKS'
            tag = {'FAQ': 'YOU ASKED', 'Korea vs USA': 'KOREA vs USA', 'Season': 'DECEMBER 2026'}.get(self.series)
            ti = text_img(txt, f, WHITE)
            pill = glass(ti.width + 60, 70, 35, self.a1, a_fill=26, border=2)
            pill.alpha_composite(ti, (30, (70 - ti.height) // 2))
            self.cache['brand'] = pill
            if tag:
                tt = text_img(tag, F(32, 'Black'), (10, 10, 20))
                tp = Image.new('RGBA', (tt.width + 50, 70), (0, 0, 0, 0))
                ImageDraw.Draw(tp).rounded_rectangle([0, 0, tp.width - 1, 69], 35, fill=self.a1 + (255,))
                tp.alpha_composite(tt, (25, (70 - tt.height) // 2))
                self.cache['tag'] = tp
        c.alpha_composite(self.cache['brand'], (50, 100))
        if 'tag' in self.cache:
            tp = self.cache['tag']; c.alpha_composite(tp, (W - 50 - tp.width, 100))

    # ---------- karaoke subtitle ----------
    def subtitle(self, c, t, si):
        ws = [w for w in self.words if w[3] == si]
        if not ws or t < ws[0][0] - 0.1: return
        f = F(56, 'ExtraBold')
        dd = ImageDraw.Draw(Image.new('RGBA', (1, 1)))
        # build lines of words
        lines, cur, curw = [], [], 0
        for w in ws:
            wl = dd.textlength(w[2] + ' ', font=f)
            if cur and curw + wl > 900: lines.append(cur); cur, curw = [], 0
            cur.append(w); curw += wl
        if cur: lines.append(cur)
        # show the 2-line window containing current word
        idx = 0
        for li, ln in enumerate(lines):
            if ln[0][0] <= t: idx = li
        win = lines[(idx // 2) * 2:(idx // 2) * 2 + 2]
        lh = 76; bh = lh * len(win) + 50
        box = glass(980, bh, 30, self.a2, a_fill=40, border=2)
        bd = ImageDraw.Draw(box)
        for li, ln in enumerate(win):
            tw = sum(dd.textlength(w[2] + ' ', font=f) for w in ln) - dd.textlength(' ', font=f)
            x = (980 - tw) / 2; y = 25 + li * lh
            for (a, b, w, _) in ln:
                col = self.a1 if a <= t < b + 0.05 else (WHITE if t >= a else (255, 255, 255, 110))
                bd.text((x, y), w, font=f, fill=col)
                x += dd.textlength(w + ' ', font=f)
        c.alpha_composite(box, ((W - 980) // 2, 1540))
        if 'mina_b' not in self.cache:
            self.cache['mina_b'] = avatar_badge(couple.mina(260), 120, self.a1)
            nm = text_img('Mina', F(30, 'Bold'), (10, 10, 20)); p = Image.new('RGBA', (nm.width + 30, 46), (0, 0, 0, 0))
            ImageDraw.Draw(p).rounded_rectangle([0, 0, p.width - 1, 45], 23, fill=self.a1 + (255,)); p.alpha_composite(nm, (15, (46 - nm.height) // 2))
            self.cache['mina_n'] = p
        bob = 4 * math.sin(t * 6) if any(a <= t < b for a, b, _, _ in ws) else 0
        c.alpha_composite(self.cache['mina_b'], (40, int(1540 - 100 + bob)))
        c.alpha_composite(self.cache['mina_n'], (172, 1540 - 56))

    # ---------- scene visuals ----------
    def headline(self, txt, maxw=960, start=104):
        key = ('hl', txt)
        if key not in self.cache:
            f = fit_font(txt, maxw, start, 64)
            lines = wrap(txt, f, maxw) if ImageDraw.Draw(Image.new('RGBA', (1, 1))).textlength(txt, font=f) > maxw else [txt]
            imgs = [text_img(l, f, WHITE) for l in lines]
            hh = sum(i.height for i in imgs) + 16 * (len(imgs) - 1)
            im = Image.new('RGBA', (max(i.width for i in imgs), hh), (0, 0, 0, 0)); y = 0
            for i in imgs:
                im.alpha_composite(i, ((im.width - i.width) // 2, y)); y += i.height + 16
            self.cache[key] = glow(im, self.a1, 18, 0.9)
        return self.cache[key]

    def card(self, emo, size=520):
        key = ('card', emo, size)
        if key not in self.cache:
            cd = glass(size, size, 60, self.a1, a_fill=30, border=4)
            self.cache[key] = glow(cd, self.a1, 26, 0.7)
            self.cache[('em', emo)] = glow(emoji_img(emo, int(size * 0.62)), self.a2, 30, 0.8)
        return self.cache[key], self.cache[('em', emo)]

    def scene_default(self, c, t, i):
        sc = self.t['scenes'][i]
        k = eob(t / 0.45)
        card, em = self.card(sc[2])
        if i == len(self.t['scenes']) - 1:
            if 'duo' not in self.cache:
                duo = Image.new('RGBA', (440, 300), (0, 0, 0, 0))
                duo.alpha_composite(couple.mina(260), (-10, 40)); duo.alpha_composite(couple.leo(260), (190, 30))
                self.cache['duo'] = duo
            em = self.cache['duo']
        fl = 14 * math.sin(t * 2.2) + (160 if i == 0 else 0)
        if i in self.pcard:
            # real photo card + small emoji sticker on its corner
            pc = self.pcard[i]
            big = 0.82 if i == 0 else 1.0          # hook scene: smaller + lower so the hook text stays clear
            fl += 70 if i == 0 else 0
            paste(c, pc, W / 2, 720 + fl, scale=(0.75 + 0.25 * k) * big, alpha=clamp(t / 0.2))
            if ('emsm', sc[2]) not in self.cache:
                self.cache[('emsm', sc[2])] = glow(emoji_img(sc[2], 150), self.a2, 20, 0.8)
            paste(c, self.cache[('emsm', sc[2])], W / 2 - 360, 720 + fl - 270, scale=max(0.01, eob((t - 0.15) / 0.45)), rot=10 * math.sin(t * 1.7))
            n = len(self.t['scenes'])
            if 0 < i < n - 1:
                b = self.cache.get(('badge', i))
                if b is None:
                    b = Image.new('RGBA', (120, 120), (0, 0, 0, 0)); d = ImageDraw.Draw(b)
                    d.ellipse([0, 0, 119, 119], fill=self.a1 + (255,))
                    ti = text_img(f'{i:02d}', F(54, 'Black'), (10, 10, 20)); b.alpha_composite(ti, ((120 - ti.width) // 2, (120 - ti.height) // 2))
                    self.cache[('badge', i)] = b
                paste(c, b, W / 2 + 380, 720 - 280 + fl, scale=max(0.01, eob((t - 0.25) / 0.35)))
            hl = self.headline(sc[3])
            kk = eo((t - 0.2) / 0.4)
            paste(c, hl, W / 2 + (1 - kk) * 120, 1180 + (hl.height // 2) - 40 + (90 if i == 0 else 0), alpha=kk)
            return
        paste(c, card, W / 2, 720 + fl, scale=0.6 + 0.4 * k, alpha=clamp(t / 0.2))
        # rotating ring
        if 'ring' not in self.cache:
            r = Image.new('RGBA', (760, 760), (0, 0, 0, 0)); d = ImageDraw.Draw(r)
            for a0 in range(0, 360, 30): d.arc([10, 10, 750, 750], a0, a0 + 14, fill=self.a2 + (160,), width=5)
            d.ellipse([60, 60, 700, 700], outline=self.a1 + (50,), width=2)
            self.cache['ring'] = r
        paste(c, self.cache['ring'], W / 2, 720 + fl, rot=t * 25, scale=0.8 + 0.2 * k, alpha=clamp(t / 0.3) * 0.9)
        paste(c, em, W / 2, 720 + fl * 1.6, scale=max(0.01, eob((t - 0.1) / 0.45)), rot=6 * math.sin(t * 1.7))
        # number badge
        n = len(self.t['scenes'])
        if 0 < i < n - 1:
            b = self.cache.get(('badge', i))
            if b is None:
                b = Image.new('RGBA', (120, 120), (0, 0, 0, 0)); d = ImageDraw.Draw(b)
                d.ellipse([0, 0, 119, 119], fill=self.a1 + (255,))
                ti = text_img(f'{i:02d}', F(54, 'Black'), (10, 10, 20)); b.alpha_composite(ti, ((120 - ti.width) // 2, (120 - ti.height) // 2))
                self.cache[('badge', i)] = b
            paste(c, b, W / 2 + 240, 720 - 240 + fl, scale=max(0.01, eob((t - 0.25) / 0.35)))
        hl = self.headline(sc[3])
        kk = eo((t - 0.2) / 0.4)
        paste(c, hl, W / 2 + (1 - kk) * 120, 1180 + (hl.height // 2) - 40 + (90 if i == 0 else 0), alpha=kk)

    def scene_vs(self, c, t, i):
        sc = self.t['scenes'][i]
        label, rest = sc[3].split(':', 1) if ':' in sc[3] else ('', sc[3])
        left, right = [s.strip() for s in rest.split(' vs ')]
        right = right.split(',')[0]
        for side, (val, flag, x0) in enumerate([(left, '🇰🇷', W / 2 - 250), (right, '🇺🇸', W / 2 + 250)]):
            k = eob((t - 0.15 - side * 0.35) / 0.45)
            key = ('vs', i, side)
            if key not in self.cache:
                cd = glass(440, 560, 50, self.a1 if side == 0 else self.a2, a_fill=30, border=4)
                fi = emoji_img(flag, 170); cd.alpha_composite(fi, ((440 - fi.width) // 2, 70))
                nm = text_img('KOREA' if side == 0 else 'USA', F(48, 'Bold'), (255, 255, 255, 200))
                cd.alpha_composite(nm, ((440 - nm.width) // 2, 270))
                vf = fit_font(val, 380, 120, 60)
                vi = text_img(val, vf, self.a1 if side == 0 else self.a2)
                cd.alpha_composite(vi, ((440 - vi.width) // 2, 380))
                self.cache[key] = glow(cd, self.a1 if side == 0 else self.a2, 24, 0.6)
            paste(c, self.cache[key], x0, 760 + 10 * math.sin(t * 2 + side), scale=max(0.01, k))
        vk = eob((t - 0.8) / 0.3)
        if 'vsb' not in self.cache:
            b = Image.new('RGBA', (150, 150), (0, 0, 0, 0)); d = ImageDraw.Draw(b)
            d.ellipse([0, 0, 149, 149], fill=(255, 255, 255, 255))
            ti = text_img('VS', F(64, 'Black'), (10, 10, 20)); b.alpha_composite(ti, ((150 - ti.width) // 2, (150 - ti.height) // 2))
            self.cache['vsb'] = glow(b, WHITE, 20, 0.8)
        paste(c, self.cache['vsb'], W / 2, 760, scale=max(0.01, vk))
        hl = self.headline(label.strip() or sc[3])
        kk = eo((t - 0.2) / 0.4)
        paste(c, hl, W / 2, 1220, alpha=kk)

    def scene_question(self, c, t, i):
        sc = self.t['scenes'][i]
        q = self.t['hook']
        key = ('q',)
        if key not in self.cache:
            cw = 900
            f = F(66, 'ExtraBold'); lines = wrap(q, f, cw - 120)
            ch = 200 + 84 * len(lines)
            cd = glass(cw, ch, 44, self.a1, a_fill=40, border=3)
            d = ImageDraw.Draw(cd)
            d.ellipse([50, 44, 130, 124], fill=self.a2 + (255,))
            ti = text_img('?', F(56, 'Black'), (10, 10, 20)); cd.alpha_composite(ti, (90 - ti.width // 2, 84 - ti.height // 2))
            d.text((155, 56), 'traveler_question', font=F(36, 'Bold'), fill=(255, 255, 255, 230))
            d.text((155, 98), 'asked about Korea', font=F(28, 'Medium'), fill=(255, 255, 255, 140))
            for li, l in enumerate(lines): d.text((60, 170 + li * 84), l, font=f, fill=WHITE)
            self.cache[key] = glow(cd, self.a1, 24, 0.6)
        k = eob(t / 0.5)
        paste(c, self.cache[key], W / 2, 640 + 8 * math.sin(t * 2), scale=max(0.01, k))
        if 'ans' not in self.cache:
            self.cache['ans'] = glow(text_img('ANSWER  ↓', F(70, 'Black'), self.a1), self.a1, 16, 0.8)
        paste(c, self.cache['ans'], W / 2, 1060 + 10 * math.sin(t * 5), alpha=clamp((t - 1.0) / 0.3))
        if 'hostL' not in self.cache:
            self.cache['hostL'] = avatar_badge(couple.mina(300), 170, self.a1)
            self.cache['hostR'] = avatar_badge(couple.leo(300), 170, self.a2)
        kh = eob((t - 0.15) / 0.4)
        paste(c, self.cache['hostL'], 200, 1250 + 8 * math.sin(t * 3), scale=max(0.01, kh), rot=8)
        paste(c, self.cache['hostR'], W - 200, 1250 + 8 * math.sin(t * 3 + 1), scale=max(0.01, kh), rot=-8)
        em = glow(emoji_img('💬', 150), self.a2, 20, 0.7)
        paste(c, em, W / 2 + 360, 470, scale=max(0.01, eob((t - 0.3) / 0.4)), rot=-10)

    def hook(self, c, t):
        if t > self.dur[0]: return
        key = ('hook',)
        if key not in self.cache:
            txt = self.t['hook'].upper()
            f = fit_font(txt, 900, 130, 96)
            lines = wrap(txt, F(f.size, 'Black'), 900)
            imgs = [text_img(l, F(f.size if len(lines) == 1 else min(f.size + 10, 110), 'Black'), WHITE, 0) for l in lines]
            hh = sum(i.height for i in imgs) + 18 * (len(imgs) - 1)
            im = Image.new('RGBA', (max(i.width for i in imgs) + 20, hh + 10), (0, 0, 0, 0)); y = 0
            for i in imgs: im.alpha_composite(i, ((im.width - i.width) // 2, y)); y += i.height + 18
            Y = (255, 214, 0)
            ims2 = [text_img(l, F(f.size, 'Black'), Y, 8, (20, 14, 0)) for l in lines]
            hh = sum(i.height for i in ims2) + 18 * (len(ims2) - 1)
            im = Image.new('RGBA', (max(i.width for i in ims2) + 20, hh + 10), (0, 0, 0, 0)); y = 0
            for i in ims2: im.alpha_composite(i, ((im.width - i.width) // 2, y)); y += i.height + 18
            self.cache[key] = glow(im, Y, 26, 1.0)
            self.cache['hostL'] = avatar_badge(couple.mina(300), 170, self.a1)
            self.cache['hostR'] = avatar_badge(couple.leo(300), 170, self.a2)
        im = self.cache[key]
        kh = eob((t - 0.15) / 0.4)
        paste(c, self.cache['hostL'], 150, 900 + 8 * math.sin(t * 3), scale=max(0.01, kh), rot=8)
        paste(c, self.cache['hostR'], W - 150, 860 + 8 * math.sin(t * 3 + 1), scale=max(0.01, kh), rot=-8)
        k = eob(t / 0.35)
        out = clamp((self.dur[0] - t) / 0.25)
        paste(c, im, W / 2, 250 + im.height / 2, scale=max(0.01, 0.7 + 0.3 * k), alpha=out)

    def follow(self, c, t):
        n = len(self.t['scenes']) - 1
        tt = t - self.start[n] - self.nd[n] * 0.5
        if tt < 0: return
        if 'fol' not in self.cache:
            b = Image.new('RGBA', (600, 140), (0, 0, 0, 0)); d = ImageDraw.Draw(b)
            d.rounded_rectangle([0, 0, 599, 139], 70, fill=self.a1 + (255,))
            ti = text_img('FOLLOW  +', F(66, 'Black'), (10, 10, 20)); b.alpha_composite(ti, ((600 - ti.width) // 2, (140 - ti.height) // 2))
            self.cache['fol'] = glow(b, self.a1, 26, 1.0)
        if 'ml' not in self.cache:
            self.cache['ml'] = glow(text_img('with Mina & Leo', F(48, 'Bold')), self.a2, 14, 0.8)
        paste(c, self.cache['ml'], W / 2, 1000, alpha=clamp(tt / 0.4))
        paste(c, self.cache['fol'], W / 2, 1420, scale=max(0.01, eob(tt / 0.4)) * (1 + 0.05 * math.sin(tt * 8)))

    def scene_index(self, t):
        return max(i for i in range(len(self.start)) if self.start[i] <= t)

    def frame(self, t):
        si = self.scene_index(t); lt = t - self.start[si]
        c = self.bg(t)
        sc = self.t['scenes'][si]
        if si == 0 and self.series == 'FAQ': self.scene_question(c, lt, si)
        elif ' vs ' in sc[3] and ':' in sc[3]: self.scene_vs(c, lt, si)
        else:
            if si == 0:
                # hook scene: emoji card lower, hook text on top
                self.scene_default(c, lt, si)
            else:
                self.scene_default(c, lt, si)
        if si == 0 and self.series != 'FAQ': self.hook(c, lt)
        if si == 0 and self.series == 'FAQ': pass
        self.chrome(c, t, si)
        if si == len(self.start) - 1: self.follow(c, t)
        self.subtitle(c, t, si)
        if si > 0 and lt < 0.14:
            c.alpha_composite(Image.new('RGBA', (W, H), self.a1 + (int(90 * (1 - lt / 0.14)),)))
        return c.convert('RGB')

    def render(self, out):
        n = int(self.total * FPS)
        p = subprocess.Popen([FFMPEG(), '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
                              '-c:v', 'libx264', '-preset', 'medium', '-crf', '19', '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
        for fi in range(n):
            p.stdin.write(self.frame(fi / FPS).tobytes())
        p.stdin.close(); p.wait()

    # ---------- audio ----------
    def audio(self, out):
        sr = self.sr; N = int((self.total + 0.3) * sr); tt = np.arange(N) / sr
        sid = int(self.t['id']) if str(self.t['id']).isdigit() else sum(map(ord, str(self.t['id'])))
        rng = np.random.default_rng(sid)
        progs = [[[57, 60, 64, 67], [53, 57, 60, 64], [48, 52, 55, 59], [55, 59, 62, 65]],
                 [[50, 53, 57, 60], [55, 59, 62, 65], [48, 52, 55, 59], [57, 60, 64, 67]],
                 [[52, 55, 59, 62], [48, 52, 55, 59], [55, 59, 62, 66], [50, 54, 57, 60]]]
        prog = progs[sid % 3]
        bpm = [96, 104, 110][sid % 3]; beat = 60 / bpm
        def env(x, a, d): return np.where(x < 0, 0, np.minimum(x / a, 1) * np.exp(-x / d))
        mus = np.zeros(N)
        nb = int(self.total / (4 * beat)) + 2
        for bar in range(nb):
            ch = prog[bar % 4]; t0 = bar * 4 * beat
            x = tt - t0; gate = (x >= 0) & (x < 4 * beat)
            for nn in ch:
                f = 440 * 2 ** ((nn - 69) / 12)
                e = np.where(gate, np.minimum(x / 0.3, 1) * (1 - 0.3 * x / (4 * beat)), 0)
                mus += 0.035 * e * (np.sin(2 * np.pi * f * tt) + 0.5 * np.sin(2 * np.pi * f * 1.003 * tt) + 0.2 * np.sin(4 * np.pi * f * tt))
            bf = 440 * 2 ** ((ch[0] - 24 - 69) / 12)
            for b in range(4):
                xb = tt - (t0 + b * beat)
                mus += 0.11 * env(xb, 0.01, 0.3) * np.sin(2 * np.pi * bf * tt)
                if b in (0, 2):
                    fk = 45 + 110 * np.exp(-np.maximum(xb, 0) * 28); ph = np.cumsum(2 * np.pi * fk / sr)
                    mus += 0.32 * env(xb, 0.002, 0.13) * np.sin(ph)
                if b in (1, 3):
                    mus += 0.06 * env(xb, 0.001, 0.08) * rng.standard_normal(N)
                for h in (0, 0.5):
                    xh = tt - (t0 + (b + h) * beat)
                    mus += 0.02 * env(xh, 0.001, 0.025) * rng.standard_normal(N)
            # arpeggio sparkle
            for s in range(8):
                xs = tt - (t0 + s * beat / 2); f = 440 * 2 ** ((ch[s % 4] + 12 - 69) / 12)
                mus += 0.025 * env(xs, 0.003, 0.18) * np.sin(2 * np.pi * f * tt)
        mix = mus * 0.6
        def add(sig, at, g=1.0):
            i = int(at * sr); n = min(len(sig), N - i)
            if n > 0 and i >= 0: mix[i:i + n] += g * sig[:n]
        L = int(0.5 * sr); x = np.arange(L) / sr
        whoosh = 0.12 * np.convolve(rng.standard_normal(L), np.ones(30) / 30, 'same') * 6 * np.sin(np.pi * x / 0.5) ** 2
        pop = 0.25 * np.sin(np.cumsum(2 * np.pi * (500 + 1000 * np.exp(-x * 40)) / sr)) * np.exp(-x * 22)
        ding = 0.18 * (np.sin(2 * np.pi * 1568 * x) + 0.5 * np.sin(2 * np.pi * 2350 * x)) * np.exp(-x * 6)
        for i, s in enumerate(self.start):
            if i > 0: add(whoosh, s - 0.2)
            add(pop, s + 0.12)
        add(ding, self.start[-1] + self.nd[-1] * 0.5)
        vo = np.zeros(N)
        for i, (a, _) in enumerate(self.narr):
            i0 = int((self.start[i] + self.LEAD) * sr); vo[i0:i0 + len(a)] += a[:max(0, N - i0)]
        duck = np.convolve((np.abs(vo) > 0.01).astype(float), np.ones(int(0.25 * sr)) / (0.25 * sr), 'same')
        mix = mix * (1 - 0.6 * np.clip(duck * 3, 0, 1)) + vo * 1.05
        fade = np.minimum(1, (N - np.arange(N)) / (0.8 * sr)); mix *= fade
        mix = mix / np.max(np.abs(mix)) * 0.9
        sf.write(out, mix, sr)


def make_video(tip, wd, out):
    tp = Tip(tip, wd)
    tp.audio(os.path.join(wd, 'audio.wav'))
    tp.render(os.path.join(wd, 'video.mp4'))
    subprocess.run([FFMPEG(), '-y', '-loglevel', 'error', '-i', os.path.join(wd, 'video.mp4'), '-i', os.path.join(wd, 'audio.wav'),
                    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', str(out)], check=True)
    return tp.total


if __name__ == '__main__':
    tips = {x['id']: x for x in json.load(open(sys.argv[1]))}
    tp = Tip(tips[sys.argv[2]], sys.argv[3])
    if len(sys.argv) > 5 and sys.argv[5] == 'still':
        for k, tsec in enumerate(sys.argv[6].split(',')):
            tp.frame(float(tsec)).save(sys.argv[7].replace('.png', f'_{k}.png'))
    else:
        wd = sys.argv[3]
        tp.audio(f'{wd}/audio.wav')
        tp.render(f'{wd}/video.mp4')
        subprocess.run([FFMPEG(), '-y', '-loglevel', 'error', '-i', f'{wd}/video.mp4', '-i', f'{wd}/audio.wav', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k',
                        '-shortest', '-movflags', '+faststart', sys.argv[4]], check=True)
        print('done', sys.argv[2], round(tp.total, 1))
