#!/usr/bin/env python3
# F-Music theme backgrounds, generated procedurally (original work, GPL-3.0-or-later).
# Usage: python3 tools/gen_themes.py   (needs numpy + Pillow)
"""Five vivid, distinct phone-wallpaper backgrounds (1080x2340).

All pixels come from this script (gradients, blobs, noise, drawn circles
and silhouettes). Nothing is downloaded or taken from a generative model.
The middle band is kept calmer and dark enough for white UI text.
"""
import os
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 2340
OUT = os.path.join(os.path.dirname(__file__), '..', 'app', 'assets', 'tema')
SEED = 622


def _yyxx():
    y = np.linspace(0, 1, H, dtype=np.float32)[:, None]
    x = np.linspace(0, 1, W, dtype=np.float32)[None, :]
    return y, x


def vertical_gradient(stops):
    """stops: list of (t, (r,g,b)) with t in 0..1, colors 0..255."""
    stops = sorted(stops, key=lambda s: s[0])
    t = np.linspace(0, 1, H, dtype=np.float32)
    out = np.empty((H, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        mask = (t >= t0) & (t <= t1 if i == len(stops) - 2 else t < t1)
        if not np.any(mask):
            continue
        u = (t[mask] - t0) / max(t1 - t0, 1e-6)
        u = u[:, None]
        out[mask] = (1 - u) * np.array(c0, np.float32) + u * np.array(c1, np.float32)
    img = np.empty((H, W, 3), dtype=np.float32)
    img[:] = out[:, None, :]
    return img


def _mask3(mask, strength=1.0):
    m = np.asarray(mask, np.float32) * strength
    if m.ndim == 1:
        m = m[:, None]
    if m.ndim == 2:
        m = m[..., None]
    return np.clip(m, 0, 1)


def screen(img, color, mask):
    c = np.array(color, np.float32)
    overlay = c * _mask3(mask)
    img[:] = 255 - (255 - img) * (255 - overlay) / 255


def add_color(img, color, mask, strength=1.0):
    c = np.array(color, np.float32)
    img[:] = img + (c - img) * _mask3(mask, strength)


def soft_blob(cx, cy, rx, ry, power=2.2):
    y, x = _yyxx()
    d = ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2
    return np.exp(-d * power).astype(np.float32)


def fractal_noise(rng, octaves=5, base=6, aspect=None):
    aspect = aspect or (W / H)
    acc = np.zeros((H, W), dtype=np.float32)
    total = 0.0
    amp = 1.0
    for o in range(octaves):
        gh = max(2, int(base * (2 ** o)))
        gw = max(2, int(gh * aspect))
        grid = rng.random((gh, gw), dtype=np.float32)
        n = np.asarray(
            Image.fromarray((grid * 255).astype('uint8')).resize((W, H), Image.Resampling.BICUBIC),
            dtype=np.float32,
        ) / 255.0
        acc += n * amp
        total += amp
        amp *= 0.55
    return acc / total


def calm_mid(img, amount=0.18, y0=0.28, y1=0.62, dark=(12, 10, 22)):
    """Slightly deepen and quiet the middle band so UI text sits on a calmer field."""
    y, _ = _yyxx()
    mid = (y0 + y1) / 2
    half = (y1 - y0) / 2
    w = (np.clip(1 - np.abs(y - mid) / half, 0, 1) ** 1.2)[:, 0]
    add_color(img, dark, w, amount)


def vignette(img, strength=0.28, inner=0.45):
    y, x = _yyxx()
    d = np.sqrt(((x - 0.5) * 1.15) ** 2 + ((y - 0.5) * 0.9) ** 2)
    m = np.clip((d - inner) / (1.0 - inner), 0, 1) ** 1.4
    img *= (1 - m * strength)[..., None]


def save(img, name):
    os.makedirs(OUT, exist_ok=True)
    arr = np.clip(img, 0, 255).astype('uint8')
    Image.fromarray(arr).save(os.path.join(OUT, name), quality=92, optimize=True, subsampling=0)


def contrast_vs_white(img, y0=0.22, y1=0.48):
    """WCAG contrast of white against the mid/title band (mean and 10th percentile)."""
    band = np.clip(img[int(H * y0):int(H * y1), int(W * 0.12):int(W * 0.88)], 0, 255) / 255.0
    # sRGB linearization
    lin = np.where(band <= 0.04045, band / 12.92, ((band + 0.055) / 1.055) ** 2.4)
    L = 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]
    c = (1.05) / (L + 0.05)
    def _luma(a):
        return (0.299 * a[..., 0] + 0.587 * a[..., 1] + 0.114 * a[..., 2]).mean()
    luma = _luma(img)
    mid_luma = _luma(img[int(H * y0):int(H * y1)])
    return float(c.mean()), float(np.percentile(c, 10)), float(luma), float(mid_luma)


# ---------------------------------------------------------------------------
# Themes
# ---------------------------------------------------------------------------

def theme_bokeh(rng):
    img = vertical_gradient([
        (0.00, (10, 8, 28)),
        (0.22, (22, 14, 48)),
        (0.45, (18, 16, 42)),
        (0.72, (28, 12, 36)),
        (1.00, (36, 14, 28)),
    ])
    # soft color wash behind the orbs
    add_color(img, (40, 20, 90), soft_blob(0.25, 0.18, 0.55, 0.28), 0.45)
    add_color(img, (20, 50, 90), soft_blob(0.8, 0.22, 0.5, 0.3), 0.4)
    add_color(img, (90, 30, 50), soft_blob(0.3, 0.88, 0.6, 0.28), 0.45)
    add_color(img, (20, 70, 80), soft_blob(0.75, 0.85, 0.5, 0.22), 0.35)

    palettes = [
        (255, 186, 90),   # gold
        (255, 140, 70),   # amber
        (255, 110, 130),  # coral
        (255, 80, 160),   # magenta
        (190, 110, 255),  # violet
        (110, 150, 255),  # periwinkle
        (70, 210, 230),   # cyan
        (80, 230, 190),   # mint
        (255, 210, 130),  # warm cream
        (255, 90, 90),    # red-orange
    ]

    # Large, soft orbs mostly near top and bottom; fewer, dimmer in the mid band.
    orbs = []
    for _ in range(28):
        y = float(rng.choice([rng.uniform(0.02, 0.28), rng.uniform(0.68, 0.98)]))
        x = float(rng.uniform(-0.05, 1.05))
        r = float(rng.uniform(70, 200))
        orbs.append((x, y, r, 0.45 + float(rng.random()) * 0.4, int(rng.integers(0, len(palettes)))))
    for _ in range(36):
        y = float(rng.uniform(0.08, 0.92))
        # discourage the very center
        if 0.32 < y < 0.62 and rng.random() < 0.55:
            continue
        x = float(rng.uniform(0.0, 1.0))
        r = float(rng.uniform(28, 80))
        orbs.append((x, y, r, 0.3 + float(rng.random()) * 0.45, int(rng.integers(0, len(palettes)))))
    for _ in range(40):
        y = float(rng.uniform(0.0, 1.0))
        x = float(rng.uniform(0.0, 1.0))
        r = float(rng.uniform(10, 28))
        orbs.append((x, y, r, 0.35 + float(rng.random()) * 0.5, int(rng.integers(0, len(palettes)))))

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    for cx, cy, r, strength, pi in orbs:
        color = palettes[pi]
        # slight hue jitter
        jitter = rng.integers(-18, 19, size=3)
        color = tuple(int(np.clip(color[i] + int(jitter[i]), 0, 255)) for i in range(3))
        dx = xx - cx * W
        dy = yy - cy * H
        d = np.sqrt(dx * dx + dy * dy) / r
        # soft disc + classic brighter rim
        core = np.clip(1.0 - d, 0, 1) ** 0.65
        rim = np.exp(-((d - 0.82) / 0.16) ** 2) * 0.55
        glow = np.exp(-(d / 1.55) ** 2) * 0.22
        m = np.clip(core * 0.75 + rim + glow, 0, 1) * strength
        # mid-band orbs are quieter
        mid_w = 1.0 - 0.45 * np.clip(1 - abs(cy - 0.45) / 0.2, 0, 1)
        m *= mid_w
        screen(img, color, m)

    calm_mid(img, amount=0.16, y0=0.28, y1=0.58, dark=(14, 10, 28))
    vignette(img, 0.22, 0.5)
    return img


def theme_gunbatimi(rng):
    img = vertical_gradient([
        (0.00, (28, 8, 62)),      # deep twilight purple
        (0.18, (74, 18, 110)),    # violet
        (0.34, (150, 28, 100)),   # magenta
        (0.48, (210, 60, 70)),    # rose-orange
        (0.62, (240, 120, 45)),   # saturated orange
        (0.74, (255, 185, 70)),   # gold
        (0.82, (255, 150, 60)),   # low sun
        (1.00, (40, 16, 48)),     # dusk under the hills
    ])
    # sun, slightly right of center, sitting on the gold band
    sun = soft_blob(0.62, 0.70, 0.22, 0.10, power=3.5)
    screen(img, (255, 245, 200), sun * 0.95)
    screen(img, (255, 200, 80), soft_blob(0.62, 0.71, 0.38, 0.16, 2.0) * 0.7)
    screen(img, (255, 140, 50), soft_blob(0.62, 0.74, 0.55, 0.22, 1.6) * 0.45)
    # magenta bloom in the upper mid (keeps mid colorful but not blown out)
    add_color(img, (180, 30, 110), soft_blob(0.35, 0.38, 0.7, 0.22), 0.25)

    # layered hill / wave silhouettes
    xs = np.arange(W, dtype=np.float32)
    layers = [
        (0.76, (92, 28, 70),  0.035, [0.9, 1.8, 3.4], 0.7),
        (0.81, (62, 18, 58),  0.045, [1.1, 2.2, 4.1], 0.85),
        (0.87, (38, 12, 46),  0.055, [0.7, 1.6, 3.6], 1.0),
        (0.93, (22, 8, 32),   0.040, [1.3, 2.6, 5.0], 1.0),
    ]
    for base, color, amp, freqs, alpha in layers:
        hline = np.zeros(W, dtype=np.float32)
        for i, f in enumerate(freqs):
            phase = float(rng.uniform(0, 2 * np.pi))
            hline += (0.55 ** i) * np.sin(2 * np.pi * f * xs / W + phase)
        # mild extra bump so ridges aren't too regular
        hline += 0.25 * np.sin(2 * np.pi * (freqs[-1] * 1.7) * xs / W + float(rng.uniform(0, 6)))
        ys = (base + hline * amp) * H
        yy = np.arange(H, dtype=np.float32)[:, None]
        # soft edge of ~8 px
        edge = np.clip((yy - ys[None, :]) / 8.0, 0, 1)
        add_color(img, color, edge, alpha)
        # a little darker toward the bottom of each hill
        shade = edge * np.clip((yy - ys[None, :]) / (0.12 * H), 0, 1)
        add_color(img, (8, 2, 16), shade, 0.35)

    # keep the title band a touch deeper (magenta, not gold)
    calm_mid(img, amount=0.12, y0=0.22, y1=0.48, dark=(70, 16, 70))
    vignette(img, 0.18, 0.55)
    return img


def theme_kirmizimavi(rng):
    img = vertical_gradient([
        (0.00, (8, 10, 28)),
        (0.45, (6, 6, 16)),
        (1.00, (14, 4, 12)),
    ])
    # strong, clearly separated neon fields — blue upper-right, red lower-left
    # with a narrow magenta seam where they almost meet, mid mostly dark
    blue_core = soft_blob(0.78, 0.20, 0.42, 0.24, 2.4)
    blue_wash = soft_blob(0.72, 0.28, 0.62, 0.36, 1.6)
    screen(img, (40, 90, 255), blue_wash * 0.55)
    screen(img, (80, 180, 255), blue_core * 0.85)
    screen(img, (180, 230, 255), soft_blob(0.80, 0.17, 0.18, 0.10, 3.5) * 0.7)

    red_core = soft_blob(0.24, 0.78, 0.44, 0.24, 2.4)
    red_wash = soft_blob(0.30, 0.72, 0.62, 0.36, 1.6)
    screen(img, (255, 30, 50), red_wash * 0.6)
    screen(img, (255, 70, 80), red_core * 0.9)
    screen(img, (255, 180, 140), soft_blob(0.22, 0.82, 0.16, 0.10, 3.5) * 0.65)

    # secondary rim lights so it feels like neon fixtures, not just two blobs
    screen(img, (30, 200, 255), soft_blob(0.12, 0.12, 0.22, 0.10, 2.8) * 0.45)
    screen(img, (255, 40, 120), soft_blob(0.90, 0.90, 0.24, 0.11, 2.8) * 0.4)
    # faint magenta hinge in the mid-right, kept quiet
    add_color(img, (160, 20, 90), soft_blob(0.55, 0.52, 0.28, 0.16, 2.0), 0.22)

    # thin diagonal neon streaks (blurred)
    streak = Image.new('L', (W, H), 0)
    dr = ImageDraw.Draw(streak)
    # blue streak
    dr.line((int(0.55 * W), int(0.02 * H), int(1.05 * W), int(0.38 * H)), fill=200, width=18)
    # red streak
    dr.line((int(-0.05 * W), int(0.62 * H), int(0.48 * W), int(1.02 * H)), fill=200, width=16)
    sm = np.asarray(streak.filter(ImageFilter.GaussianBlur(28)), dtype=np.float32) / 255.0
    # colorize by vertical position
    y, _ = _yyxx()
    screen(img, (60, 170, 255), sm * (1 - y) * 0.55)
    screen(img, (255, 40, 70), sm * y * 0.55)

    calm_mid(img, amount=0.14, y0=0.32, y1=0.60, dark=(6, 6, 14))
    vignette(img, 0.25, 0.42)
    return img


def theme_sisli(rng):
    # Teal / blue-gray fog with visible depth; darker than the first pass so
    # white UI text stays comfortable, but clearly not the old almost-black look.
    img = vertical_gradient([
        (0.00, (68, 102, 122)),
        (0.18, (54, 88, 106)),
        (0.36, (46, 74, 92)),     # calmer, darker title band
        (0.54, (72, 112, 122)),   # lighter fog bank mid-low
        (0.74, (48, 74, 88)),
        (1.00, (20, 32, 44)),
    ])
    add_color(img, (28, 46, 58), soft_blob(0.5, 0.94, 0.95, 0.20, 1.8), 0.75)

    noise = fractal_noise(rng, octaves=6, base=4)
    y, x = _yyxx()
    layers = [
        (0.16, 0.09, 0.28, (170, 198, 210)),
        (0.34, 0.08, 0.18, (130, 168, 182)),
        (0.52, 0.10, 0.36, (186, 214, 214)),
        (0.68, 0.10, 0.32, (140, 180, 186)),
        (0.84, 0.12, 0.28, (90, 130, 142)),
    ]
    for cy, ry, strength, color in layers:
        band = np.exp(-((y - cy) / ry) ** 2)
        m = band * (0.35 + 0.85 * noise)
        m = m * (0.7 + 0.3 * np.sin(2 * np.pi * (x * 1.5 + cy)))
        add_color(img, color, m, strength)

    # distant ridge silhouettes in the fog (depth cue)
    xs = np.arange(W, dtype=np.float32)
    for base, amp, color, freqs in (
        (0.78, 0.035, (36, 56, 68), (0.8, 1.7, 3.2)),
        (0.86, 0.040, (22, 36, 48), (1.0, 2.1, 4.0)),
    ):
        hline = np.zeros(W, dtype=np.float32)
        for i, f in enumerate(freqs):
            hline += (0.55 ** i) * np.sin(2 * np.pi * f * xs / W + float(rng.uniform(0, 6)))
        ys = (base + hline * amp) * H
        yy = np.arange(H, dtype=np.float32)[:, None]
        edge = np.clip((yy - ys[None, :]) / 14.0, 0, 1)
        add_color(img, color, edge, 0.7)

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    sx, sy = -0.05 * W, -0.08 * H
    ang = np.arctan2(yy - sy, xx - sx)
    dist = np.sqrt((xx - sx) ** 2 + (yy - sy) ** 2) / (1.2 * H)
    rays = np.clip(np.sin(ang * 9.0 + 0.4), 0, 1) ** 6
    rays *= np.exp(-dist * 1.1)
    rays *= 0.55 + 0.45 * noise
    # soften rays across the title band so text stays readable
    rays *= 0.55 + 0.45 * np.clip((yy / H - 0.22) / 0.25, 0, 1)
    rays = np.asarray(
        Image.fromarray((np.clip(rays, 0, 1) * 255).astype('uint8')).filter(ImageFilter.GaussianBlur(18)),
        dtype=np.float32,
    ) / 255.0
    screen(img, (255, 236, 200), rays * 0.38)
    screen(img, (210, 228, 235), soft_blob(0.12, 0.08, 0.42, 0.20, 2.0) * 0.28)

    add_color(img, (30, 120, 132), soft_blob(0.78, 0.60, 0.42, 0.20), 0.20)
    calm_mid(img, amount=0.12, y0=0.22, y1=0.50, dark=(36, 58, 72))
    vignette(img, 0.16, 0.55)
    return img


def theme_yildiz(rng):
    img = vertical_gradient([
        (0.00, (8, 6, 24)),
        (0.35, (12, 8, 32)),
        (0.65, (10, 8, 28)),
        (1.00, (6, 6, 18)),
    ])
    # milky-way / nebula band, diagonal, purple and blue
    noise = fractal_noise(rng, octaves=6, base=5)
    y, x = _yyxx()
    # distance to a diagonal band (from upper-left to lower-right, slightly curved)
    band = (y - 0.18 - 0.75 * x - 0.08 * np.sin(x * 4))
    band_m = np.exp(-(band / 0.16) ** 2)
    neb = band_m * (0.35 + 0.8 * noise)
    # two color layers slightly offset
    add_color(img, (90, 40, 160), neb, 0.55)
    add_color(img, (40, 60, 170), np.roll(neb, shift=40, axis=1) * 0.85, 0.45)
    add_color(img, (140, 70, 190), neb * (noise ** 2), 0.35)
    # a second, fainter cloud higher up
    add_color(img, (50, 30, 110), soft_blob(0.3, 0.15, 0.55, 0.18, 1.8) * (0.4 + 0.6 * noise), 0.4)
    add_color(img, (30, 50, 120), soft_blob(0.8, 0.78, 0.5, 0.2, 1.8) * (0.4 + 0.6 * noise), 0.35)

    # calm the mid slightly so the nebula doesn't fight the title
    calm_mid(img, amount=0.10, y0=0.30, y1=0.55, dark=(8, 6, 22))

    # stars — many, clearly visible, varied size and brightness
    # tiny field
    n_tiny = 2200
    xs = rng.integers(0, W, n_tiny)
    ys = rng.integers(0, H, n_tiny)
    val = rng.integers(90, 200, n_tiny)
    tint = rng.random(n_tiny)
    for i in range(n_tiny):
        v = int(val[i])
        if tint[i] < 0.15:      # cool
            img[ys[i], xs[i]] = np.maximum(img[ys[i], xs[i]], (v * 0.85, v * 0.9, v))
        elif tint[i] > 0.88:    # warm
            img[ys[i], xs[i]] = np.maximum(img[ys[i], xs[i]], (v, v * 0.9, v * 0.75))
        else:
            img[ys[i], xs[i]] = np.maximum(img[ys[i], xs[i]], (v, v, v))

    # medium stars (2–3 px)
    n_med = 420
    xs = rng.integers(1, W - 1, n_med)
    ys = rng.integers(1, H - 1, n_med)
    val = rng.integers(160, 255, n_med)
    for i in range(n_med):
        v = int(val[i])
        c = np.array((v, v, min(255, v + 10)), np.float32)
        img[ys[i], xs[i]] = np.maximum(img[ys[i], xs[i]], c)
        dim = c * 0.55
        img[ys[i] - 1, xs[i]] = np.maximum(img[ys[i] - 1, xs[i]], dim)
        img[ys[i] + 1, xs[i]] = np.maximum(img[ys[i] + 1, xs[i]], dim)
        img[ys[i], xs[i] - 1] = np.maximum(img[ys[i], xs[i] - 1], dim)
        img[ys[i], xs[i] + 1] = np.maximum(img[ys[i], xs[i] + 1], dim)

    # bright stars with glow (and a few diffraction spikes)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    n_bright = 28
    for k in range(n_bright):
        cx = float(rng.uniform(0.04, 0.96)) * W
        cy = float(rng.uniform(0.04, 0.96)) * H
        # keep a couple of showpiece stars out of the exact title center
        if 0.30 * H < cy < 0.50 * H and 0.3 * W < cx < 0.7 * W and k < 8:
            cy = float(rng.choice([rng.uniform(0.06, 0.24), rng.uniform(0.62, 0.94)])) * H
        r = float(rng.uniform(7, 16))
        d = np.sqrt((xx - cx) ** 2 + (yy - cy) ** 2)
        glow = np.exp(-(d / r) ** 2)
        core = np.exp(-(d / (r * 0.22)) ** 2)
        warm = rng.random() > 0.7
        color = (255, 236, 210) if warm else (230, 240, 255)
        screen(img, color, glow * 0.55)
        screen(img, (255, 255, 255), core * 0.95)
        if k < 10:
            # short diffraction spikes
            spike = Image.new('L', (W, H), 0)
            dr = ImageDraw.Draw(spike)
            length = int(rng.uniform(14, 28))
            x0, y0 = int(cx), int(cy)
            dr.line((x0 - length, y0, x0 + length, y0), fill=220, width=1)
            dr.line((x0, y0 - length, x0, y0 + length), fill=220, width=1)
            sm = np.asarray(spike.filter(ImageFilter.GaussianBlur(1.2)), dtype=np.float32) / 255.0
            screen(img, (255, 255, 255), sm * 0.7)

    vignette(img, 0.20, 0.5)
    return img


def main():
    rng = np.random.default_rng(SEED)
    os.makedirs(OUT, exist_ok=True)
    makers = [
        ('bokeh.jpg', theme_bokeh),
        ('gunbatimi.jpg', theme_gunbatimi),
        ('kirmizimavi.jpg', theme_kirmizimavi),
        ('sisli.jpg', theme_sisli),
        ('yildiz.jpg', theme_yildiz),
    ]
    for name, fn in makers:
        # each theme gets a fresh but deterministic sub-stream
        sub = np.random.default_rng(SEED + (sum(ord(c) for c in name)))
        img = fn(sub)
        save(img, name)
        mean_c, p10, luma, mid = contrast_vs_white(img)
        print(f'{name:16s}  luma={luma:5.1f}  mid_luma={mid:5.1f}  contrast white mid: mean={mean_c:.2f}  p10={p10:.2f}')


if __name__ == '__main__':
    main()
