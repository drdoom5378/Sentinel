#!/usr/bin/env python3
"""Shared Reel layout engine (Oct 29 2026, after reel89 overflow/overlap defects).

Every Reel render script MUST place text through this module:
  * measure()/fit_block(): text is measured with the REAL font (and the real emoji bitmaps), then auto-shrinks
    (never below MIN_FS=48, REACH R4) and wraps to fit inside TEXT_ZONE (safe zone minus a 40px margin).
  * flow(): chips in a row wrap onto a new row when they don't fit inside their card.
  * CAPTION_BAND: the reserved word-caption band. Nothing else may be placed in it; captions go ONLY there
    (below the mascot card, never on top of it).
  * keep_in_zone(): shifts a box (mascot card, avatar, pop overshoot) so it stays inside the safe zone.
  * REC (Recorder): every drawn element (text, chip, caption, card, mascot) is recorded per frame with its bbox,
    alpha, parent and group. Dump with REC.dump(path) and gate with scripts/qa_layout.py --layout <json>.
Frame 1080x1920. Safe zone x 60-960, y 220-1480.
"""
import json, re, math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1920
SAFE = (60, 220, 960, 1480)               # IG safe zone (x0,y0,x1,y1)
MARGIN = 40                               # text must keep >= 40px inside the safe zone
TEXT_ZONE = (SAFE[0]+MARGIN, SAFE[1]+MARGIN, SAFE[2]-MARGIN, SAFE[3]-MARGIN)   # (100,260,920,1440)
CAPTION_BAND = (TEXT_ZONE[0], 1352, TEXT_ZONE[2], 1440)                        # reserved for word captions only
CONTENT_BOTTOM = CAPTION_BAND[1] - 16     # every non-caption element must end above this
MIN_FS = 48

FD = str(Path(__file__).resolve().parent / "fonts")
XB = f"{FD}/OpenSauceSans-ExtraBold.ttf"
BLK = f"{FD}/OpenSauceSans-Black.ttf"
BD = f"{FD}/OpenSauceSans-Bold.ttf"
SB = f"{FD}/OpenSauceSans-SemiBold.ttf"
MONO = f"{FD}/IBMPlexMono-SemiBold.ttf"
EMO = f"{FD}/NotoColorEmoji.ttf"

class LayoutError(Exception):
    pass

_fc = {}
def F(p, s):
    s = int(round(s))
    if (p, s) not in _fc: _fc[(p, s)] = ImageFont.truetype(p, s)
    return _fc[(p, s)]

_D = ImageDraw.Draw(Image.new("L", (1, 1)))
def tw(t, f): return _D.textlength(t, font=f)

# ---------------- emoji
def _is_emo(c):
    o = ord(c)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF or o in (0xFE0F, 0x200D, 0x20E3, 0x2122, 0x2139, 0x231A, 0x231B, 0x23E9, 0x23F0, 0x25B6)

def segments(text):
    """split into [(str, is_emoji)] keeping emoji clusters (ZWJ, VS16, flags) together"""
    out = []
    for c in text:
        e = _is_emo(c)
        if out and out[-1][1] == e: out[-1][0] += c
        else: out.append([c, e])
    return [(s, e) for s, e in out]

_ec = {}
_EF = None
def emoji(ch, size):
    """emoji cluster rendered with Noto Color Emoji, scaled to `size` px tall (RGBA)"""
    global _EF
    size = max(4, int(round(size)))
    if (ch, size) in _ec: return _ec[(ch, size)]
    png = Path(__file__).resolve().parent / "emoji" / ("-".join(f"{ord(c):X}" for c in ch if ord(c) != 0xFE0F) + ".png")
    if png.exists():   # pre-rendered Noto emoji (works where colour-emoji fonts are unsupported, e.g. in a browser)
        base = Image.open(png).convert("RGBA")
        im = base.resize((max(1, int(base.width * size / base.height)), size), Image.LANCZOS)
        _ec[(ch, size)] = im
        return im
    if _EF is None: _EF = ImageFont.truetype(EMO, 109)
    im = Image.new("RGBA", (40 + 150 * max(1, len(ch)), 170), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((8, 8), ch, font=_EF, embedded_color=True)
    bb = im.getbbox()
    if bb is None: raise LayoutError(f"emoji {ch!r} renders empty")
    im = im.crop(bb); im = im.resize((max(1, int(im.width * size / im.height)), size), Image.LANCZOS)
    _ec[(ch, size)] = im
    return im

EMO_SCALE = 0.94    # emoji height relative to font size
EMO_GAP = 0.16      # gap between text and an emoji, relative to font size

def measure(text, fpath, fs):
    """advance width of a string (text + emoji bitmaps) at font size fs"""
    f = F(fpath, fs); w = 0.0; segs = segments(text)
    for i, (s, e) in enumerate(segs):
        if e:
            if i > 0 and not segs[i-1][0].endswith(" "): w += fs * EMO_GAP
            w += emoji(s, fs * EMO_SCALE).width
        else:
            w += tw(s, f)
    return w

def draw_text(img, x, yb, text, fpath, fs, fill):
    """draw text+emoji on img with LEFT/BASELINE anchor at (x,yb); returns the ink bbox (x0,y0,x1,y1)"""
    d = ImageDraw.Draw(img); f = F(fpath, fs); bb = None; segs = segments(text)
    for i, (s, e) in enumerate(segs):
        if e:
            if i > 0 and not segs[i-1][0].endswith(" "): x += fs * EMO_GAP
            em = emoji(s, fs * EMO_SCALE); ey = yb - fs * 0.36 - em.height / 2
            img.alpha_composite(em, (int(round(x)), int(round(ey))))
            b = (x, ey, x + em.width, ey + em.height); x += em.width
        else:
            if s.strip():
                d.text((x, yb), s, font=f, fill=fill, anchor="ls"); b = d.textbbox((x, yb), s, font=f, anchor="ls")
            else: b = None
            x += tw(s, f)
        if b: bb = b if bb is None else (min(bb[0], b[0]), min(bb[1], b[1]), max(bb[2], b[2]), max(bb[3], b[3]))
    return bb

def ink_box(text, fpath, fs, x=0, yb=0):
    """ink bbox without drawing (font bbox + emoji bitmaps)"""
    f = F(fpath, fs); bb = None; segs = segments(text)
    for i, (s, e) in enumerate(segs):
        if e:
            if i > 0 and not segs[i-1][0].endswith(" "): x += fs * EMO_GAP
            em = emoji(s, fs * EMO_SCALE); ey = yb - fs * 0.36 - em.height / 2
            b = (x, ey, x + em.width, ey + em.height); x += em.width
        else:
            b = _D.textbbox((x, yb), s, font=f, anchor="ls") if s.strip() else None
            x += tw(s, f)
        if b: bb = b if bb is None else (min(bb[0], b[0]), min(bb[1], b[1]), max(bb[2], b[2]), max(bb[3], b[3]))
    return bb

def fit_size(text, fpath, size, max_w, min_size=MIN_FS):
    """largest font size <= size whose measured width fits max_w; LayoutError if even min_size doesn't fit"""
    fs = int(size)
    while fs >= min_size:
        if measure(text, fpath, fs) <= max_w: return fs
        fs -= 1
    raise LayoutError(f"{text!r} does not fit {max_w}px even at {min_size}px: wrap it or shorten it")

# ---------------- multi-line rich text
class Span:
    def __init__(self, text, color, tag=None):
        self.text, self.color, self.tag = text, color, tag

def _tokens(spans):
    """words with their span; '\n' inside a span forces a line break"""
    toks = []
    for sp in spans:
        parts = re.split(r"(\n)", sp.text)
        for p in parts:
            if p == "\n": toks.append(("\n", sp)); continue
            for w in p.split(" "):
                if w: toks.append((w, sp))
    return toks

class Block:
    """laid-out rich text: .fs, .lines=[[(word,span,x_rel),...]], .width, .height. Place with .words(x,y,align,box_w)"""
    def __init__(self, fpath, fs, lines, line_h):
        self.fpath, self.fs, self.lines, self.line_h = fpath, fs, lines, line_h
        f = F(fpath, fs); self.asc, self.desc = f.getmetrics()
        self.lw = [ (l[-1][2] + measure(l[-1][0], fpath, fs)) if l else 0 for l in lines ]
        self.width = max(self.lw) if self.lw else 0
        self.height = self.asc + self.desc + (len(lines) - 1) * line_h
    def words(self, x, y, align="left", box_w=None):
        """absolute placed words: dicts (w,span,x,yb,fs,i_line,i_word). (x,y)=top-left of the block box (or of box_w for center)"""
        out = []; k = 0
        for li, l in enumerate(self.lines):
            off = 0 if align == "left" else ((box_w or self.width) - self.lw[li]) / 2
            yb = y + self.asc + li * self.line_h
            for (w, sp, xr) in l:
                out.append(dict(w=w, span=sp, x=x + off + xr, yb=yb, fs=self.fs, k=k)); k += 1
        return out

def _layout_lines(toks, fpath, fs, max_w, wrap):
    sp = tw(" ", F(fpath, fs)); lines = [[]]; x = 0.0
    for w, s in toks:
        if w == "\n": lines.append([]); x = 0.0; continue
        ww = measure(w, fpath, fs)
        if lines[-1] and wrap and x + sp + ww > max_w:
            lines.append([]); x = 0.0
        if lines[-1]: x += sp
        lines[-1].append((w, s, x)); x += ww
    return [l for l in lines if l]

def fit_block(spans, fpath, size, max_w, min_size=MIN_FS, max_lines=4, line_gap=1.24, shrink_floor=0.8):
    """Fit rich text into max_w: keep the author's line breaks and shrink (down to max(min_size, size*shrink_floor));
    if still too wide, word-wrap at that size; if that needs more than max_lines, keep shrinking down to min_size.
    Every line's measured width (font + emoji) is <= max_w, or LayoutError."""
    if isinstance(spans, str): spans = [Span(spans, (0, 0, 0))]
    toks = _tokens(spans); floor = max(min_size, int(size * shrink_floor))
    for fs in range(int(size), floor - 1, -1):
        L = _layout_lines(toks, fpath, fs, max_w, wrap=False); b = Block(fpath, fs, L, fs * line_gap)
        if b.width <= max_w: return b
    for fs in range(floor, min_size - 1, -1):
        L = _layout_lines(toks, fpath, fs, max_w, wrap=True); b = Block(fpath, fs, L, fs * line_gap)
        if b.width <= max_w and len(L) <= max_lines: return b
    raise LayoutError(f"text {' '.join(t for t,_ in toks)!r} cannot fit {max_w}px in {max_lines} lines at >= {min_size}px")

def draw_words(img, words, fpath, fill_fn=None):
    """draw placed words; returns per-word ink boxes"""
    boxes = []
    for w in words:
        col = fill_fn(w) if fill_fn else w["span"].color
        boxes.append(draw_text(img, w["x"], w["yb"], w["w"], fpath, w["fs"], col))
    return boxes

def union(boxes):
    boxes = [b for b in boxes if b]
    if not boxes: return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))

# ---------------- chips flow / zone helpers
def flow(widths, max_w, gap_x=24, gap_y=20, h=80):
    """wrap a row of chips: returns [(x_rel,y_rel)] so no chip crosses max_w; LayoutError if one chip alone is too wide"""
    pos = []; x = 0; y = 0
    for w in widths:
        if w > max_w: raise LayoutError(f"chip {w}px wider than its card's inner width {max_w}px")
        if x > 0 and x + w > max_w: x = 0; y += h + gap_y
        pos.append((x, y)); x += w + gap_x
    return pos, y + h

def keep_in_zone(x0, y0, x1, y1, zone=SAFE):
    """shift a box so it lies inside zone; returns (dx,dy)"""
    dx = dy = 0
    if x0 < zone[0]: dx = zone[0] - x0
    elif x1 > zone[2]: dx = zone[2] - x1
    if y0 < zone[1]: dy = zone[1] - y0
    elif y1 > zone[3]: dy = zone[3] - y1
    return dx, dy

def inter(a, b):
    return max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))

# ---------------- recorder
TEXT_KINDS = ("text", "chip", "caption")
SOLID_KINDS = ("text", "chip", "caption", "card", "mascot")

class Layer:
    """an RGBA sub-image (e.g. a card) plus the elements drawn on it, in local coordinates"""
    def __init__(self, img, name):
        self.img, self.name, self.el = img, name, []
    def add(self, kind, name, bbox, parent="__self__", fs=None):
        if bbox is None: return
        self.el.append(dict(kind=kind, id=f"{self.name}.{name}", bbox=list(map(float, bbox)),
                            parent=(self.name if parent == "__self__" else parent), fs=fs))

class Recorder:
    def __init__(self): self.frames = {}; self.t = None; self.on = True
    def begin(self, t): self.t = round(t, 4); self.frames[self.t] = []
    def add(self, kind, id, bbox, alpha=1.0, parent=None, group=None, fs=None, scale=1.0):
        if not self.on or self.t is None or bbox is None or alpha <= 0.02: return
        self.frames[self.t].append(dict(kind=kind, id=id, bbox=[round(float(v), 1) for v in bbox], alpha=round(float(alpha), 3),
                                        parent=parent, group=group, fs=(round(fs * scale, 1) if fs else None), scale=round(scale, 3)))
    def put_layer(self, fg, layer, x, y, alpha=1.0, scale=1.0, card_box=None, card_kind="card", group=None):
        """composite layer.img at (x,y) (already scaled image expected if scale!=1 is applied here), record its elements"""
        im = layer.img
        if scale != 1.0: im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
        if alpha < 1: im = fade(im, alpha)
        fg.alpha_composite(im, (int(x), int(y)))
        sx = im.width / layer.img.width; sy = im.height / layer.img.height
        T = lambda b: (int(x) + b[0] * sx, int(y) + b[1] * sy, int(x) + b[2] * sx, int(y) + b[3] * sy)
        if card_box is not None: self.add(card_kind, layer.name, T(card_box), alpha, None, group, None, sx)
        for e in layer.el:
            self.add(e["kind"], e["id"], T(e["bbox"]), alpha, e["parent"], group, e["fs"], sx)
    def dump(self, path, meta=None):
        json.dump(dict(meta=dict(W=W, H=H, SAFE=SAFE, TEXT_ZONE=TEXT_ZONE, CAPTION_BAND=CAPTION_BAND, MIN_FS=MIN_FS, **(meta or {})),
                       frames=[dict(t=t, el=v) for t, v in sorted(self.frames.items())]), open(path, "w"))

REC = Recorder()

def clamp(x, a=0, b=1): return max(a, min(b, x))
def fade(im, a):
    if a >= 1: return im
    im = im.copy(); im.putalpha(im.getchannel("A").point(lambda v: int(v * clamp(a)))); return im
