"""Generate the OVPN Atlas brand icon (assets/icon.png + assets/app.ico).

Design: deep-navy to teal gradient, a white globe (atlas), and an orange
location pin at its centre. Run with the project venv:
    .venv\\Scripts\\python.exe scripts\\make_icon.py
"""
import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
SIZE = 512
TOP = (11, 43, 58)      # deep navy
BOTTOM = (15, 118, 110)  # teal
PIN = (249, 115, 22)     # orange


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def make_icon(size=SIZE):
    img = Image.new("RGB", (size, size), TOP)
    px = img.load()
    for y in range(size):
        c = _lerp(TOP, BOTTOM, y / max(1, size - 1))
        for x in range(size):
            px[x, y] = c
    d = ImageDraw.Draw(img, "RGBA")
    cx = cy = size // 2
    r = int(size * 0.30)
    white = (255, 255, 255, 235)
    w = max(4, size // 64)
    # globe outline + meridians
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=white, width=w)
    for inset in (0.35, 0.65):
        dx = int(r * inset)
        d.ellipse([cx - dx, cy - r, cx + dx, cy + r], outline=white, width=w)
    # latitudes
    for frac in (-0.5, 0.0, 0.5):
        dy = int(r * frac)
        half = int(math.sqrt(max(0, r * r - dy * dy)))
        d.line([cx - half, cy + dy, cx + half, cy + dy], fill=white, width=w)
    # location pin
    pin_r = int(size * 0.105)
    pin_cy = int(size * 0.44)
    d.polygon([(cx - pin_r, pin_cy + int(pin_r * 0.4)),
               (cx + pin_r, pin_cy + int(pin_r * 0.4)),
               (cx, pin_cy + int(pin_r * 2.1))], fill=PIN + (255,))
    d.ellipse([cx - pin_r, pin_cy - pin_r, cx + pin_r, pin_cy + pin_r], fill=PIN + (255,))
    hole = int(pin_r * 0.42)
    d.ellipse([cx - hole, pin_cy - hole, cx + hole, pin_cy + hole], fill=(255, 255, 255, 255))
    return img


def main():
    assets = ROOT / "assets"
    assets.mkdir(parents=True, exist_ok=True)
    img = make_icon()
    img.save(assets / "icon.png")
    img.save(assets / "app.ico", format="ICO",
             sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Wrote {assets / 'icon.png'} and {assets / 'app.ico'}")


if __name__ == "__main__":
    main()
