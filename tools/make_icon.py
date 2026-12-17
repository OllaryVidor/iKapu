from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parent.parent / "ikapu"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)
SS = 8


def render(px: int) -> Image.Image:
    S = px * SS
    small = px <= 48
    bold = 1.2 if px <= 24 else 1.1 if small else 1.0
    inset = S * (0.0 if small else 0.03)

    def u(v: float) -> float:
        return v * S

    grad = Image.new("RGB", (1, S))
    top, bottom = (70, 180, 250), (0, 98, 220)
    for y in range(S):
        t = y / (S - 1)
        grad.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(top, bottom)))
    grad = grad.resize((S, S))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle((inset, inset, S - inset, S - inset),
                                           radius=round((S - 2 * inset) * 0.225), fill=255)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)

    fg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg)
    cx = u(0.5)
    w = u(0.62)
    lw = u(0.085 * bold)
    x0, x1 = cx - w / 2, cx + w / 2
    top_y, base = u(0.2), u(0.8)
    d.arc((x0, top_y, x1, top_y + w), 180, 360, fill="white", width=round(lw))
    d.rectangle((x0, top_y + w / 2, x0 + lw, base), fill="white")
    d.rectangle((x1 - lw, top_y + w / 2, x1, base), fill="white")

    aw = u(0.08 * bold)
    d.rounded_rectangle((cx - aw / 2, u(0.39), cx + aw / 2, u(0.645)), radius=aw / 2, fill="white")
    hw = u(0.09)
    head = [(cx - hw, u(0.57)), (cx, u(0.685)), (cx + hw, u(0.57))]
    d.line(head, fill="white", width=round(aw), joint="curve")
    for x, y in (head[0], head[2]):
        d.ellipse((x - aw / 2, y - aw / 2, x + aw / 2, y + aw / 2), fill="white")

    if not small:
        shadow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        shadow.putalpha(fg.getchannel("A").point(lambda a: a * 50 // 255))
        shadow = shadow.filter(ImageFilter.GaussianBlur(S * 0.014))
        img.alpha_composite(shadow, (0, round(S * 0.01)))
    img.alpha_composite(fg)
    return img.resize((px, px), Image.LANCZOS)


if __name__ == "__main__":
    imgs = {s: render(s) for s in SIZES}
    imgs[256].save(OUT / "icon.png")
    imgs[256].save(OUT / "icon.ico", sizes=[(s, s) for s in SIZES],
                   append_images=[imgs[s] for s in SIZES if s != 256])
    print("done:", OUT / "icon.ico")
