#!/usr/bin/env python3
"""darkfmt.py - library for the ORIGINAL dark "Format A / 3D UI" codeinreallife_ Reels.

Look (as in the old grid): near-black navy background, small mono tag chip on top, big bold white hook ending in a
👀 emoji, a 3D neon cuboid stage (array / stack / tree), a dark syntax-coloured code card with a COMPLETE function,
and a green accent "Fix: ..." line at the bottom.

Gate-safe geometry (scripts/qa_layout.py must PASS):
  * every drawn text is >= 48px (code >= 44px, role "code"); nothing outside the safe zone x60-960 / y220-1480
  * content lives in y 260-1336; the band y 1352-1440 is reserved for ONE caption = the green Fix line
  * text ink x 100-920. Cuboid labels are recorded as text, so they are >= 48px too.
All drawing goes through Canvas, which records every element so the gate can check every frame.
"""
from __future__ import annotations
import math, re, sys, json
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter
sys.path.insert(0, str(Path(__file__).resolve().parent))
import layout as L   # real-font measuring + emoji + the gate's zone constants

W, H, FPS = 1080, 1920, 30
BG = (0x05, 0x07, 0x0A)
SLATE = (0x1E, 0x29, 0x3B); SLATE_MID = (0x25, 0x32, 0x48); NEUTRAL = (0x33, 0x41, 0x55)
CYAN = (0x06, 0xB6, 0xD4); CYAN_LT = (0x38, 0xBD, 0xF8)
AMBER = (0xF9, 0x73, 0x16); AMBER_LT = (0xFB, 0xBF, 0x24)
EMERALD = (0x22, 0xC5, 0x5E); EMERALD_LT = (0x4A, 0xDE, 0x80)
VIOLET = (0x8B, 0x5C, 0xF6); VIOLET_LT = (0xC0, 0xA4, 0xFF)
RED = (0xB9, 0x1C, 0x1C); RED_LT = (0xF8, 0x71, 0x71)
WHITE = (255, 255, 255); GREY = (0x94, 0xA3, 0xB8); GREY_DK = (0x64, 0x74, 0x8B); MUTED = (0xC4, 0xCB, 0xD4)
PANEL = (0x0A, 0x12, 0x1A); CODE_BG = (0x0B, 0x0F, 0x17); CODE_BORDER = (0x1E, 0x29, 0x3B)
KW = (0xFF, 0x7B, 0x72); FN = (0xD2, 0xA8, 0xFF); BUILTIN = (0xFF, 0xA6, 0x57); NUM_C = (0x79, 0xC0, 0xFF)
CMT = (0x8B, 0x94, 0x9E); DEF_TXT = (0xE6, 0xED, 0xF3); STR_C = (0xA5, 0xD6, 0xFF)

FD = str(Path(__file__).resolve().parent / "fonts")
SANS_XB = f"{FD}/OpenSauceSans-ExtraBold.ttf"
SANS_SB = f"{FD}/OpenSauceSans-SemiBold.ttf"
MONO_M = f"{FD}/IBMPlexMono-Medium.ttf"
MONO_B = f"{FD}/IBMPlexMono-SemiBold.ttf"
MONO_BOLD = f"{FD}/IBMPlexMono-Bold.ttf"

TZ = L.TEXT_ZONE            # (100,260,920,1440)
BAND = L.CAPTION_BAND       # (100,1352,920,1440)
CONTENT_BOTTOM = BAND[1] - 16   # 1336
CODE_FS, CODE_LH = 44, 54

def clamp(x, a=0.0, b=1.0): return max(a, min(b, x))
def lerp(a, b, t): return a + (b - a) * t
def ease(t): t = clamp(t); return t * t * (3 - 2 * t)
def seg(t, a, b): return 1.0 if b <= a else clamp((t - a) / (b - a))
def shade(c, f): return tuple(max(0, min(255, int(v * f))) for v in c)
def blend(a, b, t): t = clamp(t); return tuple(int(lerp(x, y, t)) for x, y in zip(a, b))

# ---------------------------------------------------------------- 3D projection
YAW = math.radians(6); PX = 0.575; PY = 0.5; SC = 1.0
def project(x, y, z, ox=510, oy=0):
    xr = x * math.cos(YAW) - y * math.sin(YAW); yr = x * math.sin(YAW) + y * math.cos(YAW)
    return ox + xr * SC, oy + yr * PY * SC - z * PX * SC

KEYWORDS = {"def", "for", "in", "return", "if", "else", "elif", "while", "and", "from", "import", "not", "or", "class", "lambda"}
BUILTINS = {"len", "range", "sum", "min", "max", "dict", "zip", "list", "set", "sorted", "enumerate"}
_TOK = re.compile(r"(#.*$)|(\"[^\"]*\")|('[^']*')|([A-Za-z_][A-Za-z_0-9]*)|(\d+)|(\s+)|(.)")
def tokenize(line, fn_names=()):
    out, prev_def = [], False
    for m in _TOK.finditer(line):
        cmt, st, st2, ident, num, ws, other = m.groups()
        if cmt: out.append((cmt, CMT))
        elif st or st2: out.append((st or st2, STR_C))
        elif ident:
            if ident in KEYWORDS: out.append((ident, KW)); prev_def = ident == "def"; continue
            if prev_def or ident in fn_names or ident in ("append", "pop"): out.append((ident, FN))
            elif ident in BUILTINS: out.append((ident, BUILTIN))
            else: out.append((ident, DEF_TXT))
            prev_def = False
        elif num: out.append((num, NUM_C))
        else: out.append((ws or other, DEF_TXT))
    return out

def mwidth(s, fpath, fs):
    """measure with the arrow glyph taken from the mono font"""
    if "\u2192" in s and fpath not in (MONO_BOLD, MONO_M):
        return sum(L.measure(p, MONO_BOLD if p == "\u2192" else fpath, fs) for p in re.split("(\u2192)", s) if p)
    return L.measure(s, fpath, fs)

class Canvas:
    """one frame: RGBA image + recorded elements (for the layout gate)"""
    def __init__(self, t):
        self.t = t; self.img = Image.new("RGBA", (W, H), BG + (255,)); self.el = []; self._n = 0

    def rec(self, kind, id, bbox, alpha=1.0, parent=None, group=None, fs=None, role=None):
        if bbox is None or alpha <= 0.02: return
        e = dict(kind=kind, id=id, bbox=[round(float(v), 1) for v in bbox], alpha=round(alpha, 3), parent=parent,
                 group=group, fs=fs, scale=1.0)
        if role: e["role"] = role
        self.el.append(e)

    def text(self, x, yb, s, fpath, fs, fill, id, kind="text", parent=None, alpha=1.0, group=None, role=None, shadow=False):
        """left/baseline text, returns ink bbox. alpha<1 draws via a layer. The arrow glyph (not in the sans font)
        is drawn from the mono font automatically."""
        if "\u2192" in s and fpath != MONO_BOLD and fpath != MONO_M:
            parts = re.split("(\u2192)", s); bbs = []
            for j, pt in enumerate(parts):
                if not pt: continue
                fp = MONO_BOLD if pt == "\u2192" else fpath
                bbs.append(self.text(x, yb, pt, fp, fs, fill, f"{id}.a{j}", kind, parent, alpha, group or id, role, shadow))
                x += L.measure(pt, fp, fs)
            return bbs[0] if bbs else None
        return self._text(x, yb, s, fpath, fs, fill, id, kind, parent, alpha, group, role, shadow)

    def _text(self, x, yb, s, fpath, fs, fill, id, kind="text", parent=None, alpha=1.0, group=None, role=None, shadow=False):
        if alpha < 1.0:
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            bb = L.draw_text(lay, x, yb, s, fpath, fs, fill)
            lay.putalpha(lay.getchannel("A").point(lambda v: int(v * clamp(alpha))))
            self.img.alpha_composite(lay)
        else:
            if shadow: L.draw_text(self.img, x + 2, yb + 2, s, fpath, fs, (0, 0, 0))
            bb = L.draw_text(self.img, x, yb, s, fpath, fs, fill)
        self.rec(kind, id, bb, alpha, parent, group, fs, role)
        return bb

    def fct(self, cx, yb, s, fpath, fs, fill, id, max_w=None, **kw):
        """centred text that auto-shrinks (never below 48px) to fit the text zone"""
        max_w = max_w or (TZ[2] - TZ[0])
        while mwidth(s, fpath, fs) > max_w and fs > 48: fs -= 1
        assert mwidth(s, fpath, fs) <= max_w, (s, fs)
        return self.ctext(cx, yb, s, fpath, fs, fill, id, **kw)

    def ctext(self, cx, yb, s, fpath, fs, fill, id, **kw):
        w = mwidth(s, fpath, fs)
        return self.text(cx - w / 2, yb, s, fpath, fs, fill, id, **kw)

    def block(self, spans, fpath, size, y, id, max_w=820, max_lines=3, align="center", alpha=1.0, x=None, **kw):
        """rich multi-line text via layout.fit_block; spans=[(text,color)], returns (bottom_y, fs)"""
        sp = [L.Span(s, c) for s, c in spans]
        b = L.fit_block(sp, fpath, size, max_w, max_lines=max_lines)
        x0 = TZ[0] if x is None else x
        words = b.words(x0, y, align=align, box_w=max_w)
        boxes = []
        for w in words:
            boxes.append(self.text(w["x"], w["yb"], w["w"], fpath, w["fs"], w["span"].color, f"{id}.{w['k']}", alpha=alpha,
                                   group=id, **kw))
        return y + b.height, b.fs

    def chip(self, x, y, s, fpath, fs, text_col, border, id, alpha=1.0, pad=(18, 8), parent=None):
        """rounded chip with text; recorded as 'chip' (ink box of the text)."""
        w = L.measure(s, fpath, fs); asc, desc = L.F(fpath, fs).getmetrics()
        h = asc + desc + pad[1] * 2
        d = ImageDraw.Draw(self.img)
        d.rounded_rectangle((x, y, x + w + pad[0] * 2, y + h), radius=14, fill=PANEL, outline=border, width=2)
        self.text(x + pad[0], y + pad[1] + asc, s, fpath, fs, text_col, id, kind="chip", alpha=alpha, parent=parent)
        return (x, y, x + w + pad[0] * 2, y + h)

    def pill_rect(self, box, fill, outline, radius=18, width=2):
        ImageDraw.Draw(self.img).rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)

    # ---- 3D
    def box3(self, x, y, z0, w, d, h, color, oy, label=None, label_col=WHITE, id=None, alpha=1.0):
        if h <= 0.5: return
        P = lambda dx, dy, dz: project(x + dx, y + dy, z0 + dz, oy=oy)
        f0, f1, f2, f3 = P(0, d, 0), P(w, d, 0), P(w, d, h), P(0, d, h)
        r0, r1, r2, r3 = P(w, d, 0), P(w, 0, 0), P(w, 0, h), P(w, d, h)
        t0, t1, t2, t3 = P(0, 0, h), P(w, 0, h), P(w, d, h), P(0, d, h)
        dr = ImageDraw.Draw(self.img) if alpha >= 1 else None
        if alpha < 1:
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0)); dr = ImageDraw.Draw(lay)
        dr.polygon([f0, f1, f2, f3], fill=shade(color, 0.92)); dr.polygon([r0, r1, r2, r3], fill=shade(color, 0.66))
        dr.polygon([t0, t1, t2, t3], fill=shade(color, 1.22))
        edge = shade(color, 0.45)
        for a, b in [(f0, f1), (f1, f2), (f2, f3), (f3, f0), (r1, r2), (t0, t1), (t1, t2), (t3, t0)]:
            dr.line([a, b], fill=edge, width=1)
        if alpha < 1:
            lay.putalpha(lay.getchannel("A").point(lambda v: int(v * clamp(alpha)))); self.img.alpha_composite(lay)
        if label is not None:
            fx = (f0[0] + f1[0]) / 2; fyc = (f0[1] + f3[1]) / 2
            fs = 48; asc, desc = L.F(MONO_BOLD, fs).getmetrics()
            wlab = L.measure(label, MONO_BOLD, fs)
            self.text(fx - wlab / 2, fyc + fs * 0.34, label, MONO_BOLD, fs, label_col, id or f"lab{self._n}", shadow=True, alpha=alpha)
            self._n += 1

    def wire3(self, x, y, z0, w, d, h, color, oy):
        P = lambda dx, dy, dz: project(x + dx, y + dy, z0 + dz, oy=oy)
        dr = ImageDraw.Draw(self.img)
        pts = {k: P(*k) for k in [(a, b, c) for a in (0, w) for b in (0, d) for c in (0, h)]}
        for a, b in [((0, d, 0), (0, d, h)), ((w, d, 0), (w, d, h)), ((w, 0, 0), (w, 0, h)), ((0, d, h), (w, d, h)),
                     ((0, 0, h), (w, 0, h)), ((w, 0, h), (w, d, h)), ((0, 0, h), (0, d, h)), ((w, d, 0), (w, 0, 0))]:
            dr.line([pts[a], pts[b]], fill=color, width=2)

    def cone(self, tip, bl, br, color, alpha=60):
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); ImageDraw.Draw(ov).polygon([tip, bl, br], fill=(*color, alpha))
        ov = ov.filter(ImageFilter.GaussianBlur(7)); self.img.alpha_composite(ov)

    # ---- code card (complete function, never clipped)
    def code_card(self, code_lines, top, hl=None, hl_col=CYAN, id="code", alpha=1.0, x0=64, x1=956, tokens=None,
                  outline=CODE_BORDER, fn_names=()):
        """returns bottom y. lines drawn at 44px mono, recorded role=code, parent = the card."""
        card_h = 22 + len(code_lines) * CODE_LH + 22 + 18
        box = (x0, top, x1, top + card_h)
        d = ImageDraw.Draw(self.img)
        d.rounded_rectangle(box, radius=18, fill=CODE_BG, outline=outline, width=2)
        for i, col in enumerate([(0xFF, 0x5F, 0x57), (0xFE, 0xBC, 0x2E), (0x28, 0xC8, 0x40)]):
            bx, by = x0 + 24 + i * 24, top + 14
            d.ellipse([bx, by, bx + 14, by + 14], fill=col)
        self.rec("card", id, box, 1.0)
        ytop = top + 22 + 18
        hls = hl if isinstance(hl, (list, tuple)) else ([hl] if hl else [])
        if hls:
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
            for ln in hls:
                hy = ytop + (ln - 1) * CODE_LH
                od.rounded_rectangle((x0 + 10, hy - 2, x1 - 10, hy + CODE_LH - 6), radius=8, fill=(*hl_col, 62))
                od.rectangle((x0 + 10, hy - 2, x0 + 16, hy + CODE_LH - 6), fill=(*hl_col, 235))
            self.img.alpha_composite(ov)
        for i, line in enumerate(code_lines):
            toks = (tokens[i] if tokens else tokenize(line, fn_names))
            yb = ytop + i * CODE_LH + 40
            x = TZ[0]
            ink = None
            for s, col in toks:
                bb = L.draw_text(self.img, x, yb, s, MONO_M, CODE_FS, col); x += L.measure(s, MONO_M, CODE_FS)
                if bb: ink = bb if ink is None else (min(ink[0], bb[0]), min(ink[1], bb[1]), max(ink[2], bb[2]), max(ink[3], bb[3]))
            self.rec("text", f"{id}.l{i+1}", ink, 1.0, parent=id, fs=CODE_FS, role="code")
        return box[3]

    def done(self):
        return self.img.convert("RGB")

def check_code_fits(code_lines):
    for s in code_lines:
        w = L.measure(s, MONO_M, CODE_FS)
        assert TZ[0] + w <= TZ[2] - 1, f"code line too wide ({w:.0f}px): {s!r}"
    assert len(code_lines) <= 9, "max 9 code lines (must fit under the stage)"

# ---------------------------------------------------------------- SFX (no music, no voice)
def sfx_track(duration, events, seed=7):
    """events: [(t, kind)] kind in push,pop,tick,whoosh,chime,buzz,pop_ok. Returns stereo int16 array. SFX only."""
    import numpy as np
    SR = 48000; n = int(duration * SR); out = np.zeros(n); rng = np.random.default_rng(seed)
    def add(ts, sig):
        i = int(ts * SR); j = min(n, i + len(sig))
        if 0 <= i < n: out[i:j] += sig[: j - i]
    for ts, k in events:
        if k in ("push", "pop"):
            Ls = int(0.12 * SR); tt = np.arange(Ls) / SR
            f = (720 * np.exp(-tt * 16) + 300) if k == "push" else (300 * np.exp(-tt * 10) + 900)
            add(ts, np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 28) * 0.16)
        elif k == "tick":
            Ls = int(0.03 * SR); tt = np.arange(Ls) / SR
            add(ts, np.sin(2 * np.pi * 1500 * tt) * np.exp(-tt * 140) * 0.07)
        elif k == "whoosh":
            Ls = int(0.35 * SR); tt = np.arange(Ls) / SR
            nz = np.convolve(rng.standard_normal(Ls), np.ones(36) / 36, mode="same")
            add(ts, nz * np.sin(np.pi * tt / tt[-1]) ** 2 * 0.08)
        elif k == "chime":
            for q, f in enumerate((880, 1174)):
                Ls = int(0.9 * SR); tt = np.arange(Ls) / SR
                add(ts + q * 0.1, (np.sin(2 * np.pi * f * tt) + 0.25 * np.sin(2 * np.pi * 2.01 * f * tt)) * np.exp(-tt * 5) * 0.06)
        elif k == "buzz":
            Ls = int(0.28 * SR); tt = np.arange(Ls) / SR
            add(ts, np.sign(np.sin(2 * np.pi * 150 * tt)) * np.exp(-tt * 9) * 0.05)
    out = np.tanh(out * 1.4) / 1.4
    out = out / max(1e-9, np.abs(out).max()) * 0.25   # peak about -12 dBFS
    return (np.stack([out, np.roll(out, 96)], axis=1) * 32767).astype(np.int16), SR
