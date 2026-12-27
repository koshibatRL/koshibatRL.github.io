"""Grade the source photo towards one aqua scale and write it to assets/ as WebP.

usage: python3 tools/grade.py <folder with the Unsplash originals>
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

STOPS = [(0, "#3a898f"), (.3, "#52a0a5"), (.58, "#74bcc0"), (.82, "#a9d7d9"), (1, "#eef7f7")]
# name: (file, crop box as fractions, width, strength of the scale, gamma, quality)
PHOTOS = {
    "surface": ("photo-1483004406427-6acb078d1f2d", (0, 0, 1, 1), 2400, .92, .8, 78),
}
# the part an upright screen shows, cut so that the focus stays at 42 % of the width
UPRIGHT = (.1932, .7332)


def rgb(code):
    return [int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def main(folder):
    at = [s[0] for s in STOPS]
    scale = np.array([rgb(s[1]) for s in STOPS])
    for name, (stem, box, width, strength, gamma, quality) in PHOTOS.items():
        photo = Image.open(folder / f"{stem.removeprefix('photo-')}.jpg").convert("RGB")
        w, h = photo.size
        photo = photo.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)))
        photo = photo.resize((width, round(photo.height * width / photo.width)), Image.LANCZOS)
        x = np.asarray(photo, dtype=np.float32) / 255
        light = x @ np.array([.3, .59, .11], dtype=np.float32)
        lo, hi = np.percentile(light, (.5, 99.7))
        light = np.clip((light - lo) / (hi - lo), 0, 1) ** gamma
        toned = np.stack([np.interp(light, at, scale[:, c]) for c in range(3)], axis=-1)
        out = np.clip(toned * strength + x * (1 - strength), 0, 1)
        whole = Image.fromarray((out * 255).astype(np.uint8))
        x0, x1 = (round(whole.width * at) for at in UPRIGHT)
        upright = whole.crop((x0, 0, x1, whole.height)).resize((round((x1 - x0) * .8), round(whole.height * .8)), Image.LANCZOS)
        for picture, suffix in ((whole, ""), (upright, "-tall")):
            path = Path(__file__).parent.parent / "assets" / f"{name}{suffix}.webp"
            picture.save(path, quality=quality, method=6)
            print(path.name, picture.size, path.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
