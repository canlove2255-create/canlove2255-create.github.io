# -*- coding: utf-8 -*-
"""Korea Travel Hacks - weekly horizontal longform renderer (1920x1080).

Real photos only (Wikimedia Commons / Pexels via photos.py). Each spot = one chapter:
  title card ("03 · Gamcheon Culture Village · Busan") -> full-screen photos with slow zoom,
  subtitles at the bottom, a small facts box, chapter progress at the top.
Intro = the week's best photos with the big title, outro = subscribe card.

render(wk, segs, out_mp4) -> (total_seconds, chapter_start_times)
  wk["_chapters"] = [{"place", "place_ko", "region", "num", "photos": [photo dicts], "facts": [...]}, ...]
  segs = [{"kind": "intro"|"card"|"line"|"outro", "ch": int|None, "text": str, "wav": path}, ...]
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1920, 1080, 24
_HERE = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(_HERE, "fonts") + os.sep
WHITE = (255, 255, 255)
SOFT = (236, 226, 210)
GOLD = (240, 196, 110)
XF = 0.45            # cross-fade seconds
MAX_SHOT = 6.5       # a photo stays at most this long, then the next photo of the same spot
GAP_LINE = 0.28
GAP_CARD = 0.9


# ---------------------------------------------------------------- helpers
_font_cache = {}


def F(sz, w="Medium"):
    key = (sz, w)
    if key not in _font_cache:
        f = None
        for name in (f"InterDisplay-{w}.otf", "InterDisplay-Bold.otf", "InterDisplay-Medium.otf"):
            try:
                f = ImageFont.truetype(FD + name, sz)
                break
            except Exception:
                continue
        if f is None:
            for sysf in ("arialbd.ttf" if w in ("Bold", "Black", "ExtraBold") else "arial.ttf", "DejaVuSans.ttf"):
                try:
                    f = ImageFont.truetype(sysf, sz)
                    break
                except Exception:
                    continue
        if f is None:
            try:
                f = ImageFont.load_default(sz)
            except TypeError:
                f = ImageFont.load_default()
        _font_cache[key] = f
    return _font_cache[key]


def KO_FONT(sz):
    """Korean font for the place's Korean name (Windows: Malgun Gothic). None if there is none."""
    key = ("ko", sz)
    if key not in _font_cache:
        f = None
        for name in ("malgunbd.ttf", "malgun.ttf", "C:/Windows/Fonts/malgun.ttf", "NotoSansCJK-Regular.ttc",
                     "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"):
            try:
                f = ImageFont.truetype(name, sz)
                break
            except Exception:
                continue
        _font_cache[key] = f
    return _font_cache[key]


def ease(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def FFMPEG():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return "ffmpeg"


def cover(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * s + 1)), max(h, int(im.height * s + 1))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def wrap(d, txt, f, maxw):
    lines, cur = [], ""
    for w in str(txt).split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit(d, txt, size, weight, maxw, min_size=28):
    f = F(size, weight)
    while d.textlength(txt, font=f) > maxw and size > min_size:
        size -= 4
        f = F(size, weight)
    return f


def shadow_text(base, xy, txt, f, fill, anchor="la", blur=6, alpha=170):
    """Text with a soft dark shadow so it reads on any photo."""
    L = Image.new("RGBA", base.size, (0, 0, 0, 0))
    ImageDraw.Draw(L).text((xy[0] + 2, xy[1] + 3), txt, font=f, fill=(0, 0, 0, alpha), anchor=anchor)
    base.alpha_composite(L.filter(ImageFilter.GaussianBlur(blur)))
    ImageDraw.Draw(base).text(xy, txt, font=f, fill=fill, anchor=anchor)


def vgrad(w, h, top_a, bot_a):
    a = np.linspace(top_a, bot_a, h, dtype=np.float32)[:, None].repeat(w, 1)
    g = np.zeros((h, w, 4), np.uint8)
    g[..., 3] = a.astype(np.uint8)
    return Image.fromarray(g, "RGBA")


# ---------------------------------------------------------------- photos
class Pic:
    """A photo prepared at 1.12x frame size (portrait photos sit on a blurred copy of themselves)."""
    Z = 1.12

    def __init__(self, info):
        im = Image.open(info["path"]).convert("RGB")
        bw, bh = int(W * self.Z), int(H * self.Z)
        ar = im.width / im.height
        if ar >= 1.25:
            base = cover(im, bw, bh)
        else:
            bg = cover(im, bw // 8, bh // 8).filter(ImageFilter.GaussianBlur(4)).resize((bw, bh), Image.BILINEAR)
            bg = Image.fromarray((np.asarray(bg, np.uint16) * 55 // 100).astype(np.uint8))
            ph = int(bh * 0.92)
            pw = int(ph * ar)
            fg = im.resize((pw, ph), Image.LANCZOS)
            bg.paste(fg, ((bw - pw) // 2, (bh - ph) // 2))
            base = bg
        self.base = base
        self.credit = (info.get("credit_en") or "")[:110]
        small = cover(im, W // 8, H // 8).filter(ImageFilter.GaussianBlur(3)).resize((W, H), Image.BILINEAR)
        self.blur = Image.fromarray((np.asarray(small, np.uint16) * 38 // 100 + 10).astype(np.uint8))

    def at(self, lt, direction):
        """Ken Burns: lt = 0..1 through the shot."""
        z = 1.0 + 0.07 * lt
        cw, ch = int(W * self.Z / z), int(H * self.Z / z)
        mx, my = self.base.width - cw, self.base.height - ch
        dx = [0.5, 0.2, 0.8, 0.5][direction % 4]
        dy = [0.5, 0.5, 0.5, 0.25][direction % 4]
        x = int(mx * (dx + (0.5 - dx) * lt))
        y = int(my * (dy + (0.5 - dy) * lt))
        return self.base.crop((x, y, x + cw, y + ch)).resize((W, H), Image.BILINEAR)


# ---------------------------------------------------------------- renderer
class Weekly:
    def __init__(self, wk, segs):
        self.wk = wk
        self.segs = segs
        self.chs = wk["_chapters"]
        self.narr = []
        for s in segs:
            a, sr = sf.read(s["wav"], dtype="float32")
            if a.ndim > 1:
                a = a.mean(1)
            self.narr.append(a)
            self.sr = sr
        self.timing()
        self.pics = {}
        for ch in self.chs:
            for p in ch["photos"]:
                if p["id"] not in self.pics:
                    self.pics[p["id"]] = Pic(p)
        self.shots = self.make_shots()
        self.bottom_base = vgrad(W, 330, 0, 205)
        self.top_base = vgrad(W, 150, 150, 0)
        self._cache = {}

    # ---------- timing ----------
    def timing(self):
        self.start, self.dur = [], []
        t = 0.6
        for i, s in enumerate(self.segs):
            d = len(self.narr[i]) / self.sr
            nxt = self.segs[i + 1]["kind"] if i + 1 < len(self.segs) else None
            if s["kind"] == "card":
                d += GAP_CARD
            elif nxt == "card":
                d += 0.7
            else:
                d += GAP_LINE
            self.start.append(t)
            self.dur.append(d)
            t += d
        self.total = t + 1.6
        self.ch_start = {}
        for i, s in enumerate(self.segs):
            if s["kind"] == "card" and s["ch"] not in self.ch_start:
                self.ch_start[s["ch"]] = self.start[i] - (0.6 if i == 0 else 0.0)
        self.outro_t = next((self.start[i] for i, s in enumerate(self.segs) if s["kind"] == "outro"), self.total)

    # ---------- shots: (t0, t1, kind, ch, pic_id, seg_index_for_overlay, direction) ----------
    def make_shots(self):
        shots = []
        used = {i: 0 for i in range(len(self.chs))}
        hero = [ch["photos"][0]["id"] for ch in self.chs]
        k = 0
        intro_i = 0
        for i, s in enumerate(self.segs):
            t0 = 0.0 if i == 0 else self.start[i]
            t1 = self.start[i] + self.dur[i]
            if s["kind"] == "intro":
                pid = hero[intro_i % len(hero)]
                intro_i += 1
                shots.append([t0, t1, "intro", None, pid, k])
            elif s["kind"] == "card":
                ch = s["ch"]
                shots.append([t0, t1, "card", ch, self.chs[ch]["photos"][0]["id"], k])
            elif s["kind"] == "line":
                ch = s["ch"]
                phs = self.chs[ch]["photos"]
                n = max(1, int(np.ceil((t1 - t0) / MAX_SHOT)))
                for j in range(n):
                    p = phs[used[ch] % len(phs)]
                    used[ch] += 1
                    shots.append([t0 + (t1 - t0) * j / n, t0 + (t1 - t0) * (j + 1) / n, "photo", ch, p["id"], k])
                    k += 1
            else:
                shots.append([t0, t1, "outro", None, hero[0], k])
            k += 1
        shots[-1][1] = self.total
        # merge: same picture continuing in a row -> one shot
        merged = []
        for sh in shots:
            if merged and merged[-1][2] == sh[2] and merged[-1][4] == sh[4] and sh[2] in ("card", "outro"):
                merged[-1][1] = sh[1]
            else:
                merged.append(sh)
        for j, sh in enumerate(merged):
            sh.append(j)                     # direction of the slow zoom
        return merged

    # ---------- layers ----------
    def card_layer(self, ch):
        key = ("card", ch)
        if key in self._cache:
            return self._cache[key]
        c = self.chs[ch]
        bg = self.pics[c["photos"][0]["id"]].blur.convert("RGBA")
        d = ImageDraw.Draw(bg)
        num = f"{c['num']:02d}"
        shadow_text(bg, (W // 2, 330), num, F(190, "Black"), GOLD, anchor="mm", blur=10)
        name = c.get("place") or ""
        f = fit(d, name, 104, "ExtraBold", W - 260, 56)
        lines = wrap(d, name, f, W - 260)[:2]
        y = 520
        for ln in lines:
            shadow_text(bg, (W // 2, y), ln, f, WHITE, anchor="mm", blur=8)
            y += int(f.size * 1.12)
        sub = (c.get("region") or "").upper()
        ko = KO_FONT(44) if c.get("place_ko") else None
        if ko is not None:
            sub = (sub + "   ·   " if sub else "")
        if sub or ko is not None:
            d.line([(W // 2 - 50, y - 10), (W // 2 + 50, y - 10)], fill=GOLD + (255,), width=4)
            f2 = F(46)
            wa = d.textlength(sub, font=f2) if sub else 0
            wb = d.textlength(c["place_ko"], font=ko) if ko is not None else 0
            x0 = W // 2 - (wa + wb) / 2
            if sub:
                shadow_text(bg, (int(x0), y + 50), sub, f2, SOFT, anchor="lm")
            if ko is not None:
                shadow_text(bg, (int(x0 + wa), y + 50), c["place_ko"], ko, SOFT, anchor="lm")
        img = bg.convert("RGB")
        self._cache[key] = img
        return img

    def outro_layer(self):
        key = ("outro",)
        if key in self._cache:
            return self._cache[key]
        bg = self.pics[self.chs[0]["photos"][0]["id"]].blur.convert("RGBA")
        d = ImageDraw.Draw(bg)
        shadow_text(bg, (W // 2, 210), "THANKS FOR WATCHING", F(54, "Bold"), GOLD, anchor="mm")
        cols = 2 if len(self.chs) > 5 else 1
        rows = (len(self.chs) + cols - 1) // cols
        colw = (W - 300) // cols
        for i, c in enumerate(self.chs):
            cx = 150 + (i // rows) * colw
            y = 320 + (i % rows) * 74
            d.text((cx, y), f"{c['num']:02d}", font=F(44, "Bold"), fill=GOLD)
            label = c.get("place", "")
            if c.get("region"):
                label += f"  ·  {c['region']}"
            f = fit(d, label, 42, "Medium", colw - 120, 26)
            d.text((cx + 90, y + 4), label, font=f, fill=WHITE)
        y = 320 + rows * 74 + 50
        msg = self.wk.get("outro_card") or "Subscribe for a new Korea spot every day"
        f = fit(d, msg, 58, "ExtraBold", W - 200, 34)
        bw = d.textlength(msg, font=f) + 90
        d.rounded_rectangle([W / 2 - bw / 2, y, W / 2 + bw / 2, y + 100], 50, fill=(204, 0, 0, 235))
        d.text((W // 2, y + 50), msg, font=f, fill=WHITE, anchor="mm")
        img = bg.convert("RGB")
        self._cache[key] = img
        return img

    def intro_overlay(self):
        key = ("intro_ov",)
        if key in self._cache:
            return self._cache[key]
        g = np.zeros((H, W, 4), np.uint8)
        g[..., 3] = (np.clip(1 - np.abs(np.linspace(-1, 1, H))[:, None] * 1.3, 0, 1) * 120).astype(np.uint8)
        L = Image.fromarray(g, "RGBA")
        d = ImageDraw.Draw(L)
        title = self.wk.get("screen_title") or "Korea Spots This Week"
        f = fit(d, title, 120, "Black", W - 240, 60)
        lines = wrap(d, title, f, W - 240)[:2]
        y = H // 2 - (len(lines) - 1) * f.size * 0.55 - 30
        for ln in lines:
            shadow_text(L, (W // 2, int(y)), ln, f, WHITE, anchor="mm", blur=10, alpha=200)
            y += f.size * 1.1
        label = self.wk.get("week_label") or ""
        if label:
            shadow_text(L, (W // 2, int(y + 20)), label.upper(), F(44, "Bold"), GOLD, anchor="mm")
        self._cache[key] = L
        return L

    def top_band(self, ch):
        key = ("top", ch)
        if key in self._cache:
            return self._cache[key]
        L = self.top_base.copy()
        d = ImageDraw.Draw(L)
        c = self.chs[ch]
        d.rounded_rectangle([60, 44, 150, 104], 14, fill=GOLD + (255,))
        d.text((105, 74), f"{c['num']:02d}", font=F(40, "Black"), fill=(30, 24, 18), anchor="mm")
        name = c.get("place", "")
        d.text((172, 50), name, font=F(42, "Bold"), fill=WHITE)
        nx = 172 + d.textlength(name, font=F(42, "Bold")) + 22
        if c.get("region"):
            d.text((nx, 58), "·  " + c["region"].upper(), font=F(32, "Medium"), fill=SOFT)
        # chapter progress dots (top right)
        n = len(self.chs)
        x0 = W - 70 - n * 30
        for i in range(n):
            col = GOLD + (255,) if i == ch else (WHITE + (230,) if i < ch else (255, 255, 255, 90))
            r = 9 if i == ch else 6
            d.ellipse([x0 + i * 30 - r, 74 - r, x0 + i * 30 + r, 74 + r], fill=col)
        self._cache[key] = L
        return L

    def facts_box(self, ch):
        key = ("facts", ch)
        if key in self._cache:
            return self._cache[key]
        facts = [f for f in (self.chs[ch].get("facts") or []) if f.get("label") and f.get("value")][:3]
        if not facts:
            self._cache[key] = None
            return None
        bw = 560
        tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        rows = []
        for f in facts:
            vl = wrap(tmp, str(f["value"]), F(34, "Bold"), bw - 60)[:2]
            rows.append((str(f["label"]).upper(), vl))
        bh = 40 + sum(44 + 44 * len(v) + 18 for _, v in rows)
        L = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        d = ImageDraw.Draw(L)
        d.rounded_rectangle([0, 0, bw - 1, bh - 1], 26, fill=(16, 14, 12, 175))
        y = 26
        for lab, vl in rows:
            d.text((30, y), lab, font=F(26, "Bold"), fill=GOLD)
            y += 40
            for v in vl:
                d.text((30, y), v, font=F(34, "Bold"), fill=WHITE)
                y += 44
            y += 18
        self._cache[key] = L
        return L

    def bottom_band(self, seg_i, credit):
        key = ("bot", seg_i, credit)
        if key in self._cache:
            return self._cache[key]
        L = self.bottom_base.copy()
        d = ImageDraw.Draw(L)
        text = self.segs[seg_i]["text"] if seg_i < len(self.segs) else ""
        f = F(50, "Bold")
        lines = wrap(d, text, f, W - 360)
        if len(lines) > 2:
            f = F(42, "Bold")
            lines = wrap(d, text, f, W - 300)[:3]
        y = 330 - 70 - (len(lines) - 1) * int(f.size * 1.22)
        for ln in lines:
            shadow_text(L, (W // 2, y), ln, f, WHITE, anchor="mm", blur=5, alpha=220)
            y += int(f.size * 1.22)
        if credit:
            d.text((W - 28, 330 - 14), credit, font=F(20), fill=(255, 255, 255, 150), anchor="rs")
        self._cache[key] = L
        if len(self._cache) > 400:
            for k2 in [k for k in self._cache if k[0] == "bot"][:200]:
                self._cache.pop(k2, None)
        return L

    # ---------- frames ----------
    def visual(self, sh, t):
        t0, t1, kind, ch, pid, si, idx = sh
        lt = (t - t0) / max(0.1, t1 - t0)
        if kind == "card":
            return self.card_layer(ch)
        if kind == "outro":
            return self.outro_layer()
        return self.pics[pid].at(min(max(lt, 0), 1.2), idx)

    def seg_at(self, t):
        i = 0
        for k, s0 in enumerate(self.start):
            if s0 <= t + 1e-6:
                i = k
        return i

    def frame(self, t):
        k = 0
        for j, sh in enumerate(self.shots):
            if sh[0] <= t:
                k = j
        sh = self.shots[k]
        img = self.visual(sh, t)
        if k > 0 and t - sh[0] < XF:
            prev = self.visual(self.shots[k - 1], t)
            img = Image.blend(prev, img, ease((t - sh[0]) / XF))
        c = img.convert("RGBA")
        si = self.seg_at(t)
        seg = self.segs[si]
        kind = sh[2]
        if kind == "intro":
            c.alpha_composite(self.intro_overlay())
        if kind == "photo" and sh[3] is not None:
            c.alpha_composite(self.top_band(sh[3]), (0, 0))
            fb = self.facts_box(sh[3])
            if fb is not None:
                cs = self.ch_start.get(sh[3], 0) + 0
                a = ease((t - cs - 4.0) / 0.6)
                if a > 0:
                    if a < 1:
                        fb = fb.copy()
                        fb.putalpha(fb.getchannel("A").point(lambda v: int(v * a)))
                    c.alpha_composite(fb, (W - fb.width - 50, 150))
        speaking = seg["kind"] in ("line", "intro", "outro") and \
            self.start[si] <= t < self.start[si] + len(self.narr[si]) / self.sr + 0.45
        credit = self.pics[sh[4]].credit if kind in ("photo", "intro") else ""
        if speaking or credit:
            band = self.bottom_band(si if speaking else len(self.segs), credit)
            c.alpha_composite(band, (0, H - band.height))
        if t > self.total - 1.0:
            k2 = (self.total - t) / 1.0
            c = Image.blend(Image.new("RGBA", (W, H), (0, 0, 0, 255)), c, max(0.0, min(1.0, k2)))
        return c.convert("RGB")

    # ---------- sound ----------
    def audio(self, out):
        n = int(self.total * self.sr) + self.sr
        mix = np.zeros(n, np.float32)
        for i, a in enumerate(self.narr):
            s0 = int(self.start[i] * self.sr)
            seg = a[: max(0, n - s0)]
            mix[s0:s0 + len(seg)] += seg
        t = np.arange(n, dtype=np.float32) / self.sr
        chords = [[174.61, 220.0, 261.63, 329.63], [130.81, 164.81, 196.0, 246.94],
                  [146.83, 174.61, 220.0, 261.63], [130.81, 164.81, 196.0, 246.94]]
        seg_len = 4.0
        for k in range(int(self.total / seg_len) + 2):
            ch = chords[k % 4]
            s0 = int(k * seg_len * self.sr)
            s1 = min(n, int((k + 1.3) * seg_len * self.sr))
            if s0 >= n:
                break
            tt = t[s0:s1] - k * seg_len
            env = np.sin(np.pi * np.clip(tt / (seg_len * 1.3), 0, 1)) ** 2
            mix[s0:s1] += sum(np.sin(2 * np.pi * f * tt) for f in ch) * env * 0.010
        for i, s in enumerate(self.segs):          # soft chime on each spot card
            if s["kind"] != "card":
                continue
            s0 = int(max(0, self.start[i] - 0.15) * self.sr)
            L = int(1.2 * self.sr)
            if s0 + L >= n:
                continue
            tt = np.arange(L, dtype=np.float32) / self.sr
            mix[s0:s0 + L] += (np.sin(2 * np.pi * 659.25 * tt) + 0.6 * np.sin(2 * np.pi * 987.77 * tt)) \
                * np.exp(-tt * 4) * 0.05
        end = int(self.total * self.sr)
        fl = int(1.5 * self.sr)
        mix = mix[:end]
        mix[-fl:] *= np.linspace(1, 0, fl, dtype=np.float32)
        mix /= max(1.0, float(np.abs(mix).max()) / 0.95)
        sf.write(out, mix, self.sr)

    def render(self, out, progress=True):
        p = subprocess.Popen([FFMPEG(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                              "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "fast",
                              "-crf", "20", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
        nf = int(self.total * FPS)
        for k in range(nf):
            p.stdin.write(self.frame(k / FPS).tobytes())
            if progress and k % (FPS * 30) == 0:
                print(f"   화면 만드는 중... {k * 100 // max(1, nf)}%", flush=True)
        p.stdin.close()
        p.wait()


def render(wk, segs, out_mp4, workdir):
    r = Weekly(wk, segs)
    wav = os.path.join(workdir, "weekly_audio.wav")
    vid = os.path.join(workdir, "weekly_video.mp4")
    r.audio(wav)
    r.render(vid)
    subprocess.run([FFMPEG(), "-y", "-loglevel", "error", "-i", vid, "-i", wav, "-c:v", "copy", "-c:a", "aac",
                    "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(out_mp4)], check=True)
    times = [(0.0, "Intro")] + [(r.ch_start[i], f"{c['num']:02d} {c.get('place', '')}"
                                 + (f" ({c['region']})" if c.get("region") else ""))
                                for i, c in enumerate(r.chs) if i in r.ch_start]
    if r.outro_t < r.total - 5:
        times.append((r.outro_t, "Recap"))
    return r.total, times


def thumbnail(wk, out_jpg):
    """1280x720: the first spot's best photo + 2 big lines."""
    ch = wk["_chapters"][0]
    im = Image.open(ch["photos"][0]["path"]).convert("RGB")
    TW, TH = 1280, 720
    base = cover(im, TW, TH).convert("RGBA")
    g = np.zeros((TH, TW, 4), np.uint8)
    g[..., 3] = (np.clip(1.15 - np.linspace(0, 1, TW)[None, :] * 1.3, 0, 1) * 200).astype(np.uint8)
    base.alpha_composite(Image.fromarray(g, "RGBA"))
    d = ImageDraw.Draw(base)
    lines = [str(x) for x in (wk.get("thumb_text") or [f"TOP {len(wk['_chapters'])}", "KOREA SPOTS"]) if str(x).strip()][:2]
    y = 170
    for i, ln in enumerate(lines):
        f = fit(d, ln.upper(), 150 if i == 0 else 104, "Black", 760, 50)
        shadow_text(base, (64, y), ln.upper(), f, GOLD if i == 0 else WHITE, blur=10, alpha=230)
        y += int(f.size * 1.08) + 10
    tag = wk.get("week_label") or "THIS WEEK"
    d.rounded_rectangle([64, TH - 130, 64 + d.textlength(tag.upper(), font=F(40, "Bold")) + 50, TH - 66], 32,
                        fill=(204, 0, 0, 240))
    d.text((89, TH - 98), tag.upper(), font=F(40, "Bold"), fill=WHITE, anchor="lm")
    base.convert("RGB").save(out_jpg, quality=92)
    return out_jpg
