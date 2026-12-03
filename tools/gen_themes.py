#!/usr/bin/env python3
# F-Music theme backgrounds, generated procedurally (original work, GPL-3.0-or-later).
# Usage: python3 tools/gen_themes.py   (needs numpy + Pillow)
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H = 1080, 2340
OUT = os.path.join(os.path.dirname(__file__), '..', 'app', 'assets', 'tema')


def base(top, bottom):
    t = np.linspace(0, 1, H)[:, None, None]
    a, b = np.array(top, float), np.array(bottom, float)
    return np.broadcast_to(a * (1 - t) + b * t, (H, W, 3)).copy()


def blob(img, cx, cy, rx, ry, color, strength):
    y, x = np.mgrid[0:H, 0:W]
    d = ((x - cx * W) / (rx * W)) ** 2 + ((y - cy * H) / (ry * H)) ** 2
    m = np.exp(-d * 2.2)[..., None] * strength
    img[:] = img * (1 - m) + np.array(color, float) * m


def save(img, name):
    Image.fromarray(np.clip(img, 0, 255).astype('uint8')).save(os.path.join(OUT, name), quality=88)


def stars(img, rng, n, maxv):
    for _ in range(n):
        x, y = rng.integers(0, W), rng.integers(0, H)
        img[y, x] = np.maximum(img[y, x], rng.integers(40, maxv))


def main():
    rng = np.random.default_rng(622)
    os.makedirs(OUT, exist_ok=True)
    # yildiz: deep night with sparse stars
    im = base((5, 6, 11), (3, 4, 8)); stars(im, rng, 2600, 150); save(im, 'yildiz.jpg')
    # gunbatimi: purple to warm red
    im = base((63, 24, 74), (90, 36, 47)); blob(im, .7, .95, .6, .2, (120, 60, 55), .7); save(im, 'gunbatimi.jpg')
    # sisli: dark fog over a horizon
    im = base((9, 11, 15), (43, 52, 65)); blob(im, .6, .5, .5, .08, (35, 60, 110), .55)
    im[int(H * .62):] *= 0.9; save(im, 'sisli.jpg')
    # kirmizimavi: red/blue lights on black
    im = base((23, 32, 48), (4, 2, 4)); blob(im, .55, .22, .45, .16, (80, 100, 170), .8)
    blob(im, .35, .38, .4, .18, (130, 40, 90), .7); save(im, 'kirmizimavi.jpg')
    # bokeh: silver with soft circles
    im = base((155, 163, 174), (197, 203, 213))
    layer = Image.new('L', (W, H), 0); dr = ImageDraw.Draw(layer)
    for _ in range(45):
        r = int(rng.integers(25, 90)); x, y = int(rng.integers(0, W)), int(rng.integers(0, H))
        dr.ellipse((x - r, y - r, x + r, y + r), fill=int(rng.integers(30, 70)))
    layer = np.asarray(layer.filter(ImageFilter.GaussianBlur(3)), float)[..., None] / 255
    im = im * (1 - layer) + 255 * layer; save(im, 'bokeh.jpg')


if __name__ == '__main__':
    main()
