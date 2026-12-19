"""Genera los íconos de la app (PNG) sin dependencias de diseño. Uso: python tools/make_icons.py"""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "web" / "icons"
VOLT, BG, INK = (198, 244, 50), (10, 14, 19), (11, 18, 0)


def icon(size: int, maskable: bool = False) -> Image.Image:
    S = size * 4
    im = Image.new("RGBA", (S, S), BG + (255,))
    d = ImageDraw.Draw(im)
    pad = int(S * (0.22 if maskable else 0.16))
    r = int(S * 0.2)
    if not maskable:
        d.rounded_rectangle([pad // 2, pad // 2, S - pad // 2, S - pad // 2], radius=r, fill=(19, 27, 37, 255), outline=(36, 49, 66, 255), width=S // 120)
    # marca: tres barras ascendentes + punto (distribución + edge)
    w = (S - 2 * pad) / 7.0
    base = S - pad
    hs = [0.35, 0.6, 0.95]
    for i, h in enumerate(hs):
        x0 = pad + w * (1 + 2 * i) - w * 0.2
        d.rounded_rectangle([x0, base - (S - 2 * pad) * h, x0 + w * 1.4, base], radius=int(w * 0.35), fill=VOLT + (255,))
    cx, cy, rr = pad + w * 6.2, pad + w * 0.5, w * 0.55
    d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=(255, 255, 255, 255))
    return im.resize((size, size), Image.LANCZOS)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    icon(180).convert("RGB").save(OUT / "apple-touch-icon.png")
    icon(192).save(OUT / "icon-192.png")
    icon(512).save(OUT / "icon-512.png")
    icon(512, True).save(OUT / "icon-maskable-512.png")
    icon(32).save(OUT / "favicon-32.png")
    print("íconos listos en", OUT)
