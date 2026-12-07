"""Build the Windows installer's wizard images and the gold app icon.

The installer (packaging/windows/EleSync.iss) uses the app's default look: warm
graphite, one brass accent, a serif display face and flat surfaces. This script
draws, from the gold elephant the app shows (elesync/static/elesync-main-logo-cosmic.png,
made by scripts/build_cosmic_icons.py), without its wordmark:

  assets/installer/wizard-<dpi>.png   side panel on the Welcome and Finished pages
  assets/installer/small-<dpi>.png    mark in the top-right corner of the other pages
  assets/elesync.ico                  installer, uninstaller and EleSync.exe icon

One file per Windows DPI step, at the exact sizes Inno Setup 6.7 asks for, so
Setup never has to stretch an image. Fonts come from Windows (Palatino Linotype,
Segoe UI), so run it on Windows and commit the output:

    python scripts/build_installer_art.py
"""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "elesync" / "static" / "elesync-main-logo-cosmic.png"
OUT_DIR = ROOT / "assets" / "installer"
ICON = ROOT / "assets" / "elesync.ico"
FONTS = Path("C:/Windows/Fonts")

# Palette from elesync/static/dashboard-theme-cosmic.css.
GRAPHITE = (16, 15, 13)  # --bg; also WizardBackColor in the .iss
BRASS = (200, 163, 94)  # --accent
BRASS_DEEP = (169, 133, 63)  # --accent-strong
BRASS_SOFT = (227, 203, 152)  # --accent-soft
IVORY = (243, 233, 211)
TEXT = (237, 231, 219)  # --text
TEXT3 = (140, 133, 118)  # --text3

# Image area sizes from the Inno Setup 6.7 help (WizardImageFile and
# WizardSmallImageFile), keyed by Windows display scaling.
WIZARD_SIZES = {
    100: (202, 386),
    125: (269, 515),
    150: (336, 643),
    175: (403, 772),
    200: (430, 824),
    225: (498, 953),
    250: (534, 1022),
}
SMALL_SIZES = {100: 58, 125: 77, 150: 97, 175: 116, 200: 124, 225: 143, 250: 159}
ICON_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]

SOURCE_THRESHOLD = 14  # source brightness at or below this is background
WORDMARK_TOP = 380  # first source row of the "ELESYNC" wordmark, left out here
STAR_SEED = 1784  # fixed, so rebuilding gives the same sky


def gold_mark() -> Image.Image:
    """The gold elephant on a transparent background, tightly cropped.

    The source sits on near-black, so brightness becomes opacity and each colour
    is divided back out of it: the glow fades into any background instead of
    leaving a dark box around the head.
    """
    source = Image.open(SOURCE).convert("RGB").crop((0, 0, 512, WORDMARK_TOP))
    brightness = source.convert("HSV").getchannel("V")
    alpha = brightness.point(
        lambda v: 0 if v <= SOURCE_THRESHOLD else min(255, (v - SOURCE_THRESHOLD) * 2)
    )
    rgb = source.copy()
    # Unpremultiply: colour / brightness, so the brightest channel is full strength.
    px_rgb, px_v = rgb.load(), brightness.load()
    for y in range(rgb.height):
        for x in range(rgb.width):
            v = px_v[x, y]
            if v:
                r, g, b = px_rgb[x, y]
                px_rgb[x, y] = (r * 255 // v, g * 255 // v, b * 255 // v)
    rgb.putalpha(alpha)
    return rgb.crop(alpha.getbbox())


def fit(image: Image.Image, width: int) -> Image.Image:
    height = round(image.height * width / image.width)
    return image.resize((width, height), Image.Resampling.LANCZOS)


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONTS / name), size)


def star_band(size: tuple[int, int], scale: float) -> Image.Image:
    """A faint tilted band of stars, an echo of the galaxy graph, never busy."""
    width, height = size
    rng = random.Random(STAR_SEED)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    for _ in range(90):
        u = rng.random()
        x = u * width
        centre = height * (0.30 - 0.20 * u)  # band rises to the right
        y = centre + rng.gauss(0, height * 0.07)
        bright = rng.random() ** 3
        radius = (0.5 + 1.1 * bright) * scale
        alpha = int(40 + 150 * bright)
        tint = BRASS_SOFT if rng.random() < 0.6 else IVORY
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(*tint, alpha))
    # A soft haze along the band keeps it reading as one shape.
    haze = Image.new("L", size, 0)
    hdraw = ImageDraw.Draw(haze)
    hdraw.line([(0, height * 0.30), (width, height * 0.10)], fill=22, width=int(height * 0.09))
    haze = haze.filter(ImageFilter.GaussianBlur(height * 0.04))
    glow = Image.new("RGBA", size, (*BRASS, 0))
    glow.putalpha(haze)
    sky = Image.alpha_composite(glow, layer)
    # Fade out towards the right edge, so the band melts into the page beside
    # the image instead of stopping at a visible line.
    fade = Image.linear_gradient("L").rotate(-90, expand=True).resize(size)
    fade = fade.point(lambda v: min(255, v * 3))
    sky.putalpha(ImageChops.multiply(sky.getchannel("A"), fade))
    return sky


def wizard_image(size: tuple[int, int], mark: Image.Image) -> Image.Image:
    width, height = size
    scale = width / WIZARD_SIZES[100][0]
    canvas = Image.new("RGBA", size, (*GRAPHITE, 255))
    canvas = Image.alpha_composite(canvas, star_band(size, scale))

    elephant = fit(mark, int(width * 0.84))
    top = int(height * 0.32)
    canvas.alpha_composite(elephant, ((width - elephant.width) // 2, top))

    draw = ImageDraw.Draw(canvas)
    title = font("pala.ttf", round(30 * scale))
    words_y = top + elephant.height + round(26 * scale)
    draw.text((width / 2, words_y), "EleSync", font=title, fill=TEXT, anchor="mt")
    rule_y = words_y + round(46 * scale)
    half = round(14 * scale)
    draw.line(
        [(width / 2 - half, rule_y), (width / 2 + half, rule_y)],
        fill=BRASS,
        width=max(1, round(scale)),
    )
    caption = font("segoeui.ttf", round(11 * scale))
    draw.text(
        (width / 2, rule_y + round(14 * scale)),
        "Private memory for your AI",
        font=caption,
        fill=TEXT3,
        anchor="mt",
    )
    return canvas.convert("RGB")


def square_mark(size: int, mark: Image.Image, padding: float, background) -> Image.Image:
    """The elephant centred in a square; background None keeps it transparent."""
    fill = (0, 0, 0, 0) if background is None else (*background, 255)
    canvas = Image.new("RGBA", (size, size), fill)
    inner = round(size * (1 - 2 * padding))
    sized = mark.copy()
    sized.thumbnail((inner, inner), Image.Resampling.LANCZOS)
    canvas.alpha_composite(sized, ((size - sized.width) // 2, (size - sized.height) // 2))
    return canvas


def icon_frame(size: int, mark: Image.Image) -> Image.Image:
    """Brass elephant on a graphite rounded tile, readable on light and dark taskbars."""
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    corner = max(2, round(size * 0.18))
    ImageDraw.Draw(tile).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=corner, fill=(*GRAPHITE, 255)
    )
    padding = 0.10 if size >= 48 else 0.06
    glyph = square_mark(size, mark, padding, None)
    return Image.alpha_composite(tile, glyph)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    mark = gold_mark()
    for dpi, size in WIZARD_SIZES.items():
        wizard_image(size, mark).save(OUT_DIR / f"wizard-{dpi}.png", optimize=True)
    for dpi, size in SMALL_SIZES.items():
        square_mark(size, mark, 0.04, None).save(OUT_DIR / f"small-{dpi}.png", optimize=True)
    frames = [icon_frame(size, mark) for size in ICON_SIZES]
    frames[-1].save(ICON, sizes=[(s, s) for s in ICON_SIZES], append_images=frames[:-1])
    print(f"wrote {len(WIZARD_SIZES)} wizard images, {len(SMALL_SIZES)} marks and {ICON.name}")


if __name__ == "__main__":
    main()
