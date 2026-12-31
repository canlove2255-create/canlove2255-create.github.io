"""Fictional AI couple hosts for Korea Travel Hacks: Mina & Leo (flat illustration, drawn in code).
Mina: Korean, late 20s, dark brown bob with bangs, red scarf, cream padded coat.
Leo: foreign traveler, late 20s, wavy light-brown hair, navy beanie, olive parka, light stubble.
"""
import math
from PIL import Image, ImageDraw, ImageFilter

S = 4  # supersample

SKIN_M = (247, 214, 190); SKIN_L = (240, 200, 172)
HAIR_M = (52, 34, 28); HAIR_L = (150, 104, 66)
SCARF = (214, 40, 57); COAT_M = (244, 236, 220); COAT_L = (88, 102, 64); BEANIE = (34, 48, 92)
INK = (40, 28, 30)

def _face(d, cx, cy, r, skin, blush=True, smile=1.0, wink=False, s=S):
    d.ellipse([cx - r, cy - r * 1.08, cx + r, cy + r * 1.0], fill=skin)
    # ears
    d.ellipse([cx - r * 1.08, cy - r * 0.1, cx - r * 0.82, cy + r * 0.28], fill=skin)
    d.ellipse([cx + r * 0.82, cy - r * 0.1, cx + r * 1.08, cy + r * 0.28], fill=skin)
    ey = cy + r * 0.05; ex = r * 0.36; er = r * 0.09
    d.ellipse([cx - ex - er, ey - er * 1.3, cx - ex + er, ey + er * 1.3], fill=INK)
    if wink: d.arc([cx + ex - er * 1.6, ey - er, cx + ex + er * 1.6, ey + er * 1.6], 200, 340, fill=INK, width=int(r * 0.05))
    else: d.ellipse([cx + ex - er, ey - er * 1.3, cx + ex + er, ey + er * 1.3], fill=INK)
    # eye shine
    for sx in (-ex, ex):
        if wink and sx > 0: continue
        d.ellipse([cx + sx - er * 0.2, ey - er * 0.9, cx + sx + er * 0.35, ey - er * 0.35], fill=(255, 255, 255))
    if blush:
        for sx in (-1, 1):
            d.ellipse([cx + sx * r * 0.55 - r * 0.15, cy + r * 0.32, cx + sx * r * 0.55 + r * 0.15, cy + r * 0.45], fill=(244, 150, 150))
    d.arc([cx - r * 0.25, cy + r * 0.2, cx + r * 0.25, cy + r * (0.42 + 0.12 * smile)], 15, 165, fill=INK, width=int(r * 0.06))

def mina(size=400, wave=0.0):
    w = h = size * S; im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    cx = w / 2; cy = h * 0.42; r = w * 0.2
    # coat / shoulders
    d.rounded_rectangle([cx - w * 0.36, h * 0.66, cx + w * 0.36, h * 1.1], int(w * 0.16), fill=COAT_M)
    for k in range(3): d.line([(cx - w * 0.33, h * (0.78 + k * 0.08)), (cx + w * 0.33, h * (0.78 + k * 0.08))], fill=(222, 210, 190), width=int(w * 0.008))
    # hair back (bob)
    d.rounded_rectangle([cx - r * 1.32, cy - r * 1.3, cx + r * 1.32, cy + r * 1.05], int(r * 0.7), fill=HAIR_M)
    _face(d, cx, cy, r, SKIN_M)
    # bangs
    d.chord([cx - r * 1.15, cy - r * 1.35, cx + r * 1.15, cy + r * 0.25], 180, 360, fill=HAIR_M)
    d.polygon([(cx - r * 1.05, cy - r * 0.55), (cx - r * 0.2, cy - r * 0.62), (cx - r * 0.55, cy - r * 0.2)], fill=HAIR_M)
    d.polygon([(cx + r * 1.05, cy - r * 0.55), (cx + r * 0.1, cy - r * 0.62), (cx + r * 0.5, cy - r * 0.22)], fill=HAIR_M)
    # hair shine
    d.arc([cx - r * 0.9, cy - r * 1.2, cx + r * 0.2, cy - r * 0.3], 200, 260, fill=(110, 80, 70), width=int(r * 0.07))
    # scarf
    d.rounded_rectangle([cx - r * 1.05, cy + r * 0.95, cx + r * 1.05, cy + r * 1.45], int(r * 0.25), fill=SCARF)
    d.rounded_rectangle([cx + r * 0.25, cy + r * 1.2, cx + r * 0.7, cy + r * 2.4], int(r * 0.15), fill=(190, 30, 46))
    if wave:
        hx = cx - w * 0.34; hy = h * 0.6 - wave * h * 0.05
        d.ellipse([hx - r * 0.3, hy - r * 0.3, hx + r * 0.3, hy + r * 0.3], fill=SKIN_M)
    return im.resize((size, size), Image.LANCZOS)

def leo(size=400, wave=0.0):
    w = h = size * S; im = Image.new('RGBA', (w, h), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    cx = w / 2; cy = h * 0.43; r = w * 0.2
    d.rounded_rectangle([cx - w * 0.38, h * 0.66, cx + w * 0.38, h * 1.1], int(w * 0.16), fill=COAT_L)
    d.polygon([(cx - r * 0.5, h * 0.66), (cx, h * 0.8), (cx + r * 0.5, h * 0.66)], fill=(230, 226, 214))
    d.rectangle([cx - w * 0.01, h * 0.8, cx + w * 0.01, h], fill=(60, 70, 44))
    _face(d, cx, cy, r, SKIN_L, blush=False, smile=1.2)
    # stubble
    d.chord([cx - r * 0.85, cy + r * 0.05, cx + r * 0.85, cy + r * 1.02], 20, 160, fill=(218, 178, 150))
    d.arc([cx - r * 0.25, cy + r * 0.2, cx + r * 0.25, cy + r * 0.56], 15, 165, fill=INK, width=int(r * 0.06))
    # hair poking out
    for k in range(5):
        x = cx - r * 1.0 + k * r * 0.5
        d.ellipse([x - r * 0.28, cy - r * 0.85, x + r * 0.28, cy - r * 0.35], fill=HAIR_L)
    # beanie
    d.chord([cx - r * 1.1, cy - r * 1.6, cx + r * 1.1, cy - r * 0.1], 180, 360, fill=BEANIE)
    d.rounded_rectangle([cx - r * 1.15, cy - r * 0.95, cx + r * 1.15, cy - r * 0.55], int(r * 0.15), fill=(48, 64, 120))
    for k in range(9):
        x = cx - r * 1.0 + k * r * 0.25; d.line([(x, cy - r * 0.92), (x, cy - r * 0.58)], fill=(30, 42, 84), width=int(r * 0.04))
    d.ellipse([cx - r * 0.22, cy - r * 1.72, cx + r * 0.22, cy - r * 1.3], fill=(230, 230, 240))
    return im.resize((size, size), Image.LANCZOS)

def silhouette_pair(height=520, rim=(255, 200, 120), t=0.0):
    """Back view of Mina & Leo standing side by side, holding hands."""
    H = height * S; Wd = int(H * 0.62)
    im = Image.new('RGBA', (Wd, H), (0, 0, 0, 0)); d = ImageDraw.Draw(im)
    body = (8, 8, 14, 255)
    def person(cx, hgt, bob=False, beanie=False, scarf=False, pack=False):
        top = H - hgt; hr = hgt * 0.07; hy = top + hr
        sh_y = top + hr * 2.3; sw = hgt * 0.115; hem_y = H - hgt * (0.16 if bob else 0.34); hw = hgt * (0.14 if bob else 0.125)
        # legs
        lw = hgt * 0.035
        d.rounded_rectangle([cx - lw * 2.1, hem_y - 20, cx - lw * 0.2, H], int(lw), fill=body)
        d.rounded_rectangle([cx + lw * 0.2, hem_y - 20, cx + lw * 2.1, H], int(lw), fill=body)
        # coat: rounded shoulders, flared hem
        d.polygon([(cx - sw, sh_y + hr * 0.4), (cx - sw * 0.6, sh_y - hr * 0.1), (cx + sw * 0.6, sh_y - hr * 0.1), (cx + sw, sh_y + hr * 0.4), (cx + hw, hem_y), (cx - hw, hem_y)], fill=body)
        d.ellipse([cx - sw, sh_y - hr * 0.2, cx - sw + hr * 1.2, sh_y + hr], fill=body)
        d.ellipse([cx + sw - hr * 1.2, sh_y - hr * 0.2, cx + sw, sh_y + hr], fill=body)
        # neck + head
        d.rectangle([cx - hr * 0.4, hy, cx + hr * 0.4, sh_y], fill=body)
        if bob:
            d.ellipse([cx - hr * 1.1, hy - hr * 1.05, cx + hr * 1.1, hy + hr * 1.0], fill=body)
            d.rounded_rectangle([cx - hr * 1.18, hy - hr * 0.3, cx + hr * 1.18, hy + hr * 1.25], int(hr * 0.4), fill=body)
        else:
            d.ellipse([cx - hr, hy - hr, cx + hr, hy + hr * 1.05], fill=body)
        if beanie:
            d.chord([cx - hr * 1.05, hy - hr * 1.3, cx + hr * 1.05, hy + hr * 0.3], 180, 360, fill=(24, 32, 64, 255))
            d.ellipse([cx - hr * 0.3, hy - hr * 1.55, cx + hr * 0.3, hy - hr * 0.95], fill=(24, 32, 64, 255))
        if scarf:
            d.rounded_rectangle([cx - hr * 1.05, sh_y - hr * 0.55, cx + hr * 1.05, sh_y + hr * 0.15], int(hr * 0.3), fill=(176, 26, 40, 255))
            d.rounded_rectangle([cx + hr * 0.2, sh_y - hr * 0.2, cx + hr * 0.7, sh_y + hr * 1.6], int(hr * 0.2), fill=(150, 22, 36, 255))
        if pack:
            d.rounded_rectangle([cx - sw * 0.75, sh_y + hr * 0.3, cx + sw * 0.75, sh_y + hgt * 0.27], int(hr * 0.5), fill=(16, 16, 26, 255))
        return sh_y, sw
    mh = H * 0.84; lh = H * 0.94
    mx = Wd * 0.32; lx = Wd * 0.7
    msy, msw = person(mx, mh, bob=True, scarf=True)
    lsy, lsw = person(lx, lh, beanie=True, pack=True)
    hx = (mx + lx) / 2; hyy = H - mh * 0.47
    aw = int(mh * 0.045)
    d.line([(mx + msw * 0.85, msy + mh * 0.03), (hx, hyy)], fill=body, width=aw)
    d.line([(lx - lsw * 0.85, lsy + lh * 0.03), (hx, hyy)], fill=body, width=aw)
    d.ellipse([hx - aw * 0.8, hyy - aw * 0.8, hx + aw * 0.8, hyy + aw * 0.8], fill=body)
    im = im.resize((Wd // S, H // S), Image.LANCZOS)
    from PIL import ImageChops
    a = im.getchannel('A')
    rl = ImageChops.subtract(a.filter(ImageFilter.MaxFilter(5)), a).filter(ImageFilter.GaussianBlur(2))
    rimim = Image.new('RGBA', im.size, rim + (0,)); rimim.putalpha(rl.point(lambda v: int(v * 0.85)))
    out = Image.new('RGBA', im.size, (0, 0, 0, 0)); out.alpha_composite(rimim); out.alpha_composite(im)
    return out

if __name__ == '__main__':
    import sys
    c = Image.new('RGBA', (1200, 600), (20, 22, 50, 255))
    c.alpha_composite(mina(400), (60, 100)); c.alpha_composite(leo(400), (420, 100))
    sp = silhouette_pair(520); c.alpha_composite(sp, (820, 60))
    c.convert('RGB').save(sys.argv[1])
