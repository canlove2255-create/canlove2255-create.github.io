"""Korea Travel Hacks - real-photo tourist spot style (same look as the ENON STAY shorts).

Blurred photo background + large rounded photo card that changes 2 times per scene
(cross-fade + slow zoom), one big line + a small subtitle line, photo credit under the card.
Only photos of the place itself are used: a photo must mention the place name
(file title / category / description), otherwise it is skipped.

Same interface as render_clean.make_video(tip, wd, out):
  tip["scenes"] = [[visual, text, emoji, label], ...], narration wd/n{i}.wav
  tip["_photo_lists"] = per-scene list of search words (from the script's "photos")
  tip["place"], tip["place_ko"], tip["region"] (optional)
"""
import os, re, sys, subprocess
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, soundfile as sf
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageEnhance

W, H, FPS = 1080, 1920, 30
_HERE = os.path.dirname(os.path.abspath(__file__))
FD = os.path.join(_HERE, 'fonts') + os.sep
WHITE = (255, 255, 255); SOFT = (236, 226, 210); LINE = (214, 190, 150)
CW = 980                 # photo card width
XF = 0.45                # cross-fade seconds
PER_SCENE = 2            # photos per scene (1 if the scene is short)
GENERIC = {'park', 'village', 'culture', 'cultural', 'market', 'temple', 'street', 'the', 'of', 'tower',
           'station', 'mountain', 'mt', 'beach', 'palace', 'lake', 'korea', 'south', 'city', 'night',
           'alley', 'road', 'hill', 'island', 'traditional', 'museum', 'square', 'bridge', 'and', 'old',
           'grand', 'national', 'folk', 'food', 'cable', 'car', 'observatory', 'view', 'garden', 'pond'}


def F(sz, w='Medium'): return ImageFont.truetype(FD + f'InterDisplay-{w}.otf', sz)
def ease(t): t = min(max(t, 0), 1); return t * t * (3 - 2 * t)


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


def spaced(d, cx, y, txt, f, fill, sp):
    ws = [d.textlength(ch, font=f) for ch in txt]; x = cx - (sum(ws) + sp * (len(txt) - 1)) / 2
    for ch, w in zip(txt, ws): d.text((x, y), ch, font=f, fill=fill); x += w + sp


def wrap(d, txt, f, maxw):
    lines, cur = [], ''
    for w in txt.split():
        t = (cur + ' ' + w).strip()
        if d.textlength(t, font=f) <= maxw or not cur: cur = t
        else: lines.append(cur); cur = w
    if cur: lines.append(cur)
    return lines


def place_keywords(t):
    """'Gamcheon Culture Village' + '감천문화마을' -> ['gamcheon', '감천문화마을', '감천']"""
    if t.get('place_keywords'):
        return [k.lower() for k in t['place_keywords']]
    region = (t.get('region') or '').lower()
    out = []
    for w in re.findall(r"[A-Za-z][A-Za-z'-]+", t.get('place') or ''):
        w = w.lower().strip("'")
        if len(w) >= 4 and w not in GENERIC and w != region and w not in out:
            out.append(w)
    ko = (t.get('place_ko') or '').strip()
    if ko:
        out += [ko, ko[:2]] if len(ko) > 2 else [ko]
    return out


class Photo:
    def __init__(self, info):
        im = Image.open(info['path']).convert('RGB')
        ar = im.width / im.height
        ch = min(int(CW / max(ar, 0.72)), 1100)
        self.cw, self.ch = CW, ch
        big = cover(im, int(CW * 1.08), int(ch * 1.08))
        self.card = ImageEnhance.Color(big.filter(ImageFilter.UnsharpMask(2, 50, 2))).enhance(0.95)
        mask = Image.new('L', (CW, ch), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, CW - 1, ch - 1], 30, fill=255)
        self.mask = mask
        small = cover(im, W // 6, H // 6).filter(ImageFilter.GaussianBlur(5))
        bg = small.resize((W + 60, H + 60), Image.BILINEAR)
        a = np.asarray(bg, np.float32) * 0.42 + np.array((18, 16, 14), np.float32)
        self.bg = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
        self.credit = (info.get('credit_en') or '')[:90]

    def card_at(self, z):
        cw, ch = int(self.cw * 1.08 / z), int(self.ch * 1.08 / z)
        x0, y0 = (self.card.width - cw) // 2, (self.card.height - ch) // 2
        im = self.card.crop((x0, y0, x0 + cw, y0 + ch)).resize((self.cw, self.ch), Image.BILINEAR).convert('RGBA')
        im.putalpha(self.mask)
        return im


class Spots:
    def __init__(self, t, wd):
        self.t = t
        n = len(t['scenes'])
        self.narr = [sf.read(f'{wd}/n{i}.wav') for i in range(n)]
        self.sr = self.narr[0][1]
        nd = [len(a) / self.sr for a, _ in self.narr]
        self.LEAD = 0.35
        self.dur = [x + 0.5 for x in nd]; self.dur[-1] += 1.0  # 2026-12-20: 25초 안 목표로 장면 사이 여유 줄임
        self.start = np.cumsum([0] + self.dur[:-1]).tolist(); self.total = sum(self.dur)
        self.pick_photos()
        self.shadow = {}
        self.top = self.make_top()
        self.text = [self.text_layer(i) for i in range(n)]

    # ---------- photos: only the place itself ----------
    def pick_photos(self):
        import photos
        t = self.t
        must = place_keywords(t)
        place_q = [q for q in [t.get('place'), t.get('place_ko'),
                               f"{t.get('place', '')} {t.get('region', '')}".strip()] if q]
        lists = t.get('_photo_lists') or [[] for _ in t['scenes']]
        seen, per_scene, used = set(), [], []
        for i in range(len(t['scenes'])):
            want = PER_SCENE if self.dur[i] >= 3.0 else 1
            qs = [q for q in (lists[i] if i < len(lists) else []) if q] + place_q
            got = []
            for _ in range(want):
                ph = photos.find(qs, prefer='commons', avoid=seen, must=must)
                if not ph:
                    break
                seen.add(ph['id']); got.append(ph); used.append(ph)
            per_scene.append(got)
        if not used:
            raise RuntimeError(f"'{t.get('place')}' 장소 사진을 하나도 못 찾아서 이 영상은 건너뜀 (다음 실행 때 다시 시도)")
        k = 0
        for i, got in enumerate(per_scene):          # scenes without their own photo reuse this place's photos
            if not got:
                per_scene[i] = [used[k % len(used)]]; k += 1
        print(f"   photos: {len(used)} of '{t.get('place')}' (keywords {must})")
        t['_credits'] = photos.credits(used, 'en')
        self.ph = {}
        for p in used:
            if p['id'] not in self.ph:
                self.ph[p['id']] = Photo(p)
        self.shots = []
        for i, got in enumerate(per_scene):
            seg = self.dur[i] / len(got)
            for j, p in enumerate(got):
                self.shots.append((self.start[i] + j * seg, self.start[i] + (j + 1) * seg, p['id'], i))
        self.scene_first = [got[0]['id'] for got in per_scene]

    # ---------- layers ----------
    def make_top(self):
        L = Image.new('RGBA', (W, 260), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
        region = (self.t.get('region') or 'Korea').upper()
        top = 'KOREA' if region == 'KOREA' else f'{region}  ·  KOREA'
        spaced(d, W / 2, 120, top, F(30), WHITE + (190,), 7)
        return L

    def text_layer(self, i):
        sc = self.t['scenes'][i]
        L = Image.new('RGBA', (W, 520), (0, 0, 0, 0)); d = ImageDraw.Draw(L)
        label = self.t['hook'] if i == 0 and self.t.get('hook') else sc[3]
        f = F(72, 'Bold')
        while d.textlength(label, font=f) > W - 120 and f.size > 44: f = F(f.size - 4, 'Bold')
        d.line([(W / 2 - 36, 40), (W / 2 + 36, 40)], fill=LINE + (255,), width=3)
        lines = wrap(d, label, f, W - 120)[:2]
        y = 120
        for ln in lines:
            d.text((W / 2, y), ln, font=f, fill=WHITE, anchor='mm'); y += int(f.size * 1.15)
        sub = self.t.get('place') if i == 0 and self.t.get('place') else sc[1]
        sf_ = F(40)
        y += 30
        for ln in wrap(d, sub, sf_, W - 160)[:3]:
            d.text((W / 2, y), ln, font=sf_, fill=SOFT, anchor='mm'); y += 54
        return L

    def card_y(self, p):
        return max(230, (H - (p.ch + 400)) // 2)

    def shot_at(self, t):
        for k, sh in enumerate(self.shots):
            if sh[0] <= t < sh[1]: return k
        return len(self.shots) - 1

    def draw_shot(self, c, k, t, alpha):
        t0, t1, pid, si = self.shots[k]; p = self.ph[pid]
        lt = (t - t0) / max(0.1, t1 - t0)
        off = int(30 * min(lt, 1.5))
        layer = Image.new('RGBA', (W, H), (0, 0, 0, 0))
        layer.alpha_composite(p.bg.crop((off, off, off + W, off + H)).convert('RGBA'))
        cy = self.card_y(p)
        key = (p.cw, p.ch)
        if key not in self.shadow:
            sh = Image.new('RGBA', (p.cw + 60, p.ch + 60), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle([30, 40, p.cw + 30, p.ch + 40], 34, fill=(0, 0, 0, 110))
            self.shadow[key] = sh.filter(ImageFilter.GaussianBlur(18))
        layer.alpha_composite(self.shadow[key], ((W - p.cw) // 2 - 30, cy - 30))
        layer.alpha_composite(p.card_at(1.0 + 0.05 * min(lt, 1.5)), ((W - p.cw) // 2, cy))
        if p.credit:
            ImageDraw.Draw(layer).text(((W + p.cw) // 2 - 6, cy + p.ch + 14), p.credit, font=F(22),
                                       fill=WHITE + (170,), anchor='ra')
        if alpha < 1:
            layer.putalpha(layer.getchannel('A').point(lambda v: int(v * alpha)))
        c.alpha_composite(layer)

    def frame(self, t):
        c = Image.new('RGBA', (W, H), (20, 18, 16, 255))
        k = self.shot_at(t); t0 = self.shots[k][0]
        if k > 0 and t - t0 < XF:
            self.draw_shot(c, k - 1, t, 1.0)
            self.draw_shot(c, k, t, ease((t - t0) / XF))
        else:
            self.draw_shot(c, k, t, 1.0)
        c.alpha_composite(self.top)
        si = max(i for i in range(len(self.start)) if self.start[i] <= t + 1e-6)
        lt = t - self.start[si]
        a = 1.0 if si == 0 else ease((lt - 0.1) / 0.5)          # first frame = thumbnail, fully drawn
        L = self.text[si]
        if a < 1:
            L = L.copy(); L.putalpha(L.getchannel('A').point(lambda v: int(v * a)))
        p0 = self.ph[self.scene_first[si]]
        ty = min(1380, self.card_y(p0) + p0.ch + 40)
        c.alpha_composite(L, (0, ty + int(16 * (1 - a))))
        d = ImageDraw.Draw(c)
        d.line([(90, H - 110), (90 + (W - 180) * t / self.total, H - 110)], fill=LINE, width=3)
        if t > self.total - 0.6:
            k2 = (self.total - t) / 0.6
            c = Image.blend(Image.new('RGBA', (W, H), (0, 0, 0, 255)), c, max(0, min(1, k2)))
        return c.convert('RGB')

    # ---------- sound: voice + quiet warm pad + soft pluck on photo change ----------
    def audio(self, out):
        n = int(self.total * self.sr) + self.sr
        mix = np.zeros(n, np.float32)
        for i, (a, _) in enumerate(self.narr):
            if a.ndim > 1: a = a.mean(1)
            s0 = int((self.start[i] + self.LEAD) * self.sr)
            mix[s0:s0 + len(a)] += a.astype(np.float32)[: max(0, n - s0)]
        t = np.arange(n) / self.sr
        chords = [[174.61, 220.0, 261.63, 329.63], [130.81, 164.81, 196.0, 246.94],
                  [146.83, 174.61, 220.0, 261.63], [130.81, 164.81, 196.0, 246.94]]
        seg = 4.0
        for k in range(int(self.total / seg) + 2):
            ch = chords[k % 4]; s0 = int(k * seg * self.sr); s1 = min(n, int((k + 1.3) * seg * self.sr))
            if s0 >= n: break
            tt = t[s0:s1] - k * seg
            env = np.sin(np.pi * np.clip(tt / (seg * 1.3), 0, 1)) ** 2
            mix[s0:s1] += sum(np.sin(2 * np.pi * f * tt) for f in ch) * env * 0.013
        for (t0, _, _, _) in self.shots[1:]:
            s0 = int(t0 * self.sr); L = int(0.9 * self.sr)
            if s0 + L >= n: continue
            tt = np.arange(L) / self.sr
            mix[s0:s0 + L] += (np.sin(2 * np.pi * 523.25 * tt) + 0.5 * np.sin(2 * np.pi * 784 * tt)) * np.exp(-tt * 6) * 0.03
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
    s = Spots(tip, wd)
    s.audio(os.path.join(wd, 'audio.wav'))
    s.render(os.path.join(wd, 'video.mp4'))
    subprocess.run([FFMPEG(), '-y', '-loglevel', 'error', '-i', os.path.join(wd, 'video.mp4'), '-i', os.path.join(wd, 'audio.wav'),
                    '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-shortest', '-movflags', '+faststart', str(out)], check=True)
    return s.total
