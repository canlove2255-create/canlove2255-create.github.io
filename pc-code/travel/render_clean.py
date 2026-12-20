"""Korea Travel Hacks - clean real-photo style (beige, one real photo per scene, one short line).
Same input as render_tip.make_video: tip dict with scenes [visual, text, emoji, label], wd/n{i}.wav narration.
Photos come from photos.py (Pexels if key, else Wikimedia Commons, free licenses only).
"""
import os, sys, math, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, soundfile as sf
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageEnhance

W, H, FPS = 1080, 1920, 30
_HERE = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(_HERE, 'fonts') + os.sep
BG = (238, 233, 225); INK = (28, 28, 28); GREY = (112, 106, 98); LINE = (185, 168, 140)
PW, PH = 900, 1080          # portrait photo frame
PY = 300                    # photo top
NO_PHOTO = {'', 'save', 'follow', 'link', 'question', 'subscribe'}


def F(sz, w='Medium'): return ImageFont.truetype(FD + f'InterDisplay-{w}.otf', sz)


def FFMPEG():
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return 'ffmpeg'


def cover(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((max(w, int(im.width * s + 1)), max(h, int(im.height * s + 1))), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


def ease(t): t = min(max(t, 0), 1); return t * t * (3 - 2 * t)


def spaced(d, cx, y, txt, f, fill, sp):
    ws = [d.textlength(ch, font=f) for ch in txt]
    x = cx - (sum(ws) + sp * (len(txt) - 1)) / 2
    for ch, w in zip(txt, ws):
        d.text((x, y), ch, font=f, fill=fill); x += w + sp


def wrap(d, txt, f, maxw):
    lines, cur = [], ''
    for w in txt.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) <= maxw or not cur: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines


def queries(t):
    generic = ['Seoul skyline', 'Seoul cityscape night', 'Gyeongbokgung Palace', 'Bukchon Hanok Village',
               'Han River Seoul', 'Namsan Seoul Tower']
    if t.get('_photo_qs'):                       # list of query lists per scene (restyle script)
        return [list(q) + generic[i % 6:] + generic[:i % 6] for i, q in enumerate(t['_photo_qs'])]
    given = t.get('_photo_q') or []
    out = []
    for i, sc in enumerate(t['scenes']):
        v = (sc[0] or '').strip()
        q = [given[i]] if i < len(given) and given[i] else []
        if v.lower() not in NO_PHOTO:
            q += [f'{v} Seoul', f'{v} Korea', v]
        q += generic[i % 6:] + generic[:i % 6]       # every scene gets a real photo (city / landmark fallback)
        out.append(q)
    return out


class Clean:
    def __init__(self, t, wd):
        self.t = t
        self.narr = [sf.read(f'{wd}/n{i}.wav') for i in range(len(t['scenes']))]
        self.sr = self.narr[0][1]
        nd = [len(a) / self.sr for a, _ in self.narr]
        self.LEAD = 0.35
        self.dur = [n + 0.5 for n in nd]; self.dur[-1] += 1.0  # 2026-12-20: 25초 안 목표
        self.start = np.cumsum([0] + self.dur[:-1]).tolist(); self.total = sum(self.dur)
        found = [None] * len(t['scenes'])
        try:
            import photos
            found = photos.find_many(queries(t), prefer='pexels', always=True)
            t['_credits'] = photos.credits(found, 'en')
            print(f"   photos: {sum(1 for p in found if p)}/{len(found)} scenes")
        except Exception as e:
            print(f'   (photos skipped: {e})')
        self.found = found
        self.photos = {}
        for i, ph in enumerate(found):
            if not ph: continue
            try:
                im = Image.open(ph['path']).convert('RGB')
                pw, ph_ = (PW, PH) if im.width < im.height * 1.15 else (960, 720)
                im = cover(im, int(pw * 1.08), int(ph_ * 1.08))
                self.photos[i] = (ImageEnhance.Color(im).enhance(0.92), pw, ph_)
            except Exception as e:
                print(f'   (photo {i} skipped: {e})')
        self.chrome = self.make_chrome()
        self.layers = [self.scene_layer(i) for i in range(len(t['scenes']))]

    def py(self, i):
        return PY if self.photos[i][2] == PH else 460

    def make_chrome(self):
        C = Image.new('RGBA', (W, H), BG + (255,)); d = ImageDraw.Draw(C)
        spaced(d, W / 2, 160, 'KOREA  TRAVEL  HACKS', F(30), GREY, 6)
        return C

    def scene_layer(self, i):
        sc = self.t['scenes'][i]
        L = Image.new('RGBA', (W, H), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
        has = i in self.photos
        label = self.t['hook'] if i == 0 and self.t.get('hook') else sc[3]
        big = F(66 if has else 84, 'Bold')
        lines = wrap(d, label, big, 940)[:2]
        ty = (self.py(i) + self.photos[i][2] + 70) if has else 760
        if not has:
            d.line([(W / 2 - 40, ty - 90), (W / 2 + 40, ty - 90)], fill=LINE, width=3)
        for k, ln in enumerate(lines):
            d.text((W / 2, ty + k * int(big.size * 1.18)), ln, font=big, fill=INK, anchor='mt')
        y = ty + len(lines) * int(big.size * 1.18) + 22
        small = F(38)
        for k, ln in enumerate(wrap(d, sc[1], small, 900)[:3]):     # the spoken line, small and grey
            d.text((W / 2, y + k * 52), ln, font=small, fill=GREY, anchor='mt')
        ph = self.found[i] if i < len(self.found) else None
        if has and ph and ph.get('credit_en'):
            d.text((W / 2, H - 110), ph['credit_en'][:80], font=F(22), fill=(160, 152, 142), anchor='mm')
        return L

    def frame(self, t):
        si = max(k for k in range(len(self.start)) if self.start[k] <= t + 1e-6)
        lt = t - self.start[si]
        c = self.chrome.copy()
        if si in self.photos:
            im, pw, ph = self.photos[si]
            z = 1.0 + 0.06 * (lt / self.dur[si])                    # slow zoom
            cw, ch = int(pw * 1.08 / z), int(ph * 1.08 / z)
            x0, y0 = (im.width - cw) // 2, (im.height - ch) // 2
            crop = im.crop((x0, y0, x0 + cw, y0 + ch)).resize((pw, ph), Image.BILINEAR).convert('RGBA')
            crop.putalpha(int(255 * ease(lt / 0.5)))
            c.alpha_composite(crop, ((W - pw) // 2, self.py(si)))
        a = ease((lt - 0.15) / 0.5)
        L = self.layers[si]
        if a < 1:
            L = L.copy(); L.putalpha(L.getchannel('A').point(lambda v: int(v * a)))
        c.alpha_composite(L, (0, int(14 * (1 - a))))
        d = ImageDraw.Draw(c)
        d.line([(90, H - 160), (90 + (W - 180) * t / self.total, H - 160)], fill=LINE, width=3)
        return c.convert('RGB')

    def audio(self, out):
        n = int(self.total * self.sr) + self.sr
        mix = np.zeros(n, np.float32)
        for i, (a, _) in enumerate(self.narr):
            if a.ndim > 1: a = a.mean(1)
            s0 = int((self.start[i] + self.LEAD) * self.sr)
            mix[s0:s0 + len(a)] += a.astype(np.float32)[: max(0, n - s0)]
        t = np.arange(n) / self.sr
        chords = [[174.61, 220.0, 261.63, 329.63], [130.81, 164.81, 196.0, 246.94]]
        seg = 4.0
        for k in range(int(self.total / seg) + 2):          # quiet warm pad
            ch = chords[k % 2]; s0 = int(k * seg * self.sr); s1 = min(n, int((k + 1.3) * seg * self.sr))
            if s0 >= n: break
            tt = t[s0:s1] - k * seg
            env = np.sin(np.pi * np.clip(tt / (seg * 1.3), 0, 1)) ** 2
            mix[s0:s1] += sum(np.sin(2 * np.pi * f * tt) for f in ch) * env * 0.012
        end = int(self.total * self.sr); fl = int(1.0 * self.sr)
        mix[end - fl:end] *= np.linspace(1, 0, fl); mix = mix[:end]
        mix /= max(1.0, np.abs(mix).max() / 0.95)
        sf.write(out, mix, self.sr)

    def render(self, out):
        p = subprocess.Popen([FFMPEG(), '-y', '-loglevel', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}',
                              '-r', str(FPS), '-i', '-', '-c:v', 'libx264', '-preset', 'medium', '-crf', '19',
                              '-pix_fmt', 'yuv420p', out], stdin=subprocess.PIPE)
        for k in range(int(self.total * FPS)):
            p.stdin.write(self.frame(k / FPS).tobytes())
        p.stdin.close(); p.wait()


def make_video(tip, wd, out):
    s = Clean(tip, wd)
    s.audio(os.path.join(wd, 'audio.wav'))
    s.render(os.path.join(wd, 'video.mp4'))
    subprocess.run([FFMPEG(), '-y', '-loglevel', 'error', '-i', os.path.join(wd, 'video.mp4'), '-i', os.path.join(wd, 'audio.wav'),
                    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', str(out)], check=True)
    return s.total
