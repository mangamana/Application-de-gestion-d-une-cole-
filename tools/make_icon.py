"""Génère l'icône de l'application (app.png et app.ico) dans app/resources/icons/.

Usage : python tools/make_icon.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

TARGET = Path(__file__).resolve().parents[1] / "app" / "resources" / "icons"


def draw(size: int = 512) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    s = size / 512
    d.rounded_rectangle((16 * s, 16 * s, 496 * s, 496 * s), radius=96 * s, fill=(30, 58, 138, 255))
    # Toque de diplômé.
    d.polygon([(256 * s, 120 * s), (456 * s, 210 * s), (256 * s, 300 * s), (56 * s, 210 * s)], fill="white")
    d.polygon([(140 * s, 262 * s), (372 * s, 262 * s), (372 * s, 350 * s), (256 * s, 395 * s), (140 * s, 350 * s)],
              fill="white")
    d.line([(420 * s, 226 * s), (420 * s, 340 * s)], fill=(250, 204, 21, 255), width=int(14 * s))
    d.ellipse((404 * s, 330 * s, 436 * s, 362 * s), fill=(250, 204, 21, 255))
    return image


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    image = draw()
    image.resize((256, 256), Image.LANCZOS).save(TARGET / "app.png")
    image.save(TARGET / "app.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("Icônes générées dans", TARGET)


if __name__ == "__main__":
    main()
