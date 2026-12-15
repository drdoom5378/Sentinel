#!/usr/bin/env python3
"""Week-2 "Tiny Tools with Dev" renderer: payoff -> FULL code scroll -> real run -> Comment CODE.
Reuses darkfmt.py + Dev sprites from /workspace/ig-reel-template-dev-tools (same look as week 1)."""
from __future__ import annotations
import json, math, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "dev_d"))
from darkfmt import *          # noqa
import host_d
from PIL import Image, ImageDraw

MAXW = TZ[2] - TZ[0]           # 820 px
CARD_TOP = 506
VIS = 11                       # visible code rows
CODE_TOP_IN = 64               # first row top inside card (below header + progress)
CARD_BOTTOM = CARD_TOP + CODE_TOP_IN + VIS * CODE_LH + 14
SCROLL_LPS = 5.5               # displayed rows per second (rule: 4-6)
HOLD0, HOLD1 = 0.8, 1.0
LEVEL_Y = 1212
# Bigger code tab for the scroll beat (Dec 15): wider + taller, smaller code font
SC_X0, SC_X1 = 60, 960
SC_TOP, SC_BOTTOM = 470, 1262
SC_FS = 22                       # was 44; fits 64-char lines without wrapping
SC_LH = 40
SC_HEAD = 64                     # header strip with dots + progress
SC_TEXT_X = 100
SC_MAXW = 916 - SC_TEXT_X        # code text stays inside the text zone


def wrap_line(line):
    line = line.replace("\t", "    ")
    if len(line) <= 31 and L.measure(line, MONO_M, CODE_FS) <= MAXW:
        return [(line, False)]
    indent = len(line) - len(line.lstrip(" "))
    cont = " " * min(indent + 2, 8)
    rows, rest, first = [], line, True
    while True:
        prefix = "" if first else cont
        width = 31 - len(prefix)
        if len(prefix + rest) <= 31:
            rows.append((prefix + rest, not first)); break
        rows.append((prefix + rest[:width], not first)); rest = rest[width:]
        first = False
    return rows


def unwrap(rows):
    out, cur = [], None
    for text, is_cont in rows:
        if is_cont:
            cur += text[len(text) - len(text.lstrip(" ")):] if text.strip() else ""
            # continuation prefix is spaces only; strip exactly the prefix length
        else:
            if cur is not None: out.append(cur)
            cur = text
    if cur is not None: out.append(cur)
    return out


def unwrap2(rows, cont_lens):
    pass


class Topic:
    def __init__(s, cfg):
        s.cfg = cfg
        s.code = Path(cfg["script"]).read_text(encoding="utf-8").split("\n")
        if s.code and s.code[-1] == "": s.code = s.code[:-1]
        fits = lambda txt: L.measure(txt, MONO_M, SC_FS) <= SC_MAXW
        s.rows, s.cont = [], []
        for ln in s.code:
            ln = ln.replace("\t", "    ")
            if fits(ln):
                s.rows.append(ln); s.cont.append(0); continue
            indent = len(ln) - len(ln.lstrip(" "))
            cl = min(indent + 4, 12)
            rest, first = ln, True
            while True:
                prefix = "" if first else " " * cl
                if fits(prefix + rest):
                    s.rows.append(prefix + rest); s.cont.append(0 if first else cl); break
                cut = len(rest)
                while cut > 1 and not fits(prefix + rest[:cut]): cut -= 1
                best = -1
                for i in range(min(cut, len(rest) - 1), 0, -1):
                    ch = rest[i - 1]
                    if ch == " " or (ch in ".,([=" and rest[i] != " "):
                        best = i; break
                if best > (indent + 2 if first else 2): cut = best
                s.rows.append(prefix + rest[:cut]); s.cont.append(0 if first else cl)
                rest = rest[cut:]; first = False
        for r in s.rows:
            assert fits(r), r
        rebuilt, cur = [], None
        for r, cl in zip(s.rows, s.cont):
            if cl: cur += r[cl:]
            else:
                if cur is not None: rebuilt.append(cur)
                cur = r
        rebuilt.append(cur)
        assert rebuilt == [l.replace("\t", "    ") for l in s.code], "wrap lost code"
        s.wrapped = len(s.rows) - len(s.code)
        s.n_lines = len(s.code)
        s.out = cfg["out"]
        assert 1 <= len(s.out) <= 5, s.out
        for o in s.out: assert len(o) <= 31, o
        s.toks = [tokenize(r) for r in s.rows]
        s.vis = (SC_BOTTOM - SC_TOP - SC_HEAD - 16) // SC_LH
        D = len(s.rows)
        scroll_t = max(0, D - s.vis) / SCROLL_LPS
        tA = 3.2
        tC = tA + HOLD0 + scroll_t + HOLD1
        tD = tC + 7.0
        tE = tD + 4.4
        s.TL = [("A_payoff", 0.0, tA), ("C_scroll", tA, tC), ("D_run", tC, tD), ("E_cta", tD, tE)]
        s.T_A, s.T_C, s.T_D, s.T_E = 0.0, tA, tC, tD
        s.DURATION = round(tE, 2)
        s.scroll_t = scroll_t

    # ------------------------------------------------------------- helpers
    def dev(s, c, pose, t, h_target, x_left, y_bottom, t0, flip=False):
        ref = host_d.draw_host(pose, t=0.0, scale=1.0, flip=flip); rb = ref.getbbox(); sc = h_target / (rb[3] - rb[1])
        pop = 0.88 + 0.12 * ease(seg(t, t0, t0 + 0.28)) + 0.03 * math.sin(max(0, t - t0) * 9) * math.exp(-(t - t0) * 5) * (t >= t0)
        im = host_d.draw_host(pose, t=t, scale=sc * pop, flip=flip); bb = im.getbbox(); im = im.crop(bb)
        x, y = int(x_left), int(y_bottom - im.height)
        c.img.alpha_composite(im, (x, y))
        box = (x, y, x + im.width, y + im.height); c.rec("mascot", "dev", box, 1.0)
        return box

    def bubble(s, c, x0, x1, ytop, spans, id, size=52, max_lines=3):
        pad = 26
        sp = [L.Span(t_, col) for t_, col in spans]
        b = L.fit_block(sp, SANS_XB, size, x1 - x0 - 2 * pad, max_lines=max_lines)
        box = (x0, ytop, x1, ytop + b.height + 2 * pad - 6)
        d = ImageDraw.Draw(c.img)
        d.rounded_rectangle(box, radius=26, fill=SLATE_MID, outline=CYAN, width=3)
        ty = (box[1] + box[3]) // 2; d.polygon([(x0 - 22, ty), (x0 + 2, ty - 18), (x0 + 2, ty + 18)], fill=SLATE_MID, outline=CYAN)
        d.line([(x0 + 2, ty - 16), (x0 + 2, ty + 16)], fill=SLATE_MID, width=4)
        c.rec("card", id, box, 1.0)
        c.block(spans, SANS_XB, size, ytop + pad - 3, id + "_t", max_w=x1 - x0 - 2 * pad, max_lines=max_lines, x=x0 + pad, parent=id)
        return box[3]

    def chips(s, c, scroll=False):
        c.chip(TZ[0], 284, s.cfg["chip"], MONO_BOLD, 48, CYAN_LT, CYAN, "tag")
        lab = s.cfg["level"].upper()
        w = L.measure(lab, MONO_BOLD, 48)
        x = TZ[2] - w - 16
        if scroll:
            c.chip(x, SC_BOTTOM + 12, lab, MONO_BOLD, 48, AMBER_LT, AMBER, "level", pad=(16, 8))
        else:
            c.chip(x, LEVEL_Y, lab, MONO_BOLD, 48, AMBER_LT, AMBER, "level", pad=(16, 8))

    def hook(s, c, t, t0, spans, y=374):
        al = ease(seg(t, t0, t0 + 0.18)); c.block(spans, SANS_XB, 92, y, "hook", max_lines=1, alpha=max(al, 0.03))

    def caption(s, c, txt, col):
        c.fct(510, 1414, txt, SANS_SB, 52, col, "cap", kind="caption", group="band")

    def terminal(s, c, top, cmd_shown, n_out, hl=None):
        out = s.out
        lines = [cmd_shown] + [out[i] if i < n_out else "" for i in range(len(out))]
        toks = []
        toks.append([("$ ", EMERALD_LT), (cmd_shown[2:], DEF_TXT)] if cmd_shown else [])
        for i in range(len(out)):
            toks.append(s.cfg["tok_out"](out[i], i) if i < n_out else [])
        return c.code_card(lines, top, hl=hl, hl_col=s.cfg.get("hl_col", EMERALD), id="term", tokens=toks, outline=CYAN)

    def scroll_card(s, c, offset):
        x0, x1 = SC_X0, SC_X1
        box = (x0, SC_TOP, x1, SC_BOTTOM)
        d = ImageDraw.Draw(c.img)
        d.rounded_rectangle(box, radius=22, fill=CODE_BG, outline=CYAN, width=3)
        for i, col in enumerate([(0xFF, 0x5F, 0x57), (0xFE, 0xBC, 0x2E), (0x28, 0xC8, 0x40)]):
            bx, by = x0 + 26 + i * 26, SC_TOP + 22
            d.ellipse([bx, by, bx + 16, by + 16], fill=col)
        d.line([(x0 + 3, SC_TOP + SC_HEAD), (x1 - 3, SC_TOP + SC_HEAD)], fill=SLATE_MID, width=2)
        c.rec("card", "code", box, 1.0)
        first_row = int(offset) + 1
        lab = f"{min(len(s.rows), first_row + s.vis - 1)}/{len(s.rows)}"
        w = L.measure(lab, MONO_M, 44)
        c.text(TZ[2] - w, SC_TOP + 46, lab, MONO_M, 44, GREY, "prog", parent="code", role="code")
        area_top = SC_TOP + SC_HEAD + 8
        area_bot = area_top + s.vis * SC_LH
        lay = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        k0 = int(math.floor(offset)); frac = offset - k0
        recs = []
        for k in range(k0, min(len(s.rows), k0 + s.vis + 2)):
            ytop = area_top + (k - k0 - frac) * SC_LH
            yb = ytop + SC_LH - 14
            x = SC_TEXT_X; ink = None
            for txt, col in s.toks[k]:
                bb = L.draw_text(lay, x, yb, txt, MONO_M, SC_FS, col); x += L.measure(txt, MONO_M, SC_FS)
                if bb: ink = bb if ink is None else (min(ink[0], bb[0]), min(ink[1], bb[1]), max(ink[2], bb[2]), max(ink[3], bb[3]))
            if ink:
                vis_top, vis_bot = max(ink[1], area_top), min(ink[3], area_bot)
                if vis_bot - vis_top > 6:
                    recs.append((k, (ink[0], vis_top, ink[2], vis_bot)))
        mask = Image.new("L", (1080, 1920), 0)
        ImageDraw.Draw(mask).rectangle((x0 + 3, area_top, x1 - 3, area_bot - 1), fill=255)
        np = __import__("numpy")
        a = lay.getchannel("A"); a = Image.fromarray(np.minimum(np.asarray(a), np.asarray(mask)).astype("uint8"))
        lay.putalpha(a)
        c.img.alpha_composite(lay)
        for k, bb in recs:
            c.rec("text", f"code.r{k+1}", bb, 1.0, parent="code", fs=SC_FS, role="code")
        D = len(s.rows)
        if D > s.vis:
            tr_top, tr_bot = area_top + 4, area_bot - 6
            th = max(40, (tr_bot - tr_top) * s.vis / D)
            ty = tr_top + (tr_bot - tr_top - th) * (offset / (D - s.vis))
            d.rounded_rectangle((x1 - 16, ty, x1 - 9, ty + th), radius=3, fill=SLATE_MID)

    # ------------------------------------------------------------- frame
    def frame(s, t):
        cfg = s.cfg
        c = Canvas(t); s.chips(c, scroll=(s.T_C <= t < s.T_D))
        if t < s.T_C:                                        # A payoff
            s.hook(c, t, 0.0, cfg["a_hook"])
            n = min(len(s.out), int(t / 0.2))
            s.terminal(c, 506, cfg["cmd"], n, hl=cfg.get("hl_out") if n >= len(s.out) and t > 1.6 else None)
            bx = s.dev(c, "shock", t, 420, 96, 1344, 0.2)
            s.caption(c, cfg["a_cap"], AMBER_LT)
            if t > 0.9: s.bubble(c, bx[2] + 40, 940, 1010, cfg["a_bub"], "bub")
        elif t < s.T_D:                                      # C full code scroll
            dt = t - s.T_C
            s.hook(c, t, s.T_C, [(f"Full code: {s.n_lines} lines \U0001F447", WHITE)])
            D = len(s.rows)
            prog = seg(dt, HOLD0, HOLD0 + s.scroll_t) if s.scroll_t > 0 else 0
            s.scroll_card(c, prog * max(0, D - s.vis))
            s.caption(c, cfg["keyword"], CYAN_LT)
        elif t < s.T_E:                                      # D real run
            dt = t - s.T_D
            s.hook(c, t, s.T_D, cfg["d_hook"])
            cmd = cfg["cmd"]
            nchar = int(len(cmd) * seg(dt, 0.2, 1.3)); shown = cmd[:nchar] if nchar > 2 else ("$ " if dt > 0.1 else "")
            n = 0 if dt < 1.55 else min(len(s.out), int((dt - 1.55) / 0.36) + 1)
            s.terminal(c, 506, shown, n, hl=cfg.get("hl_out") if dt > 3.6 else None)
            cfg.get("extra", lambda c, t: None)(c, t) if dt > 1.55 + 0.36 * len(s.out) else None
            bx = s.dev(c, "point", t, 420, 96, 1344, s.T_D + 0.1)
            s.caption(c, cfg["d_cap"], GREY)
            if dt > 3.6: s.bubble(c, bx[2] + 30, 940, 1020, cfg["d_bub"], "bub", size=52)
        else:                                                # E CTA
            dt = t - s.T_E
            s.hook(c, t, s.T_E, [("Comment CODE \U0001F4AC", WHITE)], y=356)
            c.fct(510, 520, "for the full script", SANS_SB, 54, CYAN_LT, "sub")
            box = (64, 546, 956, 822); c.pill_rect(box, CODE_BG, CODE_BORDER, radius=18); c.rec("card", "next", box, 1.0)
            c.fct(510, 616, "Save this \U0001F4CC", SANS_XB, 56, WHITE, "n0", parent="next", max_w=780)
            c.fct(510, 682, cfg["teaser"], SANS_XB, 52, AMBER_LT, "n1", parent="next", max_w=780)
            c.fct(510, 744, cfg["next_tool"], SANS_SB, 50, WHITE, "n2", parent="next", max_w=780)
            c.fct(510, 804, "@codeinreallife_", SANS_SB, 48, GREY, "n3", parent="next", max_w=780)
            bx = s.dev(c, "chill", t, 490, 96, 1344, s.T_E + 0.1)
            s.caption(c, "Follow for more tiny tools", EMERALD_LT)
            if dt > 0.5: s.bubble(c, bx[2] + 50, 940, 940, cfg["e_bub"], "bub", size=52)
        return c

    def sfx_events(s):
        ev = [(0.12, "chime"), (0.0, "whoosh"), (s.T_C, "whoosh"), (s.T_C + 0.3, "push"), (s.T_D, "whoosh"),
              (s.T_D + 0.3, "tick"), (s.T_E, "whoosh"), (s.T_E + 0.4, "chime")]
        t = s.T_C + HOLD0
        while t < s.T_C + HOLD0 + s.scroll_t:
            ev.append((t, "tick")); t += 0.5
        cs = s.T_D + 0.2
        ev += [(cs + 0.04 * i, "tick") for i in range(len(s.cfg["cmd"]) // 2)]
        for i in range(len(s.out)): ev.append((s.T_D + 1.55 + 0.36 * i, "pop"))
        ev.append((s.T_D + 3.6, "chime"))
        return sorted(ev)
