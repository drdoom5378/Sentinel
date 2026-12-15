"""Bold-ink cartoon 'Dev' sprite host (option D, approved by Satya 2026-12-09).

Drop-in replacement for doodle.draw_host() and render.py's host(pose, t, scale, flip).
Sprites: transparent PNGs next to this file (chill, shock, point, typing, sweat, crossed, facepalm).
Returns an RGBA image sized like the old host canvas (700x1040 * scale), figure bottom-aligned,
so existing paste(..., anchor="s") calls place it the same way.
"""
import os, math
from functools import lru_cache
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
CW, CH = 700, 1040          # old draw_host canvas
FIG_H = 0.64                # figure height as fraction of canvas (old stick figure ~0.65)
FOOT_PAD = 0.05             # lift feet above the caption tape
POSE_MAP = {
    "chill": "chill", "happy": "chill", "wave": "chill", "tired": "chill", "neutral": "chill", "idle": "chill",
    "shock": "shock", "spill": "shock", "panic": "shock", "surprised": "shock",
    "point": "point", "reach": "point", "explain": "point",
    "typing": "typing", "type": "typing", "laptop": "typing",
    "sweat": "sweat", "nervous": "sweat", "worried": "sweat",
    "crossed": "crossed", "arms": "crossed", "skeptical": "crossed",
    "facepalm": "facepalm", "sigh": "facepalm",
}
HEIGHT_K = {"typing": 0.78}  # seated pose is shorter

def pose_name(pose):
    return POSE_MAP.get(str(pose or "chill").lower(), "chill")

@lru_cache(maxsize=None)
def _sprite(name):
    im = Image.open(os.path.join(HERE, name + ".png")).convert("RGBA")
    return im.crop(im.getbbox())

@lru_cache(maxsize=256)
def _base(name, scale, flip):
    sp = _sprite(name)
    h = int(CH * FIG_H * HEIGHT_K.get(name, 1.0) * scale)
    w = max(1, int(sp.width * h / sp.height))
    sp = sp.resize((w, max(1, h)), Image.Resampling.LANCZOS)
    return sp.transpose(Image.Transpose.FLIP_LEFT_RIGHT) if flip else sp

def draw_host(pose="chill", expr=None, scale=1.0, t=0.0, seed=1, blink=False, flip=False, talking=True, **_):
    name = pose_name(pose)
    sp = _base(name, round(scale, 3), bool(flip))
    # subtle motion: talk breathing (y-scale), tiny sway, shock pulse
    sy = 1.0 + (0.012 * math.sin(t * 13.0) if talking else 0.006 * math.sin(t * 2.0))
    sx = 1.0
    if name == "shock":
        p = 1.0 + 0.035 * abs(math.sin(t * 7.0)); sx *= p; sy *= p
    if sx != 1.0 or sy != 1.0:
        sp = sp.resize((max(1, int(sp.width * sx)), max(1, int(sp.height * sy))), Image.Resampling.BILINEAR)
    rot = 1.2 * math.sin(t * 1.7 + seed)
    sp = sp.rotate(rot, resample=Image.Resampling.BICUBIC, expand=True, center=(sp.width / 2, sp.height))
    pad = int(CH * FOOT_PAD * scale)
    cw = max(int(CW * scale), sp.width); ch = max(int(CH * scale), sp.height + pad)
    img = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    img.alpha_composite(sp, ((cw - sp.width) // 2, ch - pad - sp.height))
    return img

def host(pose, tq, scale=0.62, flip=False):
    """Same signature as render.py's host()."""
    return draw_host(pose=pose, t=tq, scale=scale, seed=3, flip=flip)

def install(doodle_module):
    """Point doodle.draw_host at the sprite host. Set DEV_STYLE=old to keep the stick figure."""
    if os.environ.get("DEV_STYLE", "").lower() == "old":
        return False
    doodle_module.draw_host_old = getattr(doodle_module, "draw_host", None)
    doodle_module.draw_host = draw_host
    return True
