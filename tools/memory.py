"""Draw one continuous dive into the memory of the MacBook and back. Needs Pillow and ffmpeg.

Everything lies in one drawing, and only the camera moves. The deeper it goes, the darker the water,
and the gauge at the edge says how much memory the picture is about. An illustration: which bank is
where, and which row is read, is made up. The numbers are measured or from the standard; see
https://github.com/koshibatRL/dram-per-token.

usage: uv run --with pillow python tools/memory.py wide|tall film OUT.mp4
       uv run --with pillow python tools/memory.py wide|tall stills OUT.png SECOND...
       uv run --with pillow python tools/memory.py text
"""

import math
import random
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache, partial
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont

FPS, SCALE = 30, 2
FONT = Path(__file__).parents[1] / "assets/fonts/host-grotesk-latin.woff2"
Box = tuple[float, float, float, float]

# Water: from the surface to the ground.
SHALLOW, AQUA, SUBSTRATE, DIE_COLOR = "#dbebed", "#8ac8cb", "#1b5e65", "#0c3a40"
INK, FOAM = "#0b2c31", "#f3fbfb"
CELL, BANK_COLOR, GLOW = "#2b7c84", "#17545b", "#7fcfd2"
CORAL = "#ff9068"  # only for time that is lost
# Type: a figure, a title, a sentence, a label. Nothing else.
FIGURE, TITLE, SENTENCE, LABEL, NOTE = 148, 82, 58, 40, 34


@dataclass(frozen=True)
class Format:
    size: tuple[int, int]
    stage: Box  # what the camera fills
    column: Box  # where the text stands
    figure_at: float  # first baselines
    title_at: float
    veil: tuple[int, int]  # the drawing fades out between these, towards the text
    gauge: tuple[float, float, float]  # fixed coordinate, from, to
    laptop: Box  # the first view
    typed_at: float  # top of the words on the display

    @property
    def wide(self) -> bool:
        return self.size[0] > self.size[1]


FORMATS = {
    "wide": Format(
        (1920, 1080),
        (985, 40, 890, 1000),
        (270, 0, 660, 1080),
        470,
        400,
        (930, 1010),
        (84, 150, 930),
        (195, -780, 1210, 1640),
        -690,
    ),
    "tall": Format(
        (1080, 1350),
        (50, 612, 980, 690),
        (60, 0, 960, 560),
        294,
        230,
        (570, 620),
        (64, 60, 1020),
        (195, -400, 1210, 880),
        -385,
    ),
}

# the world: x, y, width, height
DISPLAY = (225, -760, 1150, 752)
DECK = (225, 0, 1150, 812)
PACKAGE = (540, 190, 520, 260)
DIE = (556, 206, 216, 228)
DRAM = (828, 206, 216, 228)
CHANNELS = BANKS = 16
PITCH_X, PITCH_Y = 13, 13.75
BANK = (11.4, 11.4)
ROWS, ROW_PITCH, ROW_TALL = 16, 0.55, 0.4  # rows drawn in a bank, of 32,768
CHOSEN = (6, 5)  # channel and bank that the camera visits
FIRST, SECOND = 4, 10  # rows that are read there
CARD = (861, 482, 150)  # the page, drawn below the memory


def bank_box(channel: int, bank: int) -> Box:
    return DRAM[0] + 5 + bank * PITCH_X, DRAM[1] + 4.7 + channel * PITCH_Y, *BANK


BX, BY, BW, BH = bank_box(*CHOSEN)
OPEN_Y, OPEN_TALL = BY + 9.75, 1.15


def row_box(row: int) -> Box:
    return BX + 0.5, BY + 0.55 + row * ROW_PITCH, BW - 1, ROW_TALL


def around(box: Box, room: float) -> Box:
    x, y, w, h = box
    return x - w * room, y - h * room, w * (1 + 2 * room), h * (1 + 2 * room)


# what the camera sees, and the color of the water there
VIEWS: dict[str, tuple[Box, str]] = {
    "laptop": ((0, 0, 0, 0), SHALLOW),  # depends on the format
    "package": (around(PACKAGE, 0.02), AQUA),
    "memory": (around(DRAM, 0.04), SUBSTRATE),
    "bank": ((BX - 2.6, BY - 2.6, BW + 5.2, BH + 4.0), DIE_COLOR),
    "row": ((BX - 0.15, OPEN_Y - 3.4, BW + 0.3, 6.6), DIE_COLOR),
    "spread": ((DRAM[0] - 14, DRAM[1] - 10, DRAM[2] + 28, 490), AQUA),
}
# (from second, to second, view): the camera rests between these moves
MOVES = [
    (0.0, 0.0, "laptop"),
    (12.0, 15.2, "package"),
    (27.2, 29.6, "memory"),
    (37.4, 41.4, "bank"),
    (56.8, 59.2, "row"),
    (75.4, 79.4, "spread"),
    (87.4, 89.4, "package"),
    (97.6, 100.8, "laptop"),
]
# (second of the story, how long it stands still there): time to read
HOLDS = [(3.2, 0.5), (11.4, 1.6), (26.4, 0.8), (56.0, 0.8), (112.6, 1.0)]
END = 136.0
# ms per token: DRAM alone, llama.cpp, my version and what DRAM needs for that
DRAM_MS, THEIRS, MINE, MINE_DRAM = 5.5, 9.3, 5.8, 4.7


def shown(second: float) -> float:
    """When a second of the story is on the screen."""
    return second + sum(wait for at, wait in HOLDS if second > at)


def told(second: float) -> float:
    """The second of the story that is on the screen."""
    for at, wait in HOLDS:
        if second > at:
            second = max(at, second - wait)
    return second


@dataclass(frozen=True)
class Beat:
    start: float
    end: float
    figure: str
    sentence: str
    note: str = ""
    lost: bool = False


BEATS = [
    Beat(0.4, 4.0, "", "A language model is writing on this MacBook Pro."),
    Beat(
        4.2,
        12.2,
        "1.07\u00a0GB",
        "of weights is read from memory per token, which is about a word.",
        "LFM2.5-8B-A1B, 4 bits, M2 Pro",
    ),
    Beat(14.6, 20.6, "16\u00a0GB", "of DRAM sits beside the CPU and the GPU, which share it."),
    Beat(
        21.0,
        27.2,
        "193\u00a0GB/s",
        "reached the GPU in my test, through 16 channels at the same time.",
    ),
    Beat(
        29.2,
        37.4,
        "256 banks",
        "sit behind the channels, 16 each. Every one holds 64\u00a0MB and works on its own.",
    ),
    Beat(
        41.0,
        48.6,
        "32,768",
        "rows lie in one bank. To read from a row, the bank has to open it first.",
    ),
    Beat(
        49.0,
        56.8,
        "58 ns",
        "is the extra wait when two reads need different rows of one bank.",
        "billionths of a second",
        True,
    ),
    Beat(
        59.0,
        66.8,
        "256 bytes",
        "of this row belong to one page. macOS hands out memory in pages of 16\u00a0KB.",
    ),
    Beat(
        67.2,
        75.4,
        "1\u00a0KB",
        "of the row belongs to four neighboring pages. "
        "My tests could not settle what fills the rest.",
    ),
    Beat(
        79.0, 87.4, "64 banks", "hold the parts of one page, so that many can deliver it together."
    ),
    Beat(
        89.0,
        97.6,
        "95%",
        "of the speed remains when reads are shuffled over 4,096 pages. Other banks fill the gaps.",
    ),
    Beat(
        100.4, 107.0, "5.5 ms", "is what DRAM needs for one token: 1.07\u00a0GB at 193\u00a0GB/s."
    ),
    Beat(
        107.4,
        113.4,
        f"{THEIRS} ms",
        "is what the program llama.cpp takes. DRAM explains only part of the time.",
    ),
    Beat(
        113.8,
        121.6,
        "Read less",
        "to shorten the DRAM part. A cleverer order of reads would save a few percent at most.",
    ),
    Beat(
        122.0,
        END + 9,
        f"{MINE} ms",
        "is what my version of llama.cpp takes. It reads 15% less, and the GPU waits less.",
    ),
]
# The gauge: (second, doublings below 16 GB), and the marks on it.
DEPTHS = [
    (37.4, 0),
    (41.4, 8),
    (56.8, 8),
    (59.2, 23),
    (60.2, 23),
    (61.4, 26),
    (75.4, 26),
    (79.4, 0),
]
LEAVE = 0.7  # seconds in which a text goes
for beat in BEATS:  # a text that stopped halfway would seem to stutter
    assert not any(beat.end - LEAVE < at < beat.end for at, _ in HOLDS), beat
MARKS = [(0, "16 GB", "DRAM"), (8, "64 MB", "bank"), (23, "2 KB", "row"), (26, "256 B", "part")]
WRITTEN = "Tokyo is the capital of Japan. It has about 14 million people."
TYPED = WRITTEN.split(" ")
TYPING = (1.4, 0.78)  # the first word, and the time between words


def ease(t: float) -> float:
    t = min(1.0, max(0.0, t))
    return t * t * t * (t * (6 * t - 15) + 10)


def fade(t: float) -> float:
    """For words that only change their strength: slower in the middle than `ease`."""
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def late(part: float) -> float:
    """Words come after the picture, and leave before it."""
    return ease((part - 0.7) / 0.3)


def ramp(now: float, start: float, end: float, fade: float = 0.5) -> float:
    """0 before `start`, 1 in between, 0 after `end`."""
    return ease((now - start) / fade) * ease((end - now) / fade)


def mixed(a: str, b: str, part: float) -> str:
    one, two = ([int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return "#" + bytes(round(p + (q - p) * part) for p, q in zip(one, two, strict=True)).hex()


def rgba(color: str, alpha: float) -> tuple[int, int, int, int]:
    r, g, b = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return r, g, b, round(255 * min(1.0, max(0.0, alpha)))


@lru_cache(64)
def font(size: float, weight: int = 400) -> ImageFont.FreeTypeFont:
    found = ImageFont.truetype(str(FONT), size)
    found.set_variation_by_axes([weight])
    return found


def spaced(text: str, face: ImageFont.FreeTypeFont, tracking: float) -> list[tuple[str, float]]:
    """Every letter with its place, set `tracking` em closer or wider than the font has it."""
    placed, x = [], 0.0
    for k, letter in enumerate(text):
        placed.append((letter, x))
        after = text[k + 1] if k + 1 < len(text) else ""
        x += face.getlength(letter + after) - face.getlength(after) + tracking * face.size
    return [*placed, ("", x)]


@lru_cache(256)
def wrapped(text: str, size: float, weight: int, width: float) -> tuple[str, ...]:
    """Lines of about the same length, as few as fit."""
    face = font(size, weight)

    def fill(limit: float) -> list[str]:
        lines = [""]
        for word in text.split(" "):  # a number stays with its unit
            longer = f"{lines[-1]} {word}".strip()
            if lines[-1] and face.getlength(longer) > limit:
                lines.append(word)
            else:
                lines[-1] = longer
        return lines

    fewest, limit = fill(width), width
    assert max(map(face.getlength, fewest)) <= width, text
    while limit > width / 2 and len(fill(limit - 8)) == len(fewest):
        limit -= 8
        if max(map(face.getlength, fill(limit))) > limit:
            return tuple(fill(limit + 8))
    return tuple(fill(limit))


@dataclass
class Camera:
    x: float = 0
    y: float = 0
    zoom: float = 1
    water: str = SHALLOW
    seen: dict[str, float] = field(default_factory=dict)  # how much each view has taken over


def camera(now: float, form: Format) -> Camera:
    def fitted(view: str) -> tuple[float, float, float]:
        x, y, w, h = form.laptop if view == "laptop" else VIEWS[view][0]
        return x + w / 2, y + h / 2, min(form.stage[2] / w, form.stage[3] / h)

    x, y, zoom = fitted("laptop")
    found, last = Camera(x, y, zoom, SHALLOW, {"laptop": 1.0}), "laptop"
    for start, end, view in MOVES[1:]:
        if now < start:
            break
        to_x, to_y, to_zoom = fitted(view)
        part = ease((now - start) / (end - start))
        # Even steps in the logarithm of the zoom, and one point that stays where it is.
        between = math.exp(math.log(found.zoom) + part * math.log(to_zoom / found.zoom))
        moved = (1 / found.zoom - 1 / between) / (1 / found.zoom - 1 / to_zoom)
        water = mixed(VIEWS[last][1], VIEWS[view][1], part)
        found = Camera(
            found.x + (to_x - found.x) * moved,
            found.y + (to_y - found.y) * moved,
            between,
            water,
            {last: 1 - part, view: part},
        )
        last = view
    return found


class Frame:
    def __init__(self, now: float, form: Format) -> None:
        self.clock, self.now, self.form = now, told(now), form
        self.cam = camera(self.now, form)
        w, h = form.size
        self.image = Image.new("RGB", (w * SCALE, h * SCALE), self.cam.water)
        self.draw = ImageDraw.Draw(self.image, "RGBA")
        self.scale = SCALE
        dark = sum(int(self.cam.water[i : i + 2], 16) for i in (1, 3, 5)) / 765
        self.ink = mixed(FOAM, INK, ease((dark - 0.42) / 0.14))  # words on the water

    def seen(self, *views: str) -> float:
        return sum(self.cam.seen.get(view, 0.0) for view in views)

    def flatten(self) -> None:
        """From here on, one pixel is one pixel."""
        self.image = self.image.resize(self.form.size, Image.Resampling.LANCZOS)
        self.draw, self.scale = ImageDraw.Draw(self.image, "RGBA"), 1

    def at(self, x: float, y: float) -> tuple[float, float]:
        """World to picture."""
        left, top, w, h = self.form.stage
        zoom = self.cam.zoom
        return (x - self.cam.x) * zoom + left + w / 2, (y - self.cam.y) * zoom + top + h / 2

    def box(
        self, box: Box, fill: str | None, corner=0.0, alpha=1.0, edge="", line=3.0, grow=0.0
    ) -> None:
        """A box of the world; `line` and `grow` are pixels of the picture."""
        x0, y0 = self.at(box[0], box[1])
        w, h = box[2] * self.cam.zoom, box[3] * self.cam.zoom
        x0, y0, w, h = x0 - grow, y0 - grow, w + 2 * grow, h + 2 * grow
        wide, tall = self.form.size
        if alpha <= 0.004 or x0 > wide or y0 > tall or x0 + w < 0 or y0 + h < 0 or w < 0.3:
            return
        corners = [round(v * self.scale) for v in (x0, y0, x0 + w, y0 + h)]
        corners[2:] = max(corners[0], corners[2] - 1), max(corners[1], corners[3] - 1)
        round_by = min(corner * self.cam.zoom + grow, w / 2, h / 2) * self.scale
        self.draw.rounded_rectangle(
            corners,
            round_by,
            rgba(fill, alpha) if fill else None,
            rgba(edge, alpha) if edge else None,
            round(line * self.scale) if edge else 1,
        )

    def rule(self, x0, y0, x1, y1, color: str, wide=3.0, alpha=1.0) -> None:
        """A straight line between two points of the picture."""
        if alpha > 0.004:
            points = [v * self.scale for v in (x0, y0, x1, y1)]
            self.draw.line(points, rgba(color, alpha), round(wide * self.scale))

    def words(
        self, x, y, text, size=LABEL, color=FOAM, alpha=1.0, weight=500, anchor="ls", tracking=0.0
    ) -> float:
        """Text at a point of the picture; returns its width."""
        face = font(size * self.scale, weight)
        placed = (
            spaced(text, face, tracking) if tracking else [(text, 0), ("", face.getlength(text))]
        )
        width = placed[-1][1] / self.scale
        if alpha > 0.004:
            # Pillow ignores the alpha of text on a picture without one, so the letters are a mask.
            shift = {"l": 0.0, "m": width / 2, "r": width}[anchor[0]]
            left, line = (x - shift) * self.scale, y * self.scale
            room = round(face.size * 1.3)
            corner = math.floor(left) - 8, math.floor(line) - room
            mask = Image.new("L", (math.ceil(placed[-1][1]) + 24, 2 * room))
            pen, strong = ImageDraw.Draw(mask), round(255 * min(1.0, alpha))
            for letters, dx in placed[:-1]:
                pen.text(
                    (left - corner[0] + dx, line - corner[1]),
                    letters,
                    strong,
                    face,
                    "l" + anchor[1],
                )
            self.image.paste(color, corner, mask)
        return width

    def label(self, x, y, text, dx=0.0, dy=0.0, **how) -> None:
        """Text at a point of the world, always of the same size."""
        px, py = self.at(x, y)
        self.words(px + dx, py + dy, text, **how)


def places() -> list[tuple[int, int]]:
    """Where the parts of the page are; part 27 is in the bank that the camera visits."""
    rng = random.Random(3)
    rows = [rng.sample(range(BANKS // 4), 4) for _ in range(CHANNELS)]
    order = rng.sample(range(CHANNELS), CHANNELS)
    swap = order.index(CHOSEN[0])
    order[swap], order[27 >> 2] = order[27 >> 2], CHOSEN[0]
    found = [(order[k >> 2], rows[k >> 2][k & 3] * 4 + (k >> 2) % 4) for k in range(64)]
    shift = (CHOSEN[1] - found[27][1]) % BANKS
    return [(c, (b + shift) % BANKS if c == CHOSEN[0] else b) for c, b in found]


PLACES = places()
SHUFFLED = [random.Random(k).random() for k in range(CHANNELS * BANKS)]
HOLDER = {where: k for k, where in enumerate(PLACES)}


def laptop(f: Frame) -> None:
    near = f.seen("laptop")
    outside = f.seen("laptop", "package", "spread")
    if outside <= 0:
        return
    water = f.cam.water
    for k in range(28):  # a soft shadow
        f.box(DECK, INK, 34, 0.009 * near, grow=4 + 2.5 * k)
    f.box(DISPLAY, "#0a2a2f", 34, near)
    inner = (DISPLAY[0] + 20, DISPLAY[1] + 20, DISPLAY[2] - 40, DISPLAY[3] - 52)
    f.box(inner, "#114a51", 18, near)
    f.box(DECK, mixed(water, "#f6fbfb", near), 34, outside)
    key = mixed(mixed(water, FOAM, 0.3), "#c9dfe2", near)
    keys = f.seen("laptop", "package") + 0.3 * f.seen("spread")
    for row in range(6):
        for column in range(14):
            f.box((320 + column * 69, 124 + row * 66, 61, 58), key, 9, keys)
    f.box((540, 560, 520, 236), mixed(water, FOAM, 0.16), 16, keys, edge=key)
    f.box(PACKAGE, mixed(water, "#f6fbfb", near), 26, outside, grow=16)  # an opening in the keys
    display(f, inner, near)


def display(f: Frame, inner: Box, alpha: float) -> None:
    """The words that the model writes, and at the end where the time went."""
    now, (left, _) = f.now, f.at(inner[0], 0)
    left += 44
    top = f.at(0, f.form.typed_at)[1]
    alpha = late(alpha)
    writing = alpha * (now < 60)
    if writing > 0:
        x, y, shown = left, top + 50, 0
        for k, word in enumerate(TYPED):
            start = TYPING[0] + k * TYPING[1]
            if f.clock >= start:  # the waits are for the reader, the model writes on
                shown = k + 1
            width = font(54 * f.scale, 500).getlength(word + " ") / f.scale
            if x + width > left + inner[2] * f.cam.zoom - 80:
                x, y = left, y + 68
            f.words(x, y, word, 54, FOAM, writing * ease((f.clock - start) / 0.2))
            x += width
        read = f"{shown * 1.07:.1f} GB read so far"
        bottom = f.at(0, inner[1] + inner[3])[1] - 36
        f.words(left, bottom, read, LABEL, GLOW, writing * ease((now - 4.2) / 0.5))
        return
    if now < 90:
        return
    full = inner[2] * f.cam.zoom - 88
    # the names stand above the bars, or beside them where the display is low
    step, down, tall, aside = (126, 16, 52, 0) if f.form.wide else (80, -42, 56, 250)
    left_bar, full = left + aside, full - aside
    bars = (
        ("DRAM alone", DRAM_MS, DRAM_MS, 101.0),
        ("llama.cpp", DRAM_MS, THEIRS, 107.6),
        ("my version", MINE_DRAM, MINE, 122.2),
    )
    for k, (name, dram, ms, start) in enumerate(bars):
        grown, y = ease((now - start) / 1.2), top + 40 + k * step
        if grown <= 0:
            continue
        f.words(left, y, name, LABEL, FOAM, alpha * ease(grown * 3))
        until = left_bar + full * min(dram, ms * grown) / THEIRS
        end = left_bar + full * ms * grown / THEIRS
        for x0, x1, color in ((left_bar, until, FOAM), (until, end, "#4fa3a9")):
            if x1 > x0:
                bar = [v * f.scale for v in (x0, y + down, x1, y + down + tall)]
                f.draw.rectangle(bar, rgba(color, alpha))
        there = alpha * ease((grown - 0.8) * 5)
        middle = y + down + tall / 2 + 14
        if 0 < end - until < 140:  # beside a bar whose last part is too short
            f.words(end + 18, middle, f"{ms} ms", LABEL, FOAM, there, anchor="ls")
        else:
            f.words(end - 18, middle, f"{ms} ms", LABEL, INK, there, anchor="rs")


def package(f: Frame) -> None:
    f.box(PACKAGE, SUBSTRATE, 10)
    f.box(DIE, "#124a51", 5)
    x, y, w, h = DIE
    near, inside = f.seen("laptop"), 1 - f.seen("laptop")
    for name, part in (
        ("CPU", (x + 8, y + 8, 62, h - 16)),
        ("GPU", (x + 78, y + 8, w - 86, h - 16)),
    ):
        f.box(part, CELL, 4, inside)
        middle = part[0] + part[2] / 2, part[1] + part[3] / 2
        f.label(*middle, name, alpha=late(f.seen("package")), anchor="mm")
    f.box(DRAM, DIE_COLOR, 5)
    for channel in range(CHANNELS):
        line = bank_box(channel, 0)[1] + BANK[1] / 2
        (x0, y0), (x1, _) = f.at(x + w, line), f.at(DRAM[0], line)
        f.rule(x0, y0, x1, y0, "#3b8a91", 1.0 * f.cam.zoom)
    for middle, *lines in ((x + w / 2, "CPU", "GPU"), (DRAM[0] + w / 2, "DRAM")):
        for k, text in enumerate(lines):
            dy = (k - (len(lines) - 1) / 2) * 46
            f.label(middle, y + h / 2, text, dy=dy, alpha=late(near), anchor="mm")


def banks(f: Frame) -> None:
    close = 1 - f.seen("laptop")
    if close <= 0:
        return
    now, inside = f.now, f.seen("bank", "row")
    for channel in range(CHANNELS):
        for bank in range(BANKS):
            box, visited = bank_box(channel, bank), (channel, bank) == CHOSEN
            f.box(box, CELL, 0.8, close * (1 if visited else 1 - 0.72 * inside))
            # First the banks of one channel, then all of them, then the one to visit.
            one = ramp(now, 30.0 + bank * 0.11, 33.8, 0.3) if channel == CHOSEN[0] else 0.0
            wave = ramp(now, 33.8 + (channel + bank) * 0.05, 36.6, 0.3)
            f.box(box, GLOW, 0.8, max(one, wave * 0.75))
            if visited:
                f.box(box, FOAM, 0.8, ramp(now, 36.6, 39.6, 0.6))
            part = HOLDER.get((channel, bank))
            if part is not None and now > 75:
                gone = ease((now - 89.4) / 0.8)
                f.box(box, FOAM, 0.8, lights(now, part) * (1 - gone) * f.seen("spread", "package"))
            if now > 89.4:  # reads that jump between many pages
                part = (f.clock * 0.7 + SHUFFLED[channel * BANKS + bank]) % 1
                read = max(0.0, 1 - abs(part - 0.2) / 0.2) * ease((now - 89.6) / 0.8)
                f.box(box, FOAM, 0.8, read * f.seen("package"))


def lights(now: float, part: int) -> float:
    """How much of a part of the page has lit up; the one from the row comes first."""
    start = 78.4 if part == 27 else 80.6 + part * 0.05
    return ease((now - start) / 0.35)


def inside(f: Frame) -> None:
    """The rows of the bank that the camera visits."""
    alpha = f.seen("bank", "row")
    if alpha <= 0:
        return
    now = f.now
    alpha = ease((alpha - 0.4) / 0.5)
    f.box(bank_box(*CHOSEN), BANK_COLOR, 0.8, alpha)
    for row in range(ROWS):
        f.box(row_box(row), CELL, 0.06, alpha)
    # Waiting colors the second row, from left to right.
    x, y, w, h = row_box(SECOND)
    f.box(row_box(FIRST), GLOW, 0.06, alpha * ramp(now, 44.0, 53.6, 0.4))
    f.box((x, y, w, h), GLOW, 0.06, alpha * 0.55 * ramp(now, 49.8, 54.2, 0.4))
    waited = ease((now - 50.6) / 2.8)
    f.box((x, y, w * waited, h), CORAL, 0.06, alpha * ramp(now, 50.5, 54.6, 0.3))
    f.box((x, y, w, h), FOAM, 0.06, alpha * ease((now - 54.2) / 0.4))
    tray = open_box(now)
    f.box(tray, DIE_COLOR, 0.1, alpha, edge=GLOW)
    # A row is copied down to where it can be read.
    for row, start, color in ((FIRST, 45.0, GLOW), (SECOND, 54.4, FOAM)):
        part = ease((now - start) / 1.0)
        gone = ease((now - 53.6) / 0.6) if row == FIRST else 0.0
        if part > 0 and gone < 1:
            top = row_box(row)
            box = tuple(a + (b - a) * part for a, b in zip(top, tray, strict=True))
            f.box(box, color, 0.06 + 0.04 * part, alpha * (1 - gone))
            read = ease((part - 0.85) / 0.15) * (1 - gone) * f.seen("bank")
            f.label(
                x + w / 2, tray[1] + tray[3] / 2, "open row", alpha=read, color=INK, anchor="mm"
            )
    measure(f, BX + 0.5, BX + BW - 0.5, BY, -30, "a row: 2 KB", ramp(now, 41.4, 57.2, 0.5))
    pieces(f, *tray)


def open_box(now: float) -> Box:
    taller = 0.9 * ease((now - 57.6) / 1.4)
    return BX + 0.5, OPEN_Y - taller * 0.75, BW - 1, OPEN_TALL + taller


def measure(
    f: Frame, x0: float, x1: float, y: float, up: float, text: str, alpha: float, color=FOAM
) -> None:
    """A measure above or below a part of the drawing, as engineers draw it."""
    (left, line), (right, _) = f.at(x0, y), f.at(x1, y)
    line += up
    f.rule(left, line, right, line, color, 3, alpha)
    for x in (left + 1.5, right - 1.5):
        f.rule(x, line - 12, x, line + 12, color, 3, alpha)
    if up < 0:
        f.words((left + right) / 2, line - 24, text, LABEL, color, alpha, anchor="ms")
    else:
        f.words(left, line + 56, text, LABEL, color, alpha)


def pieces(f: Frame, x: float, y: float, w: float, h: float) -> None:
    """The open row, cut into the parts of eight pages."""
    now = f.now
    cut = ease((now - 59.6) / 0.9)
    if cut <= 0:
        return
    f.box((x, y, w, h), DIE_COLOR, 0.1, edge=GLOW)
    wide, stay = w / 8, f.seen("row")
    three = ease((now - 67.6) / 0.8)
    for k in range(8):
        came = 1.0 if k == 0 else three if k < 4 else 0.0
        color = FOAM if k == 0 else GLOW
        gap = 0.06 * cut
        block = (x + k * wide + gap, y + gap, wide - 2 * gap, h - 2 * gap)
        f.box(block, FOAM if cut < 1 else color, 0.08, max(1 - cut, came * (0.4 + 0.6 * stay)))
    measure(f, x, x + wide, y + h, 56, "256 bytes", cut * stay * ramp(now, 60.4, 67.2, 0.5))
    measure(f, x, x + 4 * wide, y + h, 56, "4 pages: 1 KB", stay * ramp(now, 68.0, 75.4, 0.5))
    unknown = stay * ramp(now, 70.6, 75.4, 0.5)
    f.label(x + 6 * wide, y + h / 2, "?", size=TITLE, color=GLOW, alpha=unknown, anchor="mm")


def page(f: Frame) -> None:
    """The page that the part belongs to, and how its parts lie in the banks."""
    alpha = f.seen("spread")
    if alpha <= 0:
        return
    (x, y, side), step = CARD, CARD[2] / 8
    f.box((x - 4, y - 4, side + 8, side + 8), SUBSTRATE, 6, alpha)
    for k in range(64):
        box = (x + k % 8 * step + 0.8, y + k // 8 * step + 0.8, step - 1.6, step - 1.6)
        f.box(box, CELL, 1.5, alpha)
        f.box(box, FOAM, 1.5, alpha * lights(f.now, k))
    for k in range(64):
        fly = (f.now - 80.6 - k * 0.05) / 1.0
        if 0 < fly < 1 and k != 27:
            x0, y0 = x + k % 8 * step + 0.8, y + k // 8 * step + 0.8
            to, part = bank_box(*PLACES[k]), ease(fly)
            size = (step - 1.6) * (1 - part) + BANK[0] * part
            f.box((x0 + (to[0] - x0) * part, y0 + (to[1] - y0) * part, size, size), FOAM, 1.2)
    how = {"color": f.ink, "alpha": late(alpha)}
    if f.form.wide:
        f.label(x + side / 2, y + side, "one page: 16 KB", dy=66, anchor="ms", **how)
    else:
        f.label(x, y + side / 2, "one page: 16 KB", dx=-28, dy=12, anchor="rs", **how)


def traffic(f: Frame) -> None:
    """Data on its way to the GPU."""
    now, start, end = f.now, DRAM[0] + 1, DIE[0] + 170
    steady = f.seen("package") * max(ramp(now, 15.0, 28.0, 0.6), ramp(now, 88.6, 99.0, 0.6))
    for channel in range(CHANNELS):
        y = bank_box(channel, 0)[1] + BANK[1] / 2
        for k in range(6):
            part = (f.clock * 0.5 + k / 6 + channel * 0.37) % 1
            seen = steady * min(1, part * 8, (1 - part) * 5)
            f.box((start + (end - start) * part, y - 2.2, 8, 4.4), FOAM, 1.4, seen)
    for k in range(len(TYPED)):  # for every word, a read of the weights
        part = (f.clock - TYPING[0] + 0.62 - k * TYPING[1]) / 0.6
        if 0 < part < 1:
            for channel in range(1, CHANNELS, 3):
                y, at = bank_box(channel, 0)[1] + BANK[1] / 2, start + (DIE[0] + 200 - start) * part
                f.box((at - 10, y - 5, 20, 10), FOAM, 4, min(1, 5 * part, 5 - 5 * part))
    under = PACKAGE[1] + PACKAGE[3]
    name = f.seen("package") * ramp(now, 14.4, 27.4, 0.6)
    f.label(DRAM[0] + DRAM[2] / 2, under, "DRAM", dy=62, color=f.ink, alpha=name, anchor="ms")
    named = f.seen("package") * ramp(now, 21.2, 27.2, 0.5)
    for channel in range(CHANNELS):
        y = f.at(0, bank_box(channel, 0)[1] + BANK[1] / 2)[1]
        f.rule(f.at(DIE[0] + DIE[2], 0)[0], y, f.at(DRAM[0], 0)[0], y, FOAM, 3, 0.7 * named)
    middle = (DIE[0] + DIE[2] + DRAM[0]) / 2
    f.label(middle, under, "16 channels", dy=62, color=f.ink, alpha=named, anchor="ms")
    change = f.seen("package") * ramp(now, 92.2, 97.4, 0.5)
    bank = bank_box(CHANNELS - 1, 6)
    f.box(bank, CORAL, 0.8, change, grow=4)
    (x, y), (_, down) = f.at(bank[0] + BANK[0] / 2, bank[1] + BANK[1]), f.at(0, under)
    f.rule(x, y, x, down + 24, CORAL, 3, change)
    f.words(x, down + 66, "this bank changes its row", LABEL, f.ink, change, anchor="ms")


def gauge(f: Frame) -> None:
    """How deep the camera is, in doublings of the memory that the picture is about."""
    alpha = ramp(f.now, 14.0, 98.4, 0.8)
    if alpha <= 0:
        return
    depth = 0.0
    for (start, one), (end, two) in zip(DEPTHS, DEPTHS[1:], strict=False):
        if f.now >= start:
            depth = one + (two - one) * ease((f.now - start) / (end - start))
    fixed, first, last = f.form.gauge

    def along(doublings: float) -> float:
        return first + (last - first) * doublings / MARKS[-1][0]

    def point(way: float) -> tuple[float, float]:
        return (fixed, way) if f.form.wide else (way, fixed)

    f.rule(*point(first), *point(last), f.ink, 3, alpha * 0.3)
    f.rule(*point(first), *point(along(depth)), f.ink, 5, alpha)
    for doublings, size, name in MARKS:
        on = alpha * (0.75 + 0.25 * ease(1 - abs(depth - doublings) / 1.5))
        x, y = point(along(doublings))
        if f.form.wide:
            f.rule(x - 10, y, x + 10, y, f.ink, 3, on)
            f.words(x + 32, y + 2, size, NOTE, f.ink, on, 600)
            f.words(x + 32, y + 38, name, NOTE, f.ink, on, 400)
        else:
            f.rule(x, y - 10, x, y + 10, f.ink, 3, on)
            side = "ls" if doublings < 23 else "rs"
            f.words(x - 14 * (doublings == 23), y + 48, size, NOTE, f.ink, on, 600, side)
            f.words(x - 14 * (doublings == 23), y + 82, name, NOTE, f.ink, on, 400, side)
    x, y = point(along(depth))
    f.draw.ellipse([v * f.scale for v in (x - 13, y - 13, x + 13, y + 13)], rgba(f.ink, alpha))


@lru_cache(2)
def figure_size(form: Format) -> float:
    """The largest size at which all figures fit into the column."""
    widest = max(
        spaced(b.figure.replace("\u00a0", " "), font(FIGURE, 500), -0.045)[-1][1]
        for b in BEATS
        if b.figure
    )
    return FIGURE * min(1.0, form.column[2] / widest)


def text(f: Frame) -> None:
    x, _, width, _ = f.form.column
    for beat in BEATS:
        if not beat.start <= f.now <= beat.end:
            continue
        out = fade((beat.end - f.now) / LEAVE)

        def come(after: float, start: float = beat.start) -> float:
            return ease((f.now - start - after) / 0.6)

        rise, y = 26 * (1 - come(0)), f.form.title_at
        if beat.figure:
            size = figure_size(f.form)
            color = CORAL if beat.lost else f.ink
            y = f.form.figure_at
            f.words(
                x - 0.05 * size,
                y + rise,
                beat.figure.replace("\u00a0", " "),
                size,
                color,
                out * come(0),
                500,
                tracking=-0.045,
            )
            y += 104
        big, weight, step = (SENTENCE, 400, 72) if beat.figure else (TITLE, 500, 92)
        for line in wrapped(beat.sentence, big, weight, width):
            late = come(0.15 if beat.figure else 0)
            f.words(
                x,
                y + rise,
                line.replace("\u00a0", " "),
                big,
                f.ink,
                out * late,
                weight,
                tracking=0 if beat.figure else -0.025,
            )
            y += step
        f.words(x, y + 8, beat.note, NOTE, f.ink, 0.75 * out * come(0.4), 400)
    low = 1030 if f.form.wide else 1332
    on = 0.8 if f.form.wide else 0.8 * (1 - f.seen("laptop"))  # where the text meets the laptop
    if on > 0:
        f.words(x, low, "Schematic: positions and order are made up.", 28, f.ink, on, 400)


@lru_cache(2)
def veil(form: Format) -> Image.Image:
    """Where the water covers the drawing, so that the text stands on calm ground."""
    start, end = form.veil
    length = form.size[0] if form.wide else form.size[1]
    values = bytes(round(255 * (1 - ease((k - start) / (end - start)))) for k in range(length))
    strip = Image.frombytes("L", (length, 1) if form.wide else (1, length), values)
    return strip.resize(form.size)


@lru_cache(2)
def light(form: Format) -> Image.Image:
    """Light falls in from above."""
    w, h = form.size
    values = bytes(round(255 - 22 * (k / h) ** 1.5) for k in range(h))
    return Image.frombytes("L", (1, h), values).resize((w, h)).convert("RGB")


def picture(form: Format, now: float) -> Image.Image:
    f = Frame(now, form)
    for part in (laptop, package, banks, inside, page, traffic):
        part(f)
    f.flatten()
    f.image.paste(f.cam.water, (0, 0), veil(form))
    f.draw = ImageDraw.Draw(f.image, "RGBA")
    gauge(f)
    text(f)
    return ImageChops.multiply(f.image, light(form))


def raw(form: Format, number: int) -> bytes:
    return picture(form, number / FPS).tobytes()


def film(form: Format, out: str) -> None:
    w, h = form.size
    command = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24"]
    command += ["-s", f"{w}x{h}", "-r", str(FPS), "-i", "-", "-c:v", "libx264"]
    command += ["-preset", "slow", "-crf", "24", "-pix_fmt", "yuv420p", "-g", "15"]
    command += ["-movflags", "+faststart", out]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as ffmpeg, ProcessPoolExecutor(6) as pool:
        assert ffmpeg.stdin
        for data in pool.map(partial(raw, form), range(round(END * FPS)), chunksize=8):
            ffmpeg.stdin.write(data)
        ffmpeg.stdin.close()


def stills(form: Format, out: str, times: list[float]) -> None:
    across = 3 if form.wide else 5
    w, h = (640, 360) if form.wide else (432, 540)
    sheet = Image.new("RGB", (across * (w + 8), -(-len(times) // across) * (h + 8)), "#888888")
    with ProcessPoolExecutor(6) as pool:
        for k, image in enumerate(pool.map(partial(picture, form), times)):
            small = image.resize((w, h), Image.Resampling.LANCZOS)
            sheet.paste(small, (k % across * (w + 8), k // across * (h + 8)))
    sheet.save(out)


def main() -> None:
    if sys.argv[1] == "text":
        for beat in BEATS:
            words = f"{beat.figure} {beat.sentence} {beat.note}".split()
            spare = min(shown(beat.end), END) - shown(beat.start) - 0.4 * len(words)
            print(
                f"{shown(beat.start):6.1f} {spare:+5.1f} s to spare  {beat.figure} {beat.sentence}"
            )
        return
    form = FORMATS[sys.argv[1]]
    if sys.argv[2] == "film":
        film(form, sys.argv[3])
    else:
        stills(form, sys.argv[3], [float(v) for v in sys.argv[4:]])


if __name__ == "__main__":
    main()
