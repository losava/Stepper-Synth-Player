"""Draws the app's icon (icon.png, icon.ico): a NEMA17 stepper motor, seen from the front, playing music.
Run again only to change it: python make_icon.py (needs Pillow; the app itself does not)."""
from pathlib import Path
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
S = 1024                                    # (drawn 4x big, then shrunk smooth)
BG, EDGE = (18, 28, 25), (52, 80, 63)
METAL, METAL_DARK, METAL_LIGHT = (150, 160, 170), (88, 96, 106), (205, 212, 220)
PINK, GOLD = (245, 143, 200), (228, 199, 131)


def draw():
    im = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((16, 16, S - 16, S - 16), radius=170, fill=BG, outline=EDGE, width=14)

    # the motor: a square face with cut corners, four screw holes, the round boss and the shaft
    x0, y0, w = 120, 330, 560
    c = 95
    face = [(x0 + c, y0), (x0 + w - c, y0), (x0 + w, y0 + c), (x0 + w, y0 + w - c), (x0 + w - c, y0 + w),
            (x0 + c, y0 + w), (x0, y0 + w - c), (x0, y0 + c)]
    d.polygon([(x + 18, y + 18) for x, y in face], fill=(8, 12, 11))          # (shadow)
    d.polygon(face, fill=METAL, outline=METAL_DARK, width=10)
    for hx, hy in ((x0 + 85, y0 + 85), (x0 + w - 85, y0 + 85), (x0 + 85, y0 + w - 85), (x0 + w - 85, y0 + w - 85)):
        d.ellipse((hx - 30, hy - 30, hx + 30, hy + 30), fill=(40, 44, 50))
    cx, cy = x0 + w // 2, y0 + w // 2
    d.ellipse((cx - 170, cy - 170, cx + 170, cy + 170), fill=METAL_DARK)
    d.ellipse((cx - 150, cy - 150, cx + 150, cy + 150), fill=METAL_LIGHT, outline=METAL_DARK, width=8)
    d.ellipse((cx - 62, cy - 62, cx + 62, cy + 62), fill=(225, 230, 236), outline=(70, 76, 84), width=10)
    d.chord((cx - 52, cy - 52, cx + 52, cy + 52), 215, 325, fill=(120, 128, 138))   # (the shaft's flat side)

    # two beamed eighth notes, and a single one
    def head(x, y, color):
        d.ellipse((x - 62, y - 44, x + 62, y + 44), fill=color)
    head(640, 300, PINK)
    head(850, 250, PINK)
    d.rectangle((680, 110, 704, 296), fill=PINK)
    d.rectangle((890, 60, 914, 246), fill=PINK)
    d.polygon([(680, 110), (914, 60), (914, 120), (680, 170)], fill=PINK)
    head(400, 210, GOLD)
    d.rectangle((440, 40, 462, 206), fill=GOLD)
    d.polygon([(462, 40), (540, 110), (530, 140), (462, 90)], fill=GOLD)        # (its flag)
    return im.resize((256, 256), Image.LANCZOS)


if __name__ == '__main__':
    icon = draw()
    icon.save(HERE / 'icon.png')
    icon.save(HERE / 'icon.ico', sizes=[(s, s) for s in (256, 64, 48, 32, 24, 16)])
    print('icon.png, icon.ico written')
