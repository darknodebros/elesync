"""Build the gold Cosmic-theme variants of the EleSync logo, favicon and app icon.

A CSS hue-rotate turns the violet-and-blue logo red and green, and browser-tab and
home-screen icons cannot take a CSS filter at all, so the Cosmic theme swaps in
gold copies made here. Each pixel's brightness (its brightest channel,
so the blue neon keeps its glow) is mapped onto a black, amber, ivory ramp that
matches the theme's palette; transparency is left untouched.

    python scripts/build_cosmic_icons.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps

STATIC = Path(__file__).resolve().parent.parent / "elesync" / "static"
ICONS = {
    "elesync-favicon.png": "elesync-favicon-cosmic.png",
    "elesync-main-logo.png": "elesync-main-logo-cosmic.png",
    "elesync-main-logo.webp": "elesync-main-logo-cosmic.webp",
    "elesync-ui-elephant-v2.webp": "elesync-ui-elephant-v2-cosmic.webp",
}
SAVE_OPTIONS = {".png": {"optimize": True}, ".webp": {"quality": 82, "method": 6}}
SPACE_BLACK = "#05060b"
AMBER = "#d9962a"
IVORY = "#fff4d6"
AMBER_AT = 110  # brightness (0-255) that maps to pure amber
PWA_BACKGROUND = (16, 15, 13, 255)  # #100f0d, matching the Cosmic theme and manifest
# Android adaptive icons crop to a circle; keep the mark inside the inner 80%.
MASKABLE_SAFE_ZONE = 0.72


def cosmic_variant(image: Image.Image) -> Image.Image:
    rgba = image.convert("RGBA")
    brightness = rgba.convert("RGB").convert("HSV").getchannel("V")
    gold = ImageOps.colorize(
        brightness, black=SPACE_BLACK, mid=AMBER, white=IVORY, midpoint=AMBER_AT
    )
    gold.putalpha(rgba.getchannel("A"))
    return gold


def _square_icon(source: Image.Image, size: int) -> Image.Image:
    return source.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)


def _maskable_icon(source: Image.Image, size: int) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), PWA_BACKGROUND)
    inner = max(1, round(size * MASKABLE_SAFE_ZONE))
    mark = _square_icon(source, inner)
    offset = (size - inner) // 2
    canvas.paste(mark, (offset, offset), mark)
    return canvas


def write_pwa_icons() -> None:
    source = Image.open(STATIC / "elesync-main-logo-cosmic.png")
    outputs = {
        "elesync-icon-192.png": _square_icon(source, 192),
        "elesync-icon-512.png": _square_icon(source, 512),
        "elesync-icon-192-maskable.png": _maskable_icon(source, 192),
        "elesync-icon-512-maskable.png": _maskable_icon(source, 512),
    }
    for name, image in outputs.items():
        image.save(STATIC / name, optimize=True)
        print(f"wrote {name}")


def main() -> None:
    for source, target in ICONS.items():
        output = STATIC / target
        cosmic_variant(Image.open(STATIC / source)).save(output, **SAVE_OPTIONS[output.suffix])
        print(f"wrote {target}")
    write_pwa_icons()


if __name__ == "__main__":
    main()
