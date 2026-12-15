#!/usr/bin/env python3
"""Render a Dev-style 1080x1920 Reel from a topic pickle-free JSON spec. Usage: render_cli.py spec.json out_dir name [workers]"""
import sys, os, json, subprocess, shutil, wave, time, importlib.util
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE / "dev_d"))
from darkfmt import *  # noqa
from engine import Topic

_T = None; _A = None
def _init(spec, anim):
    global _T, _A
    cfg = json.load(open(spec))
    cfg["tok_out"] = lambda line, i: [(line, DEF_TXT)]
    _T = Topic(cfg); _A = Path(anim)
def _work(fi):
    c = _T["frame"](fi / FPS) if isinstance(_T, dict) else _T.frame(fi / FPS)
    c.done().save(_A / f"f_{fi:05d}.png", compress_level=1)
    return fi

def main():
    spec, out, name = sys.argv[1], Path(sys.argv[2]), sys.argv[3]
    workers = int(sys.argv[4]) if len(sys.argv) > 4 else max(1, min(4, os.cpu_count() or 2))
    cfg = json.load(open(spec)); cfg["tok_out"] = lambda line, i: [(line, DEF_TXT)]
    T = Topic(cfg)
    out.mkdir(parents=True, exist_ok=True)
    anim = out / "_frames"; shutil.rmtree(anim, ignore_errors=True); anim.mkdir()
    N = int(round(T.DURATION * FPS)); t0 = time.time()
    with ProcessPoolExecutor(workers, initializer=_init, initargs=(spec, str(anim))) as ex:
        for _ in ex.map(_work, range(N), chunksize=8): pass
    stereo, SR = sfx_track(T.DURATION, T.sfx_events())
    wav = out / "sfx.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(stereo.tobytes())
    mp4 = out / f"{name}.mp4"
    subprocess.check_call(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(anim / "f_%05d.png"), "-i", str(wav),
        "-vf", "setsar=1", "-c:v", "libx264", "-profile:v", "high", "-pix_fmt", "yuv420p", "-crf", "19", "-preset", "veryfast",
        "-r", str(FPS), "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-shortest", "-movflags", "+faststart", "-map_metadata", "-1", str(mp4)])
    cover = out / f"{name}_cover.jpg"
    from PIL import Image
    Image.open(anim / f"f_{int(round(2.6 * FPS)):05d}.png").convert("RGB").save(cover, quality=93)
    shutil.rmtree(anim, ignore_errors=True); wav.unlink(missing_ok=True)
    print(json.dumps(dict(mp4=str(mp4), cover=str(cover), duration=T.DURATION, lines=T.n_lines, rows=len(T.rows), render_s=round(time.time() - t0, 1))))
main()
