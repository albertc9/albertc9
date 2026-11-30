"""Builds the SVG panels of the profile README (Warm Paper style).

    python tools/build.py          # every panel
    python tools/build.py stats    # only the activity panel (run daily by .github/workflows/profile-stats.yml)

All text is converted to outlines, because GitHub does not load fonts for images.
Fonts: Literata and DM Sans (SIL Open Font License, see tools/fonts).
"""
import io, json, math, pathlib, random, re, sys, urllib.request
from datetime import date
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen

ROOT = pathlib.Path(__file__).resolve().parent.parent
F = ROOT / "tools" / "fonts"
OUT = ROOT / "assets"

USER = "albertc9"
STATS_API = "https://github-readme-stats-one-black-62.vercel.app/api"   # own deployment of albertc9/github-readme-stats
STREAK_API = "https://streak-stats.demolab.com/"
CALENDAR_API = "https://github-contributions-api.jogruber.de/v4"       # daily contribution counts, past year

def static(file, **axes):
    f = instancer.instantiateVariableFont(TTFont(F / file), axes)
    buf = io.BytesIO(); f.save(buf); data = buf.getvalue()
    return TTFont(io.BytesIO(data)), hb.Font(hb.Face(data))

FONTS = {
    "display": static("Literata.ttf", opsz=72, wght=400),
    "serif": static("Literata.ttf", opsz=20, wght=400),
    "italic": static("Literata-Italic.ttf", opsz=20, wght=400),
    "sans": static("DMSans.ttf", opsz=14, wght=400),
    "sans-medium": static("DMSans.ttf", opsz=14, wght=500),
}

def shape(text, font, features=None):
    tt, hbf = FONTS[font]
    buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties()
    hb.shape(hbf, buf, {"kern": True, "liga": True, **(features or {})})
    assert all(i.codepoint != 0 for i in buf.glyph_infos), f"missing glyph in {text!r} ({font})"
    return tt, buf

def width(text, font, size, tracking=0.0, features=None):
    tt, buf = shape(text, font, features)
    return sum(p.x_advance for p in buf.glyph_positions) * size / tt["head"].unitsPerEm + tracking * len(buf.glyph_infos)

def text_path(text, font, size, x, y, tracking=0.0, features=None):
    tt, buf = shape(text, font, features)
    s = size / tt["head"].unitsPerEm
    gs, order = tt.getGlyphSet(), tt.getGlyphOrder()
    pen = SVGPathPen(gs, ntos=lambda v: f"{v:.1f}".rstrip("0").rstrip("."))
    cx = 0.0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        gs[order[info.codepoint]].draw(TransformPen(pen, (s, 0, 0, -s, x + (cx + pos.x_offset) * s, y - pos.y_offset * s)))
        cx += pos.x_advance + tracking / s
    return pen.getCommands()

def wrap(text, font, size, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if cur and width(trial, font, size) > max_w: lines.append(cur); cur = word
        else: cur = trial
    return lines + [cur]

def block(text, font, size, x, y, leading, max_w, center_in=None):
    """Wrapped lines as one path; returns (d, number of lines)."""
    lines = wrap(text, font, size, max_w)
    d = []
    for i, ln in enumerate(lines):
        lx = x if center_in is None else (center_in - width(ln, font, size)) / 2
        d.append(text_path(ln, font, size, lx, y + i * leading))
    return " ".join(d), len(lines)

def justified(text, font, size, x, y, leading, max_w, track=0.0):
    """Break lines so word gaps stay even (least squared slack), then justify every line but the last."""
    words = text.split(); ww = [width(w, font, size, track) for w in words]; sp = width("n n", font, size) - 2 * width("n", font, size) + track
    n = len(words); INF = float("inf"); best = [INF] * (n + 1); prev = [0] * (n + 1); best[0] = 0
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            gaps = max(1, j - i - 1)
            if sum(ww[i:j]) + 0.85 * sp * (j - i - 1) > max_w: break      # spaces may also tighten a little
            if j == n:                                                     # last line: free, unless it is a stub of a few words
                cost = 1e6 if sum(ww[i:j]) + sp * (j - i - 1) < 0.3 * max_w else 0
            else:
                cost = ((max_w - sum(ww[i:j])) / gaps - sp) ** 2
            if best[i] + cost < best[j]: best[j], prev[j] = best[i] + cost, i
    cuts, j = [], n
    while j > 0: cuts.append((prev[j], j)); j = prev[j]
    d, worst = [], 0.0
    for k, (i, j) in enumerate(reversed(cuts)):
        gap = min(sp, (max_w - sum(ww[i:j])) / max(1, j - i - 1)) if j == n else (max_w - sum(ww[i:j])) / max(1, j - i - 1)
        worst = max(worst, gap / sp); cx = x
        for w in range(i, j):
            d.append(text_path(words[w], font, size, cx, y + k * leading, track)); cx += ww[w] + gap
    return " ".join(d), len(cuts), worst

T = {
    "light": dict(canvas="#faf9f5", ink="#141413", strong="#252523", body="#3d3d3a", muted="#66635d", slab="#141413", wave="#cc785c",
                  brand="#b35738", tint="#e8e0d2", amber="#e8a55a", rule="#e6dfd8", dark="#181715"),
    "dark":  dict(canvas="#181715", ink="#faf9f5", strong="#ece8e0", body="#d4d0c7", muted="#a8a49b", slab="#faf9f5", wave="#b35738",
                  brand="#cc785c", tint="#2f2c28", amber="#e8a55a", rule="#3a3733", dark="#252320"),
}
W, X0 = 1280, 108
ABOUT = ("I develop hardware architectures for high-energy physics instrumentation, with a focus on FPGA prototyping. "
         "Currently, I'm developing a real-time full-band AI trigger for radio-based HE ν detectors. "
         "At the same time, we are upgrading the HERIS-V2 project, a radiation-hardened RISC-V processor designed for readout or front-end processing in HEP.")
QUOTE = "“Do not store up for yourselves treasures on earth… But store up for yourselves treasures in heaven.”"
EMAIL = "albert.zhang@cern.ch"
SOURCE = "MATTHEW 6:19\u201320"
NAME = ("Albert Zhang", None)

class Hand:
    """Hand-drawn primitives: smooth curves through slightly wandering points, same result every run (seeded)."""
    def __init__(self, seed): self.r = random.Random(seed)
    def noise(self, amp):
        r = self.r; f = (r.uniform(.7, 1.3), r.uniform(2, 3), r.uniform(4, 6)); ph = [r.uniform(0, 6.283) for _ in f]
        return lambda u: amp * (.6 * math.sin(6.283 * f[0] * u + ph[0]) + .3 * math.sin(6.283 * f[1] * u + ph[1]) + .1 * math.sin(6.283 * f[2] * u + ph[2]))
    @staticmethod
    def spline(pts, closed=False):
        n = len(pts); g = (lambda i: pts[i % n]) if closed else (lambda i: pts[max(0, min(n - 1, i))])
        d = [f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"]
        for i in range(n if closed else n - 1):
            p0, p1, p2, p3 = g(i - 1), g(i), g(i + 1), g(i + 2)
            d.append(f"C{p1[0] + (p2[0] - p0[0]) / 6:.1f} {p1[1] + (p2[1] - p0[1]) / 6:.1f} {p2[0] - (p3[0] - p1[0]) / 6:.1f} {p2[1] - (p3[1] - p1[1]) / 6:.1f} {p2[0]:.1f} {p2[1]:.1f}")
        return "".join(d) + ("Z" if closed else "")
    def line(self, a, b, amp=1.5, n=7):
        nz = self.noise(amp); L = math.hypot(b[0] - a[0], b[1] - a[1]) or 1; px, py = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
        return self.spline([(a[0] + (b[0] - a[0]) * i / n + px * nz(i / n), a[1] + (b[1] - a[1]) * i / n + py * nz(i / n)) for i in range(n + 1)])
    def through(self, pts, amp=1.2):
        nz, mz = self.noise(amp), self.noise(amp)
        return self.spline([(x + nz(i / len(pts)), y + mz(i / len(pts))) for i, (x, y) in enumerate(pts)])
    def arc(self, cx, cy, r, a0, a1, amp=1.6, n=8):
        nz = self.noise(amp)
        return self.spline([(cx + (r + nz(i / n)) * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + (r + nz(i / n)) * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)])
    def blob(self, cx, cy, r, amp=3.0, n=12):
        nz = self.noise(amp)
        return self.spline([(cx + (r + nz(i / n)) * math.cos(6.283 * i / n), cy + (r + nz(i / n)) * math.sin(6.283 * i / n)) for i in range(n)], closed=True)

def station(c):
    """A radio-neutrino station in ice. Clean, bold, even strokes; the hand shows in the organic colour shapes, not in shaky lines.
    Geometry: the radio signal leaves the vertex at the Cherenkov angle (56 deg in ice) from the neutrino's direction and reaches the antenna from below."""
    h = Hand(7)
    y0 = 158                                             # snow surface
    V, A = (1060, 270), (900, 224)                       # interaction vertex, antenna centre
    to_ant = math.degrees(math.atan2(A[1] - V[1], A[0] - V[0]))
    axis = math.radians(to_ant + 360 - 56)               # neutrino direction: 56 deg from the signal path, downgoing
    dx, dy = math.cos(axis), math.sin(axis)
    assert dy > 0 and abs(math.degrees(math.acos(dx * math.cos(math.radians(to_ant)) + dy * math.sin(math.radians(to_ant)))) - 56) < 0.01
    nu, t = [], 300.0
    while t > 30:                                         # dashes of slightly uneven length, as a hand would leave them
        L = h.r.uniform(11, 15)
        nu.append(f"M{V[0] - t * dx:.1f} {V[1] - t * dy:.1f}L{V[0] - (t - L) * dx:.1f} {V[1] - (t - L) * dy:.1f}")
        t -= L + h.r.uniform(13, 16)
    nu = "".join(nu)
    lx, ly = V[0] - 236 * dx - 52, V[1] - 236 * dy - 28     # the letter nu, drawn as a stroke like everything else
    nu_glyph = f"M{lx:.1f} {ly + 5:.1f}c3 -5 9 -5 10.5 1l6.5 24c7 -8 11 -18 9.5 -29"
    sun_ring = h.arc(1097, 111, 58, 133, 407, 1.4, 12)     # outline sits a little off the colour, and stops at the snow
    surf = [(548, y0 + 2), (700, y0 - 1), (850, y0 + 2), (990, y0 - 1), (1140, y0 + 2), (1300, y0 - 2)]
    ice = Hand.spline(surf + [(1420, y0), (1420, 300), (1300, 308), (1180, 316), (1040, 314), (900, 312), (760, 305), (655, 286), (588, 244), (556, 198)], closed=True)
    sw = 5
    ink = f'fill="none" stroke="{c["ink"]}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"'
    clay = f'fill="none" stroke="{c["brand"]}" stroke-width="{sw}" stroke-linecap="round"'
    lpda = lambda x: f"M{x} {y0 + 16}V{y0 + 124}" + "".join(f"M{x - w} {y}H{x + w}" for y, w in ((y0 + 30, 40), (y0 + 54, 31), (y0 + 78, 22), (y0 + 102, 13)))
    antenna = lpda(A[0]) + lpda(740)                      # two of the station's buried antennas
    mast = f"M632 {y0}V108"                                # the station tower with its solar panel
    panel = "M607 84L653 72L658 100L612 112Z"
    def arc(r, a0=to_ant % 360 - 24, a1=to_ant % 360 + 30):
        p0 = (V[0] + r * math.cos(math.radians(a0)), V[1] + r * math.sin(math.radians(a0)))
        p1 = (V[0] + r * math.cos(math.radians(a1)), V[1] + r * math.sin(math.radians(a1)))
        return f"M{p0[0]:.1f} {p0[1]:.1f}A{r} {r} 0 0 1 {p1[0]:.1f} {p1[1]:.1f}"
    arcs = [arc(r) for r in (42, 76, 110)]
    return f"""<path d="{h.blob(1090, 116, 56, 2.2, 10)}" fill="{c['amber']}"/>
<path d="{ice}" fill="{c['tint']}"/>
<path d="{Hand.spline(surf)}" {ink}/>
<path d="{sun_ring}" {ink}/>
<path d="{antenna}{mast}" {ink}/>
<path d="{panel}" fill="{c['brand']}" stroke="{c['ink']}" stroke-width="{sw}" stroke-linejoin="round"/>
<path d="{nu}" {ink}/>
<path d="{nu_glyph}" {ink}/>
<circle class="n" cx="{V[0]}" cy="{V[1]}" r="6.5" fill="{c['brand']}" style="--x:{-300 * dx:.1f}px;--y:{-300 * dy:.1f}px"/>
<circle class="v" cx="{V[0]}" cy="{V[1]}" r="8" fill="{c['brand']}"/>
<path d="{' '.join(arcs)}" {clay} stroke-opacity=".28"/>
""" + "".join(f'<path class="a a{i + 1}" d="{d}" {clay}/>\n' for i, d in enumerate(arcs))

STATUS = "Listening to ice"
PARA = 27.25
PARA_TRACK = 0.5     # letter-spacing in px, tuned with PARA so the justified lines space evenly

def svg(h, label, inner, extra=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {h}" width="{W}" height="{h}" role="img" aria-label="{label}">\n'
            f'{extra}<defs><clipPath id="c"><rect width="{W}" height="{h}" rx="16"/></clipPath></defs>\n<g clip-path="url(#c)">\n{inner}</g>\n</svg>\n')

def hero(c):
    para, n, hero.worst = justified(ABOUT, "serif", PARA, X0, 316, 41.5, W - 2 * X0, PARA_TRACK)
    h = round(316 + (n - 1) * 41.5 + 56)
    # One loop every 8 s: the neutrino arrives (.n), the vertex flashes (.v), three wavefronts light up in turn (.a), then rest.
    # Without animation (reduced motion, or a renderer that does not animate) the scene is simply shown complete.
    style = ("<style>"
             ".n{opacity:0;animation:n 8s linear infinite}"
             "@keyframes n{0%{transform:translate(var(--x),var(--y));opacity:0}1.5%{opacity:1}12%{transform:translate(0,0);opacity:1}13%,100%{transform:translate(0,0);opacity:0}}"
             ".v{transform-box:fill-box;transform-origin:center;animation:v 8s ease-out infinite}"
             "@keyframes v{0%,12%{transform:scale(1)}15%{transform:scale(1.55)}24%,100%{transform:scale(1)}}"
             ".a{animation:a 8s ease-out infinite backwards}.a1{animation-delay:1s}.a2{animation-delay:1.3s}.a3{animation-delay:1.6s}"
             "@keyframes a{0%{opacity:0}3%,9%{opacity:1}22%,100%{opacity:0}}"
             ".s{animation:b 3.6s ease-in-out infinite}@keyframes b{50%{opacity:.35}}"
             "@media (prefers-reduced-motion:reduce){.n,.v,.a,.s{animation:none}}</style>\n")
    pill_w = 34 + width(STATUS, "sans-medium", 15.5) + 20
    inner = f"""<rect width="{W}" height="{h}" fill="{c['canvas']}"/>
<g transform="translate(256 -14) scale(.8)">
{station(c)}</g>
<rect x="{X0}" y="36" width="{pill_w:.0f}" height="34" rx="17" fill="{c['tint']}"/>
<circle class="s" cx="{X0 + 19}" cy="53" r="4.5" fill="{c['brand']}"/>
<path d="{text_path(STATUS, 'sans-medium', 15.5, X0 + 34, 58.3)}" fill="{c['strong']}"/>
<path d="{text_path('EXPERIMENTAL HIGH-ENERGY PHYSICS', 'sans-medium', 16, X0 + pill_w + 22, 58.7, 2.5)}" fill="{c['muted']}"/>
<path d="{text_path(NAME[0], 'display', 80, X0 - 3, 180, -1.6, NAME[1])}" fill="{c['ink']}"/>
<path d="M{X0} 250H{W - X0}" stroke="{c['rule']}" stroke-width="1.5"/>
<path d="{para}" fill="{c['strong']}"/>
"""
    return svg(h, "Albert Zhang. " + ABOUT.replace('"', ""), inner, style)

def colophon(c):
    t = "Set in Literata and DM Sans"
    d = text_path(t, "italic", 21, (W - width(t, "italic", 21)) / 2, 40)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} 64" width="{W}" height="64" role="img" aria-label="{t}">\n<path d="{d}" fill="{c["muted"]}"/>\n</svg>\n'

# The closing row is two half-width cards side by side: the quote on the left, contact on the right (its own image, so it can be a link).
# Each image is exactly half the width and the gap between the cards is drawn inside the images, so the row lines up with the panels above.
HALF, HALF_H, GAP, INNER = W // 2, 212, 28, 46

def half(side, label, inner, c):
    x = 0 if side == "left" else GAP // 2
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {HALF} {HALF_H}" width="{HALF}" height="{HALF_H}" role="img" aria-label="{label}">\n'
            f'<rect x="{x}" width="{HALF - GAP // 2}" height="{HALF_H}" rx="16" fill="{c["canvas"]}"/>\n{inner}</svg>\n')

def quote(c):
    hang = width("\u201c", "italic", 25)                                   # the opening mark hangs in the margin so the text edge stays straight
    lines = wrap(QUOTE, "italic", 25, HALF - GAP // 2 - X0 - INNER + hang)
    top = (HALF_H - ((len(lines) - 1) * 38 + 40)) / 2 + 20                 # quote and source centred as a block
    d = " ".join(text_path(ln, "italic", 25, X0 - (hang if i == 0 else 0), top + i * 38) for i, ln in enumerate(lines))
    src = text_path(SOURCE, "sans-medium", 14.5, X0, top + (len(lines) - 1) * 38 + 40, 2.2)
    label = QUOTE.strip("\u201c\u201d") + " Matthew 6:19-20"
    return half("left", label, f'<path d="{d}" fill="{c["body"]}"/>\n<path d="{src}" fill="{c["muted"]}"/>\n', c)

def contact(c):
    mid, bx, x = HALF_H / 2, HALF - X0 - 24, GAP // 2 + INNER
    on = "#ffffff" if c["canvas"] == "#faf9f5" else "#141413"   # on-primary per theme
    inner = f"""<path d="{text_path('CONTACT', 'sans-medium', 16, x, mid - 20, 2.5)}" fill="{c['muted']}"/>
<path d="{text_path(EMAIL, 'display', 32, x - 1, mid + 24, -0.4)}" fill="{c['ink']}"/>
<circle cx="{bx}" cy="{mid}" r="24" fill="{c['brand']}"/>
<path d="M{bx - 10} {mid}H{bx + 10}M{bx + 2} {mid - 8}L{bx + 10} {mid}L{bx + 2} {mid + 8}" fill="none" stroke="{on}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>
"""
    return half("right", "Contact: " + EMAIL, inner, c)

def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "profile-readme"})
    with urllib.request.urlopen(req, timeout=45) as r:
        return r.read().decode()

def fetch_activity():
    """Numbers come from the stats deployment (so its corrections apply) and from streak-stats. Any gap stops the build, leaving the old panel in place."""
    card = get(f"{STATS_API}?username={USER}&count_private=true&include_all_commits=true")
    def stat(key):
        m = re.search(rf'data-testid="{key}"[^>]*>\s*([^<]+?)\s*<', card)
        if not m: sys.exit(f"stats card: no value for {key}")
        return m.group(1)
    langs_card = get(f"{STATS_API}/top-langs/?username={USER}&layout=compact&hide=html,css,ada&langs_count=6")
    langs = [(n, float(p)) for n, p in re.findall(r'data-testid="lang-name"[^>]*>\s*([^<]+?)\s+([\d.]+)%', langs_card)]
    if not langs: sys.exit("languages card: nothing found")
    streak = json.loads(get(f"{STREAK_API}?user={USER}&type=json"))
    days = sorted((date.fromisoformat(d["date"]), d["count"]) for d in json.loads(get(f"{CALENDAR_API}/{USER}?y=last"))["contributions"])
    days = days[len(days) % 7:]                           # whole 7-day windows ending today, so no partial week
    weeks = [(days[i][0], sum(n for _, n in days[i:i + 7])) for i in range(0, len(days), 7)]
    if len(weeks) < 40: sys.exit("contribution calendar: too few weeks")
    return {
        "top": [(stat("stars"), "", "STARS"), (stat("commits"), "", "COMMITS"), (stat("prs"), "", "PULL REQUESTS"), (stat("issues"), "", "ISSUES")],
        "bottom": [(str(streak["currentStreak"]["length"]), "days", "CURRENT STREAK"),
                   (str(streak["longestStreak"]["length"]), "days", "LONGEST STREAK"),
                   (f"{streak['totalContributions']:,}", "", "CONTRIBUTIONS"),
                   (stat("contribs"), "repos", "CONTRIBUTED TO")],
        "langs": langs,
        "weeks": weeks,
    }

def monotone(pts):
    """Smooth curve through the points that never overshoots them (Fritsch-Carlson), so the line stays true to the data."""
    n = len(pts); h = [pts[i + 1][0] - pts[i][0] for i in range(n - 1)]; d = [(pts[i + 1][1] - pts[i][1]) / h[i] for i in range(n - 1)]
    m = [d[0]] + [0 if d[i - 1] * d[i] <= 0 else 2 * d[i - 1] * d[i] / (d[i - 1] + d[i]) for i in range(1, n - 1)] + [d[-1]]
    out = [f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(n - 1):
        out.append(f"C{pts[i][0] + h[i] / 3:.1f} {pts[i][1] + m[i] * h[i] / 3:.1f} {pts[i + 1][0] - h[i] / 3:.1f} {pts[i + 1][1] - m[i + 1] * h[i] / 3:.1f} {pts[i + 1][0]:.1f} {pts[i + 1][1]:.1f}")
    return "".join(out)

def weekly_chart(c, weeks, top, bottom):
    """One series, so no legend: a 2px clay line over a faint fill, two quiet gridlines, month ticks, and only the peak labelled."""
    left, right = X0, W - X0
    peak = max(n for _, n in weeks); step = 25 if peak <= 100 else 50 if peak <= 300 else 100
    ymax = step * math.ceil(peak / step)
    xs = [left + (right - left) * i / (len(weeks) - 1) for i in range(len(weeks))]
    y = lambda v: bottom - (bottom - top) * v / ymax
    pts = [(xs[i], y(n)) for i, (_, n) in enumerate(weeks)]
    line = monotone(pts)
    out = []
    for v in (ymax / 2, ymax):
        out.append(f'<path d="M{left} {y(v):.1f}H{right}" stroke="{c["rule"]}" stroke-width="1.5"/>')
        out.append(f'<path d="{text_path(f"{v:g}", "sans", 14, left, y(v) - 7)}" fill="{c["muted"]}"/>')
    out.append(f'<path d="{line}L{right} {bottom}L{left} {bottom}Z" fill="{c["brand"]}" fill-opacity=".1"/>')
    out.append(f'<path d="M{left} {bottom}H{right}" stroke="{c["muted"]}" stroke-width="1.5"/>')
    out.append(f'<path d="{line}" fill="none" stroke="{c["brand"]}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>')
    seen = None
    for i, (start, _) in enumerate(weeks):
        if start.month != seen and (seen is not None or start.day <= 7):
            if xs[i] < right - 30: out.append(f'<path d="{text_path(start.strftime("%b").upper(), "sans-medium", 13.5, xs[i], bottom + 27, 1.6)}" fill="{c["muted"]}"/>')
        seen = start.month
    i = max(range(len(weeks)), key=lambda k: weeks[k][1]); px, py = pts[i]
    label = f"{peak}"; lw = width(label, "sans-medium", 17)
    out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6.5" fill="{c["brand"]}" stroke="{c["canvas"]}" stroke-width="3"/>')
    above = py - 15 - 22 > y(ymax) + 4 or py - 15 < y(ymax) - 18          # room above the dot without sitting on a gridline?
    lx, ly = (min(max(px - lw / 2, left), right - lw), py - 15) if above else (px + 14, py + 6)
    out.append(f'<path d="{text_path(label, "sans-medium", 17, lx, ly)}" fill="{c["ink"]}"/>')
    return "\n".join(out)

def stats(c, data):
    col, lining = (W - 2 * X0) / 4, {"lnum": True}
    palette = [c["ink"], c["brand"], c["amber"], "#5db8a6", "#8e8b82", "#c9bfad" if c["canvas"] == "#faf9f5" else "#5a554e"]
    out = [f'<rect width="{W}" height="766" fill="{c["canvas"]}"/>',
           f'<path d="{text_path("ACTIVITY", "sans-medium", 16, X0, 66, 2.5)}" fill="{c["muted"]}"/>']
    for row, base in ((data["top"], 146), (data["bottom"], 284)):
        for i, (value, unit, label) in enumerate(row):
            x = X0 + i * col
            accent = c["brand"] if label.startswith("CURRENT") else c["ink"]
            out.append(f'<path d="{text_path(value, "display", 56, x - 2, base, -1, lining)}" fill="{accent}"/>')
            if unit: out.append(f'<path d="{text_path(unit, "sans", 18, x + width(value, "display", 56, -1, lining) + 6, base)}" fill="{c["muted"]}"/>')
            out.append(f'<path d="{text_path(label, "sans-medium", 15.5, x, base + 34, 1.8)}" fill="{c["muted"]}"/>')
    out.append(f'<path d="M{X0} 206H{W - X0}M{X0} 346H{W - X0}M{X0} 596H{W - X0}" stroke="{c["rule"]}" stroke-width="1.5"/>')
    year = f"{sum(n for _, n in data['weeks']):,} IN THE PAST YEAR"
    out.append(f'<path d="{text_path("CONTRIBUTIONS PER WEEK", "sans-medium", 15.5, X0, 392, 1.8)}" fill="{c["muted"]}"/>')
    out.append(f'<path d="{text_path(year, "sans-medium", 15.5, W - X0 - width(year, "sans-medium", 15.5, 1.8) + 1.8, 392, 1.8)}" fill="{c["muted"]}"/>')
    out.append(weekly_chart(c, data["weeks"], 432, 540))
    out.append(f'<path d="{text_path("LANGUAGES", "sans-medium", 15.5, X0, 642, 1.8)}" fill="{c["muted"]}"/>')
    total, x, bar = sum(p for _, p in data["langs"]), X0, W - 2 * X0
    out.append(f'<clipPath id="b"><rect x="{X0}" y="660" width="{bar}" height="12" rx="6"/></clipPath><g clip-path="url(#b)">')
    for i, (_, p) in enumerate(data["langs"]):
        w = bar * p / total
        out.append(f'<rect x="{x:.1f}" y="660" width="{max(w - 3, 1):.1f}" height="12" fill="{palette[i % 6]}"/>'); x += w
    out.append("</g>")
    x = X0
    for i, (name, p) in enumerate(data["langs"]):
        label = f"{name} {p:.1f}%"
        out.append(f'<circle cx="{x + 6:.1f}" cy="708" r="6" fill="{palette[i % 6]}"/>')
        out.append(f'<path d="{text_path(label, "sans", 17, x + 20, 714)}" fill="{c["body"]}"/>')
        x += 20 + width(label, "sans", 17) + 34
    said = ", ".join(f"{v} {u} {l.lower()}".replace("  ", " ") for v, u, l in data["top"] + data["bottom"]) + f". {sum(n for _, n in data['weeks']):,} contributions in the past year, busiest week {max(n for _, n in data['weeks'])}" + ". Languages: " + ", ".join(f"{n} {p:.1f}%" for n, p in data["langs"])
    return svg(766, "Activity: " + said.replace('"', ""), "\n".join(out) + "\n")

if __name__ == "__main__":
    only_stats = sys.argv[1:] == ["stats"]
    OUT.mkdir(exist_ok=True)
    data = fetch_activity()
    static_panels = () if only_stats else (("hero", hero), ("contact", contact), ("quote", quote), ("colophon", colophon))
    for theme, c in T.items():
        for name, fn in static_panels:
            (OUT / f"{name}-{theme}.svg").write_text(fn(c))
        (OUT / f"stats-{theme}.svg").write_text(stats(c, data))
    print("built", "stats" if only_stats else "all panels", "|", ", ".join(f"{v} {u} {l.lower()}".replace("  ", " ") for v, u, l in data["top"] + data["bottom"]))
