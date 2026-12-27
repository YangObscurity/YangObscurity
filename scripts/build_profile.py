"""Generate the profile as one continuous circuit board, cut into full-width strips.

Run from the repository root:  python3 scripts/build_profile.py
Needs fonttools and brotli: GitHub shows an SVG image without web fonts, so
every strip carries the glyphs it uses.

Each strip exists twice: 960 wide, and 400 wide (-m) for phones. The three bus
traces sit at the same fraction of the width in both, so strips join up.
board.json is the top layer of my translator PCB, in 1/100 LCEDA units.
"""
import base64
import io
import json
import math
from functools import lru_cache
from html import escape
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "assets"
BOARD = json.loads((HERE / "board.json").read_text(encoding="utf-8"))

BG, MASK, EDGE, LINE = "#07100d", "#0c211a", "#17392e", "#1b2f28"
COPPER, GOLD, PULSE = "#2f7560", "#d8a74b", "#ffe9b8"
INK, DIM, SILK, JADE, CORAL = "#f4f6ef", "#a3b8ad", "#dce6dc", "#5fd0a6", "#ff7d6c"
SANS, MONO = "Space Grotesk", "JetBrains Mono"
FILES = {SANS: "space-grotesk-latin-wght-normal.woff2", MONO: "jetbrains-mono-latin-wght-normal.woff2"}
STACKS = {SANS: "'Space Grotesk','Segoe UI',Helvetica,Arial,sans-serif",
          MONO: "'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"}
BUS = (32 / 960, 42 / 960, 52 / 960)  # the traces that run down the whole page
TURN = 3.5  # seconds for a bus signal to move by one spacing, the same on every strip
LANES = (0, .36, .7)  # how far apart the three signals run, in spacings
TRAVEL = {False: [0, 0, 0], True: [0, 0, 0]}  # length of each trace above the strip being drawn


# --- type -----------------------------------------------------------------

@lru_cache
def glyphs(family, weight):
    font = TTFont(HERE / "fonts" / FILES[family], recalcTimestamp=False)
    return font.getGlyphSet(location={"wght": weight}), font.getBestCmap(), font["head"].unitsPerEm


def measure(text, size, family=SANS, weight=400):
    glyph_set, cmap, em = glyphs(family, weight)
    return sum(glyph_set[cmap[ord(c)]].width for c in text) * size / em


def face(family, text):
    options = subset.Options(flavor="woff2", layout_features=["kern"])
    font = TTFont(HERE / "fonts" / FILES[family], recalcTimestamp=False)
    cut = subset.Subsetter(options)
    cut.populate(text=text + " ")
    cut.subset(font)
    data = io.BytesIO()
    font.flavor = "woff2"
    font.save(data)
    code = base64.b64encode(data.getvalue()).decode()
    return f"@font-face{{font-family:'{family}';font-weight:300 700;src:url(data:font/woff2;base64,{code}) format('woff2')}}"


class Strip:
    """One full-width slice of the page."""

    def __init__(self, name, w, h, label):
        self.name, self.w, self.h, self.label = name, w, h, label
        self.phone = w < 600
        self.k = w / 960
        self.body, self.css, self.defs = [], [], []
        self.used = {SANS: set(), MONO: set()}

    def add(self, *parts):
        self.body += parts

    def text(self, x, y, s, size, fill=INK, weight=400, family=SANS, anchor="start", room=None, extra=""):
        self.used[family] |= set(s)
        wide = measure(s, size, family, weight)
        left = x - (wide if anchor == "end" else wide / 2 if anchor == "middle" else 0)
        if left < 0 or left + wide > self.w - 12 * self.k or (room and wide > room):
            print(f"  {self.name}: '{s}' is {wide:.0f} wide at {left:.0f}, room {room or self.w}")
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        self.add(f'<text x="{x:g}" y="{y:g}" font-family="{STACKS[family]}" font-size="{size:g}" font-weight="{weight}" fill="{fill}"{a}{extra}>{escape(s)}</text>')

    def lines(self, x, y, rows, size, step, fill=DIM, weight=400, room=None):
        for i, row in enumerate(rows):
            self.text(x, y + i * step, row, size, fill, weight, room=room)

    def bus(self, tap=None):
        """The three traces, a signal on each, and an optional tap to a gold pad at height tap."""
        sw = 2.4 * self.k
        for i, f in enumerate(BUS):
            x = f * self.w
            self.add(f'<path d="M{x:.2f} -2V{self.h + 2}" stroke="{COPPER}" stroke-width="{sw:.2f}"/>')
        if tap is not None:
            x, end = BUS[2] * self.w, self.edge - 14 * (0.6 if self.phone else 1)
            r = 5 if not self.phone else 3
            self.add(f'<path d="M{x:.2f} {tap - (end - x) * .5:.1f}L{x + (end - x) * .5:.1f} {tap}H{end:.1f}" fill="none" stroke="{COPPER}" stroke-width="{sw:.2f}"/>',
                     f'<circle cx="{end:.1f}" cy="{tap}" r="{r}" fill="{GOLD}"/><circle cx="{end:.1f}" cy="{tap}" r="{r * .42:.2f}" fill="{BG}"/>')
        for i, f in enumerate(BUS):
            self.pulse(f"M{f * self.w:.2f} 0V{self.h}", i, self.h)

    def pulse(self, d, lane, length):
        """The bus signal of one lane. It leaves this strip where and when it enters the next."""
        span = 520 if not self.phone else 330
        self.signal(d, span, TURN, LANES[lane] * span - TRAVEL[self.phone][lane], 18 if not self.phone else 10, 2.4 * self.k)
        TRAVEL[self.phone][lane] += length

    def signal(self, d, span, turn, front, length, width, color=PULSE, alpha=1):
        """A dash every `span` along d, moving by one span per turn, so the loop has no visible restart.

        front is where the leading end is when the animation starts."""
        start = (length - front) % span + span
        self.add(f'<path class="sig" d="{d}" fill="none" stroke="{color}" stroke-width="{width:.2f}" stroke-opacity="{alpha}" stroke-linecap="round" stroke-linejoin="round" '
                 f'stroke-dasharray="{length:.2f} {span - length:.2f}" style="--a:{start:.2f}px;--b:{start - span:.2f}px;animation-duration:{turn:g}s"/>')

    def run(self, d, n, width, delay=0.0, speed=170, color=PULSE, pause=.45):
        """A short signal that travels along a path of length n, then rests."""
        dash = 18 if not self.phone else 10
        time = max(1.2, n / speed) / (1 - pause)
        self.add(f'<path class="run" d="{d}" fill="none" stroke="{color}" stroke-width="{width:.2f}" stroke-linecap="round" stroke-linejoin="round" '
                 f'stroke-dasharray="{dash} {n + dash * 3:.0f}" style="--n:{-(n + dash):.0f};--d:{dash}px;animation-duration:{time:.2f}s;animation-delay:{delay:.2f}s"/>')

    @property
    def edge(self):
        return 96 if not self.phone else 44  # where the section names start

    @property
    def col(self):
        return 264 if not self.phone else 44  # where the content starts

    def section(self, name, y):
        """A section name on the left edge, wired to the bus."""
        size = 19 if not self.phone else 16
        self.bus(tap=y - size * .34)
        self.text(self.edge, y, name, size, GOLD, 500)

    def rule(self, y=0):
        x = self.edge
        self.add(f'<path d="M{x} {y + .5}H{self.w - (48 if not self.phone else 20)}" stroke="{LINE}"/>')

    def save(self, round_top=False, round_bottom=False):
        w, h, r = self.w, self.h, 16 if not self.phone else 12
        t, b = (r if round_top else 0), (r if round_bottom else 0)
        shape = (f"M0 {t}" + (f"A{t} {t} 0 0 1 {t} 0" if t else "") + f"H{w - t}" + (f"A{t} {t} 0 0 1 {w} {t}" if t else "") +
                 f"V{h - b}" + (f"A{b} {b} 0 0 1 {w - b} {h}" if b else "") + f"H{b}" + (f"A{b} {b} 0 0 1 0 {h - b}" if b else "") + "Z")
        css = "".join(face(f, "".join(sorted(s))) for f, s in self.used.items() if s) + "".join(self.css)
        css += (".run{stroke-dashoffset:var(--d);animation:run linear infinite}"
                "@keyframes run{0%{stroke-dashoffset:var(--d)}55%,100%{stroke-dashoffset:var(--n)}}"
                ".sig{animation:sig linear infinite}@keyframes sig{from{stroke-dashoffset:var(--a)}to{stroke-dashoffset:var(--b)}}"
                "@media (prefers-reduced-motion:reduce){.run,.sig{display:none}*{animation:none!important}}")
        label = escape(self.label, quote=True)
        # Only the first and last strip are clipped. The others bleed over their edges, so no light line shows between strips.
        clip, use = (f'<clipPath id="page"><path d="{shape}"/></clipPath>', ' clip-path="url(#page)"') if t or b else ("", "")
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" preserveAspectRatio="none" role="img" aria-label="{label}">\n'
               f'<title>{label}</title>\n<style>{css}</style>\n<defs>{clip}{"".join(self.defs)}</defs>\n'
               f'<g{use}>\n<rect x="-2" y="-2" width="{w + 4}" height="{h + 4}" fill="{BG}"/>\n' + "\n".join(self.body) + "\n</g>\n</svg>\n")
        (OUT / f"{self.name}{'-m' if self.phone else ''}.svg").write_text(svg, encoding="utf-8")


# --- the board --------------------------------------------------------------

def absolute(row):
    points = [(row[0], row[1])]
    for dx, dy in zip(row[2::2], row[3::2]):
        points.append((points[-1][0] + dx, points[-1][1] + dy))
    return points


def path(points):
    return "M" + "L".join(f"{x / 100:g} {y / 100:g}" for x, y in points)


def length(points):
    return sum(math.dist(a, b) for a, b in zip(points, points[1:])) / 100


def board(strip, matrix, thick):
    """The translator PCB lying on the page: substrate, mask, copper, pads, silkscreen, signals."""
    w, h = (v / 100 for v in BOARD["size"])
    a, b, c, d, e, f = matrix
    m = lambda dy: f'transform="matrix({a} {b} {c} {d} {e} {f + dy})"'
    slab = f'<rect width="{w:g}" height="{h:g}" rx="7"'
    strip.defs.append(f'<linearGradient id="sheen" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1a4537"/><stop offset=".5" stop-color="{MASK}"/><stop offset="1" stop-color="#081813"/></linearGradient>'
                      f'<radialGradient id="glow"><stop stop-color="#2f7560" stop-opacity=".42"/><stop offset="1" stop-color="#2f7560" stop-opacity="0"/></radialGradient>')
    cx, cy = a * w / 2 + c * h / 2 + e, b * w / 2 + d * h / 2 + f
    strip.add(f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="{(a * w - c * h) * .72:.0f}" ry="{(b * w + d * h) * .7:.0f}" fill="url(#glow)"/>',
              f'<g {m(thick * 3.4)} opacity=".55">{slab} fill="#020504"/></g>',
              f'<g {m(thick)}>{slab} fill="#8a6a2f"/></g>', f'<g {m(thick * .82)}>{slab} fill="{EDGE}"/></g>',
              f'<g {m(0)}>{slab} fill="url(#sheen)" stroke="#3c7a66" stroke-width=".8"/>')
    tracks = [(t[1] / 100, absolute(t[2:])) for t in BOARD["tracks"]]
    for tw in sorted({t[0] for t in tracks}):
        strip.add(f'<path fill="none" stroke="{COPPER}" stroke-linecap="round" stroke-linejoin="round" stroke-width="{tw:g}" d="{"".join(path(p) for q, p in tracks if q == tw)}"/>')
    strip.add(f'<path fill="none" stroke="{SILK}" stroke-opacity=".5" stroke-width=".6" d="{"".join(path(absolute(s[1:])) for s in BOARD["silk"])}"/>')
    for i, (tw, points) in enumerate(sorted((t for t in tracks if length(t[1]) > 95), key=lambda t: -length(t[1]))[:16]):
        strip.run(path(points), length(points), tw * .9, (i * .83) % 5)
    for _, side, shape, x, y, pw, ph, hw, hh in BOARD["pads"]:
        if side == 2:
            continue
        strip.add(f'<rect x="{(x - pw / 2) / 100:g}" y="{(y - ph / 2) / 100:g}" width="{pw / 100:g}" height="{ph / 100:g}" rx="{min(pw, ph) / (200 if shape else 1000):g}" fill="{GOLD}"/>')
        if hw:
            strip.add(f'<rect x="{(x - hw / 2) / 100:g}" y="{(y - hh / 2) / 100:g}" width="{hw / 100:g}" height="{hh / 100:g}" rx="{min(hw, hh) / 200:g}" fill="{BG}"/>')
    for _, x, y, size, drill in BOARD["vias"]:
        strip.add(f'<circle cx="{x / 100:g}" cy="{y / 100:g}" r="{size / 200:g}" fill="{GOLD}"/><circle cx="{x / 100:g}" cy="{y / 100:g}" r="{drill / 200:g}" fill="{BG}"/>')
    for x, y, r in BOARD["holes"]:
        strip.add(f'<circle cx="{x / 100:g}" cy="{y / 100:g}" r="{r / 170:g}" fill="{BG}" stroke="{GOLD}" stroke-width="1.6"/>')
    strip.add("</g>")


# --- strips -----------------------------------------------------------------

def hero(w):
    phone = w < 600
    s = Strip("hero", w, 560 if not phone else 496,
              "YangObscurity. I design the board, write the firmware and build the backend. First-year BSc (Hons) IT student, IoT specialism, Asia Pacific University, Kuala Lumpur.")
    g = 1.52 if not phone else .86
    at = (560, -24) if not phone else (218, 6)
    tilt = (.80 * g, .30 * g, -.62 * g, .50 * g)
    bw, bh = (v / 100 for v in BOARD["size"])
    low = (at[0] + tilt[0] * bw + tilt[2] * bh, at[1] + tilt[1] * bw + tilt[3] * bh)
    rim = lambda x: low[1] - (x - low[0]) * tilt[3] / -tilt[2]  # the board's lower right edge
    # Three traces leave the board, pass under the name and become the page's bus.
    sw = 2.4 * s.k
    for i, f in enumerate(BUS):
        x = f * w
        if not phone:
            y, sx = 514 + i * 10, 812 + i * 24
        else:
            y, sx = 466 + i * 4.2, 356 + i * 10
        c, sy = (14 if not phone else 6), rim(sx) - 6
        d = f"M{sx:.1f} {sy:.1f}V{y - 40 if not phone else y - 24}l{-40 if not phone else -24} {40 if not phone else 24}H{x + c:.2f}L{x:.2f} {y + c}V{s.h + 2}"
        s.add(f'<path d="{d}" fill="none" stroke="{COPPER}" stroke-width="{sw:.2f}" stroke-linejoin="round"/>')
        big = 40 if not phone else 24
        s.pulse(d, i, (y - big - sy) + big * 2 ** .5 + (sx - big - x - c) + c * 2 ** .5 + (s.h - y - c))
    board(s, (*tilt, *at), 9 if not phone else 5)
    if not phone:
        s.text(45, 398, "YangObscurity", 82, INK, 700, extra=' letter-spacing="-2"')
        s.text(48, 446, "I design the board, write the firmware and build the backend.", 23, SILK, 400)
        s.text(48, 479, "First-year BSc (Hons) IT, IoT specialism, Asia Pacific University, Kuala Lumpur", 16.5, DIM)
    else:
        s.text(24, 356, "YangObscurity", 47, INK, 700, extra=' letter-spacing="-1"')
        s.lines(26, 389, ["I design the board, write the", "firmware and build the backend."], 18.5, 24, SILK)
        s.text(26, 444, "First-year IoT student, APU Kuala Lumpur", 15.5, DIM)
    s.save(round_top=True)


def hardware(w):
    phone = w < 600
    s = Strip("hardware", w, 420 if not phone else 540,
              "Hardware. ESP32 translator: a handheld Chinese-English translator taken from schematic to acrylic case, 2022 to 2023. "
              "My own 2-layer board, battery power and GPRS, so it works without Wi-Fi or a phone. LCEDA, IP5306, MicroPython, LVGL.")
    photo = base64.b64encode((HERE / "translator.jpg").read_bytes()).decode()
    x, y, pw, ph = (508, 0, 476, 420) if not phone else (30, 0, 370, 300)
    s.defs.append(f'<linearGradient id="side" x1="0" x2="1"><stop stop-color="{BG}"/><stop offset=".34" stop-color="{BG}" stop-opacity="0"/></linearGradient>'
                  f'<linearGradient id="ends" x1="0" x2="0" y1="0" y2="1"><stop stop-color="{BG}"/><stop offset=".16" stop-color="{BG}" stop-opacity="0"/><stop offset=".8" stop-color="{BG}" stop-opacity="0"/><stop offset="1" stop-color="{BG}"/></linearGradient>')
    s.add(f'<image x="{x}" y="{y}" width="{pw}" height="{ph}" preserveAspectRatio="xMidYMid slice" href="data:image/jpeg;base64,{photo}"/>',
          f'<rect x="{x - 1}" y="{y}" width="{pw + 2}" height="{ph}" fill="{BG}" fill-opacity=".12"/>',
          f'<rect x="{x - 1}" y="{y}" width="{pw + 2}" height="{ph}" fill="url(#side)"/>', f'<rect x="{x - 1}" y="{y}" width="{pw + 2}" height="{ph}" fill="url(#ends)"/>')
    if not phone:
        s.section("Hardware", 118)
        s.text(s.col, 118, "ESP32 translator", 34, INK, 600)
        s.lines(s.col, 158, ["A handheld translator I", "took from schematic to", "acrylic case, 2022 to 2023.", "My own 2-layer board, battery", "power and GPRS, so it needs", "no Wi-Fi or phone."], 18, 27, room=268)
        s.text(s.col, 338, "LCEDA / IP5306 / LVGL", 15, SILK, 400, MONO)
    else:
        s.section("Hardware", 330)
        s.text(s.col, 368, "ESP32 translator", 29, INK, 600)
        s.lines(s.col, 400, ["A handheld translator I took from", "schematic to acrylic case, 2022 to 2023.", "My own 2-layer board, battery power", "and GPRS, so it needs no Wi-Fi or phone."], 17, 25)
        s.text(s.col, 508, "LCEDA / IP5306 / LVGL", 14, SILK, 400, MONO)
    s.save()


CYCLE = 14  # seconds: online, Wi-Fi down while the buffer fills, back online while it drains


def firmware(w):
    phone = w < 600
    s = Strip("firmware", w, 420 if not phone else 520,
              "Firmware. GetDHTData: dual-core FreeRTOS telemetry for the ESP32. The sensor task on core 1 keeps its 1.5 second period, core 0 uploads to FastAPI and PostgreSQL. "
              "When Wi-Fi drops, 127 frames wait in RAM, about 3 minutes, and go out in order on reconnect.")
    s.rule()
    top = 66 if not phone else 40
    s.section("Firmware", top)
    x0, x1 = s.col, w - (48 if not phone else 20)
    if not phone:
        s.text(x0, top, "GetDHTData", 34, INK, 600)
        s.lines(x0, top + 40, ["Dual-core FreeRTOS telemetry that keeps sampling when Wi-Fi drops,", "then sends everything it held, in order."], 18, 27, room=x1 - x0)
        y, bh = 196, 58
    else:
        s.text(x0, top + 38, "GetDHTData", 29, INK, 600)
        s.lines(x0, top + 70, ["Dual-core FreeRTOS telemetry that", "keeps sampling when Wi-Fi drops, then", "sends everything it held, in order."], 17, 25)
        y, bh = 216, 50
    s.css.append(f".down{{animation:down {CYCLE}s {-CYCLE * .4:g}s linear infinite}}.up{{animation:up {CYCLE}s {-CYCLE * .4:g}s linear infinite}}"
                 "@keyframes down{0%,22%{opacity:0}23%,58%{opacity:1}59%,100%{opacity:0}}@keyframes up{0%,22%{opacity:1}23%,58%{opacity:0}59%,100%{opacity:1}}")
    # The chain, left to right; the last hop is the Wi-Fi link.
    blocks = [("Core 1", "sample"), ("Core 1", "JSON"), ("Core 0", "upload"), ("FastAPI", "PostgreSQL")]
    gap = 40 if not phone else 10
    bw = (x1 - x0 - gap * 3) / 4
    f1, f2 = (17, 15) if not phone else (14, 12)
    mid = y + bh / 2
    # Packets run at one steady speed behind the blocks. The dash pattern repeats every `span`, and one
    # turn of the animation moves it by exactly `span`, so the loop has no visible restart.
    pitch, turn, tail = bw + gap, CYCLE / 5, 22 if not phone else 9
    span = pitch * 1.5
    # The front reaches the Wi-Fi hop 0.9 s into a turn, so no packet is ever on it when the link drops or returns.
    front = (2 * pitch + bw / 2 - span * .9 / turn) % span
    s.css.append(f".lit{{opacity:0;animation:lit {turn:g}s ease-out infinite}}@keyframes lit{{0%{{opacity:0}}9%{{opacity:1}}40%,100%{{opacity:0}}}}")
    for i in range(1, 4):
        x = x0 + i * pitch
        wire = f"M{x - gap:.1f} {mid}H{x:.1f}"
        s.add(f'<path d="{wire}" stroke="{COPPER}" stroke-width="2"/>')
        if i == 3:
            s.add(f'<g class="down" opacity="0"><path d="{wire}" stroke="{BG}" stroke-width="4"/><path d="{wire}" stroke="{CORAL}" stroke-width="2" stroke-dasharray="4 5"/></g>')
        hop = f"M{x + bw / 2 - pitch:.1f} {mid}H{x + bw / 2:.1f}"
        s.add('<g class="up">' if i == 3 else "<g>")
        for length, wide, alpha in ((tail, 2, .45), (tail * .5, 2.4, .8), (tail * .16, 3.4 if not phone else 2.6, 1)):
            s.signal(hop, span, turn, front - (i - 1) * pitch, length, wide, alpha=alpha)
        s.add("</g>")
    # When the last hop breaks, core 0 parks its frames in RAM below.
    core, rail = x0 + 2 * pitch + bw / 2, 288
    tie = f"M{core:.1f} {y + bh}V{rail}M{x0} {rail}H{x1}"
    s.add(f'<path d="{tie}" fill="none" stroke="{COPPER}" stroke-width="2"/>',
          f'<g class="down" opacity="0"><path d="{tie}" fill="none" stroke="{GOLD}" stroke-width="2"/></g>')
    label = (x0 + 3 * pitch - gap / 2, y - (13 if not phone else 9), 15 if not phone else 13)
    s.add('<g class="up">'); s.text(*label[:2], "Wi-Fi up", label[2], JADE, anchor="middle")
    s.add('</g><g class="down" opacity="0">'); s.text(*label[:2], "Wi-Fi down", label[2], CORAL, anchor="middle"); s.add("</g>")
    for i, (one, two) in enumerate(blocks):
        x = x0 + i * pitch
        box = f'x="{x:.1f}" y="{y}" width="{bw:.1f}" height="{bh}" rx="5"'
        s.add(f'<rect {box} fill="{MASK}" stroke="{EDGE}" stroke-width="1.2"/>')
        came = ((i * pitch - bw / 2 - front) % span) / span * turn  # when the front reaches this block
        lit = f'<rect class="lit" {box} fill="{COPPER}" fill-opacity=".16" stroke="{JADE}" stroke-opacity=".7" stroke-width="1.2" style="animation-delay:{came - turn:.2f}s"/>'
        s.add(f'<g class="up">{lit}</g>' if i == 3 else lit)
        s.text(x + bw / 2, mid - (4 if not phone else 3), one, f1, INK, 500, anchor="middle", room=bw)
        s.text(x + bw / 2, mid + (17 if not phone else 13), two, f2, DIM, anchor="middle", room=bw)
    # 127 slots of RAM, one bar each. They fill while the link is down and drain first in, first out.
    rows = 1 if not phone else 3
    per = math.ceil(127 / rows)
    step = (x1 - x0) / per
    by, tall, lead = (300, 34, 0) if not phone else (300, 20, 27)
    bar = step * .56
    for k in range(rows):
        count = min(per, 127 - k * per)
        long, yy = count * step - (step - bar), by + k * lead + tall / 2
        line = f'd="M{x0} {yy}H{x0 + long:.2f}" stroke-width="{tall}"'
        # One gold line slides in behind a comb of gaps: filled left to right over 35% of the cycle, drained the same way over the next 35%.
        a, b = 23 + 35 * k * per / 127, 23 + 35 * (k * per + count) / 127
        s.css.append(f"@keyframes f{k}{{0%,{a:.2f}%{{stroke-dashoffset:{long:.1f}px}}{b:.2f}%,{a + 35:.2f}%{{stroke-dashoffset:0}}{b + 35:.2f}%,100%{{stroke-dashoffset:{-long:.1f}px}}}}")
        s.add(f'<path {line} stroke="{EDGE}"/>',
              f'<path {line} stroke="{GOLD}" stroke-dasharray="{long:.2f} {long * 2:.2f}" stroke-dashoffset="{long:.2f}" style="animation:f{k} {CYCLE}s {-CYCLE * .4:g}s linear infinite"/>',
              f'<path {line} stroke="{BG}" stroke-width="{tall + 1}" stroke-dasharray="{step - bar:.3f} {bar:.3f}" stroke-dashoffset="{-bar:.3f}"/>'.replace(f'stroke-width="{tall}" ', ""))
    cap = by + tall + (rows - 1) * lead + (32 if not phone else 28)
    if not phone:
        s.text(x0, cap, "127 frames of RAM hold about 3 minutes offline", 17, SILK)
        s.text(x1, cap, "C / ESP-IDF / FreeRTOS", 15, SILK, 400, MONO, "end")
        s.text(x0, cap + 26, "GetSHT31Data takes the same design to I2C, SNTP time and NVS.", 16, DIM)
    else:
        s.lines(x0, cap, ["127 frames of RAM hold about", "3 minutes offline"], 16, 23, SILK)
        s.text(x0, cap + 62, "C / ESP-IDF / FreeRTOS", 14, SILK, 400, MONO)
    s.save()


def art_lecture(s, x, y, w, h):
    """A prerequisite map, lit as far as the learner has come."""
    nodes = [(0, .5), (.27, .14), (.27, .86), (.55, .32), (.55, .86), (.78, .5), (1, .5)]
    links = [(0, 1), (0, 2), (1, 3), (2, 3), (2, 4), (3, 5), (4, 5), (5, 6)]
    at = [(x + 8 + nx * (w - 16), y + ny * h) for nx, ny in nodes]
    done = {0, 1, 2, 3}
    for i, (p, q) in enumerate(links):
        (ax, ay), (bx, by) = at[p], at[q]
        bend = min(abs(by - ay), (bx - ax) * .7)
        d = f"M{ax:.1f} {ay:.1f}H{bx - bend - (bx - ax) * .15:.1f}L{bx - (bx - ax) * .15:.1f} {by:.1f}H{bx:.1f}"
        lit = p in done and q in done
        s.add(f'<path d="{d}" fill="none" stroke="{JADE if lit else COPPER}" stroke-width="1.8"/>')
    for i, (px, py) in enumerate(at):
        s.add(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="7" fill="{JADE if i in done else BG}" stroke="{JADE if i in done else COPPER}" stroke-width="1.8"/>')


def art_graveyard(s, x, y, w, h):
    """Four agents in line; the test run goes from red to green."""
    left, right, mid, x, w = x, x + w, y + h / 2, x + 16, w - 32
    line = f"M{x:.1f} {mid}H{x + w:.1f}"
    s.add(f'<path d="{line}" stroke="{COPPER}" stroke-width="1.8"/>')
    s.signal(line, w * 1.35, 4.2, 0, 14, 2.2)
    s.text(left, mid + 35, "tests fail", 14, DIM)
    s.text(right, mid + 35, "tests pass", 14, DIM, anchor="end")
    for i in range(4):
        cx = x + w * i / 3
        color = [CORAL, GOLD, GOLD, JADE][i]
        s.add(f'<rect x="{cx - 15:.1f}" y="{mid - 15}" width="30" height="30" rx="5" fill="{MASK}" stroke="{color}" stroke-width="1.8"/>')
        s.add([f'<path d="M{cx - 5:.1f} {mid - 5}l10 10m0-10l-10 10" stroke="{CORAL}" stroke-width="2.2"/>',
               f'<path d="M{cx - 6:.1f} {mid - 4}h12m-12 4h12m-12 4h7" stroke="{GOLD}" stroke-width="1.8"/>',
               f'<path d="M{cx - 6:.1f} {mid}h12m-6-6v12" stroke="{GOLD}" stroke-width="2"/>',
               f'<path d="M{cx - 6:.1f} {mid}l4.5 5 8-10" fill="none" stroke="{JADE}" stroke-width="2.4"/>'][i])


def art_paper(s, x, y, w, h):
    """The same page twice: columns, figure and table stay where they were."""
    pw = h * .76
    for k, (px, tone) in enumerate([(x + 1, DIM), (x + w - pw - 1, SILK)]):
        s.add(f'<rect x="{px:.1f}" y="{y}" width="{pw:.1f}" height="{h}" rx="3" fill="{MASK}" stroke="{COPPER if not k else JADE}" stroke-width="1.6"/>')
        s.text(px + pw / 2, y + h + 19, "English" if not k else "Chinese", 14, DIM, anchor="middle")
        c = (pw - 18) / 2
        out = [f"M{px + 7:.1f} {y + 9}h{pw - 14:.1f}"]
        for j in range(8):
            for side in (0, 1):
                if side == 0 and 2 <= j <= 4:
                    continue
                out.append(f"M{px + 7 + side * (c + 4):.1f} {y + 18 + j * (h - 26) / 7.4:.1f}h{c * (1 if j % 3 else .7):.1f}")
        s.add(f'<path d="{"".join(out)}" stroke="{tone}" stroke-opacity=".75" stroke-width="2"/>',
              f'<rect x="{px + 7:.1f}" y="{y + 18 + 1.5 * (h - 26) / 7.4:.1f}" width="{c:.1f}" height="{2.9 * (h - 26) / 7.4:.1f}" fill="{COPPER}"/>')
    a, b, mid = x + pw + 14, x + w - pw - 14, y + h / 2
    s.add(f'<path d="M{a:.1f} {mid}H{b:.1f}m-6-5l6 5-6 5" fill="none" stroke="{GOLD}" stroke-width="1.8"/>')


def art_images(s, x, y, w, h):
    """One image, two routes: the local one arrives, the remote one is cut."""
    mid, fork = y + h / 2, x + w * .3
    s.add(f'<rect x="{x}" y="{mid - 17}" width="42" height="34" rx="4" fill="{MASK}" stroke="{GOLD}" stroke-width="1.8"/>',
          f'<path d="M{x + 6} {mid + 11}l9-12 7 8 5-5 9 9" fill="none" stroke="{GOLD}" stroke-width="1.8"/><circle cx="{x + 31}" cy="{mid - 8}" r="2.8" fill="{GOLD}"/>')
    s.add(f'<path d="M{x + 42} {mid}H{fork:.1f}" stroke="{COPPER}" stroke-width="1.8"/>')
    for k, (yy, color, name) in enumerate([(y + 14, JADE, "local"), (y + h - 14, CORAL, "remote")]):
        t = abs(yy - mid)
        end = x + w - 62
        d = f"M{x + 42} {mid}H{fork:.1f}l{t:.1f} {yy - mid:.1f}H{end:.1f}"
        if k:
            cut = fork + t + (end - fork - t) * .5
            s.add(f'<path d="M{fork:.1f} {mid}l{t:.1f} {yy - mid:.1f}H{cut - 9:.1f}M{cut + 9:.1f} {yy}H{end:.1f}" fill="none" stroke="{color}" stroke-width="1.8"/>',
                  f'<path d="M{cut - 5:.1f} {yy - 5}l10 10m0-10l-10 10" stroke="{color}" stroke-width="2.2"/>')
        else:
            s.add(f'<path d="{f'M{fork:.1f} {mid}' + d[d.index('l'):]}" fill="none" stroke="{color}" stroke-width="1.8"/>')
            s.signal(d, (end - x) * 1.7, 3.2, 0, 14, 2.2)
        s.text(x + w - 56, yy + 5, name, 16, SILK if not k else DIM)


SOFTWARE = [
    ("lecture", "Interactive-Lecture-Engine", ["Turns Markdown notes into an interactive course,", "with live charts and a map of what to learn first."],
     ["Turns Markdown notes into an interactive", "course, with live charts and a map of", "what to learn first."], art_lecture),
    ("graveyard", "Git-Graveyard", ["Agents that bring abandoned repositories back to", "passing tests, with an independent audit."],
     ["Agents that bring abandoned repositories", "back to passing tests, with an", "independent audit."], art_graveyard),
    ("paper", "en-zh-paper-convert", ["Typesets an English paper in Chinese and keeps its", "columns, figures and tables in place."],
     ["Typesets an English paper in Chinese and", "keeps its columns, figures and tables", "in place."], art_paper),
    ("images", "Open WebUI: missing images", ["Traced why images never reach remote models, and", "published the root cause and a workaround."],
     ["Traced why images never reach remote", "models, and published the root cause", "and a workaround."], art_images),
]


def software(w, i):
    phone = w < 600
    name, title, wide, narrow, art = SOFTWARE[i]
    first = i == 0
    s = Strip(name, w, 156 if not phone else (276 if first else 240), ("Software. " if first else "") + f"{title}: " + " ".join(wide))
    s.rule() if first else s.add(f'<path d="M{s.col} .5H{w - (48 if not phone else 20)}" stroke="{LINE}"/>')
    if not phone:
        y = 62
        s.section("Software", y) if first else s.bus()
        s.text(s.col, y, title, 26, INK, 600, room=420)
        s.lines(s.col, y + 32, wide, 17, 24, room=440)
        art(s, 722, 43, 190, 70)
    else:
        y = 40 if first else 4
        s.section("Software", y) if first else s.bus()
        s.text(s.col, y + 36, title, 23, INK, 600)
        s.lines(s.col, y + 63, narrow, 16.5, 23)
        art(s, s.col, y + 134, 336, 66)
    s.save()


STACK = [("Hardware", ["LCEDA, 2-layer PCB", "IP5306 power, I2C, SPI, UART"]),
         ("Firmware", ["C, ESP-IDF, FreeRTOS", "MicroPython, LVGL"]),
         ("Backend", ["Python, FastAPI", "SQL, PostgreSQL, SQLAlchemy"]),
         ("Web", ["TypeScript, Vue 3", "Next.js 16"]),
         ("Tooling", ["Linux, Docker, Git"])]
VIAS = [("Translator", 0, 1), ("GetDHTData", 1, 2), ("Git-Graveyard", 3, 4)]  # the layers each project joins


def stack(w):
    """The skills as a board's layer stack-up, with a via through the layers a project used."""
    phone = w < 600
    s = Strip("stack", w, 386 if not phone else 414, "Stack. " + " ".join(f"{n}: {', '.join(p)}." for n, p in STACK))
    s.rule()
    y = 66 if not phone else 40
    s.section("Stack", y)
    x0, x1 = s.col, w - (48 if not phone else 20)
    top, high, pitch = (88, 46, 54) if not phone else (62, 60, 67)
    for i, (name, parts) in enumerate(STACK):
        yy = top + i * pitch
        s.add(f'<rect x="{x0}" y="{yy}" width="{x1 - x0}" height="{high}" fill="{MASK}"/>',
              f'<path d="M{x0} {yy + high + 1.5}H{x1}" stroke="{GOLD if not i else COPPER}" stroke-width="3"/>')
        mid = yy + high / 2
        s.text(x0 + (16 if not phone else 12), mid + 6, name, 18 if not phone else 17, INK, 600)
        s.lines(x0 + (118 if not phone else 102), mid + (5.5 if len(parts) == 1 else -4), parts, 15.5, 19, room=250 if not phone else 230)
    if not phone:
        for (name, a, b), x in zip(VIAS, (668, 764, 864)):
            ya, yb = (top + k * pitch + high / 2 for k in (a, b))
            s.text(x, 66, name, 14, SILK, anchor="middle")
            s.add(f'<path d="M{x} 76V{ya}" stroke="{COPPER}" stroke-opacity=".6" stroke-width="1.4"/>', f'<path d="M{x} {ya}V{yb}" stroke="{GOLD}" stroke-width="3.4"/>')
            for v in (ya, yb):
                s.add(f'<circle cx="{x}" cy="{v}" r="8" fill="{GOLD}"/><circle cx="{x}" cy="{v}" r="3.6" fill="{BG}"/>')
    s.save()


def contact(w):
    """The bus ends here: each trace runs out into the pad of one link, and the board stops at its gold fingers."""
    phone = w < 600
    links = [("contact-site", "Portfolio", "yangobscurity.github.io"), ("contact-mail", "Email", "yang.obscurity@gmail.com"), ("contact-in", "LinkedIn", "in/yangobscurity")]
    for i, (name, title, address) in enumerate(links):
        last = i == 2
        h = (78 if not last else 128) if not phone else (74 if not last else 112)
        s = Strip(name, w, h, f"{title}: {address}")
        x1 = w - (48 if not phone else 20)
        s.rule() if not i else s.add(f'<path d="M{s.col} .5H{x1}" stroke="{LINE}"/>')
        base = 47 if not phone else 31
        pad, tap, sw = s.edge - 14 * (.6 if phone else 1), base - (6.5 if not phone else 5.5), 2.4 * s.k
        for lane, f in enumerate(BUS):
            x, c = f * w, 8 if not phone else 4
            if lane > 2 - i:
                continue
            ends = lane == 2 - i
            d = f"M{x:.2f} -2V{tap - c}l{c} {c}H{pad:.1f}" if ends else f"M{x:.2f} -2V{h + 2}"
            s.add(f'<path d="{d}" fill="none" stroke="{COPPER}" stroke-width="{sw:.2f}" stroke-linejoin="round"/>')
            s.pulse(d.replace(" -2V", " 0V"), lane, h)
        rad = 5 if not phone else 3
        s.add(f'<circle cx="{pad:.1f}" cy="{tap}" r="{rad}" fill="{GOLD}"/><circle cx="{pad:.1f}" cy="{tap}" r="{rad * .42:.2f}" fill="{BG}"/>')
        s.text(s.edge, base, title, 19 if not phone else 16, GOLD, 500)
        s.text(s.col, base + (1 if not phone else 26), address, 25 if not phone else 21, INK, 600)
        s.add(f'<path d="M{x1 - 11} {tap + 5}l10-10m-8 0h8v8" fill="none" stroke="{GOLD}" stroke-width="2"/>')
        if last:
            n, fh = (17, 32) if not phone else (12, 24)
            pitch = (x1 - s.edge) / (n - .35)
            for j in range(n):
                s.add(f'<rect x="{s.edge + j * pitch:.2f}" y="{h - fh}" width="{pitch * .65:.2f}" height="{fh + 2}" fill="{GOLD}"/>')
        s.save(round_bottom=last)


def activity(w):
    """Everything around the contribution grid; scripts/place_snake.py drops the day's grid in."""
    phone = w < 600
    s = Strip("activity", w, 222 if not phone else 160, "Activity. A snake eats my GitHub contributions of the last year.")
    s.rule()
    y = 66 if not phone else 40
    s.section("Activity", y)
    x, wide = s.col, (912 if not phone else 380) - s.col
    s.add(f'<svg id="grid" x="{x}" y="{y - 26 if not phone else y + 18}" width="{wide}" height="{wide * 176 / 848:.1f}" viewBox="0 -16 848 176"></svg>')
    s.save()
    made = OUT / f"activity{'-m' if phone else ''}.svg"
    made.rename(HERE / made.name)

if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for width in (960, 400):
        hero(width)
        hardware(width)
        firmware(width)
        for n in range(len(SOFTWARE)):
            software(width, n)
        stack(width)
        activity(width)
        contact(width)
    print(sum(p.stat().st_size for p in OUT.glob("*.svg")) // 1024, "KB in", len(list(OUT.glob("*.svg"))), "files")
