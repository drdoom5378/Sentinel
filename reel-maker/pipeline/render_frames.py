"""Browser/pyodide-safe renderer: draws every frame as PNG + the SFX wav. Encoding to MP4 is done by ffmpeg (wasm in the browser)."""
import sys, json, wave, shutil
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "dev_d"))
from darkfmt import *  # noqa
from engine import Topic

def prepare(cfg_json):
    cfg = json.loads(cfg_json)
    cfg["tok_out"] = lambda line, i: [(line, DEF_TXT)]
    global T
    T = Topic(cfg)
    return json.dumps(dict(frames=int(round(T.DURATION * FPS)), fps=FPS, duration=T.DURATION, lines=T.n_lines, rows=len(T.rows)))

def render_frame(fi, out_dir):
    T.frame(fi / FPS).done().save(Path(out_dir) / f"f_{fi:05d}.png", compress_level=1)

def write_audio(path):
    stereo, SR = sfx_track(T.DURATION, T.sfx_events())
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(stereo.tobytes())

def cover_index():
    return int(round(2.6 * FPS))
