"""Sentinel-Video long mode: arbitrary-length video (15 s, 60 s, 5 min, custom) by chaining segments.

Sentinel by Vijay Kumar Reddy. Apache-2.0.

Flow:
  1. Turn the prompt into a scene-by-scene shot list (one shot per segment).
  2. Segment 0: Wan2.1-T2V-1.3B text-to-video (+ Sentinel-Video LoRA if present).
  3. Later segments: continue from the previous segment's last frames with Wan2.1-VACE-1.3B
     (video extension via a control video whose tail is masked), keeping a fixed style/character
     reference (the first frame of segment 0) to limit drift.
  4. Save every finished segment to HF (DRDOOM5378/Sentinel-Video, renders/<job>/) so a long render
     resumes across Kaggle/Colab sessions.
  5. Stitch with ffmpeg: 9:16 output, crossfades, optional text overlay.
"""
import hashlib, json, math, os, re, subprocess

FPS = 16
SEG_FRAMES = 81          # Wan generates 4k+1 frames; 81 frames = ~5 s at 16 fps
OVERLAP = 8              # frames of the previous segment used to condition the next one
W, H = 480, 832          # 9:16
REPO = "DRDOOM5378/Sentinel-Video"


def duration_seconds(choice, custom=None):
    table = {"15 s": 15, "60 s": 60, "5 min": 300}
    if choice == "custom":
        secs = float(custom or 0)
        if secs < 1:
            raise ValueError("custom duration must be at least 1 second")
        return secs
    return float(table[choice])


def shot_list(prompt, seconds, style_prefix="", seg_frames=SEG_FRAMES, overlap=OVERLAP, fps=FPS):
    """Split the prompt into shots. Sentences become scenes; scenes are spread over the segments."""
    seg_len = seg_frames / fps
    step = (seg_frames - overlap) / fps
    n = 1 if seconds <= seg_len else 1 + math.ceil((seconds - seg_len) / step)
    scenes = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", prompt) if s.strip()] or [prompt.strip()]
    shots = []
    for i in range(n):
        scene = scenes[min(len(scenes) - 1, i * len(scenes) // n)]
        shots.append({
            "index": i,
            "start_s": round(0 if i == 0 else seg_len + (i - 1) * step, 2),
            "prompt": (style_prefix + scene + ", consistent character and style, smooth continuous motion").strip(),
            "mode": "t2v" if i == 0 else "continue",
        })
    return shots


def job_id(prompt, seconds, style, seed):
    return hashlib.sha1(f"{prompt}|{seconds}|{style}|{seed}".encode()).hexdigest()[:12]


# ------------------------------------------------------------ HF segment store
class SegmentStore:
    """Stores finished segments locally and, if a token is available, on the HF repo."""
    def __init__(self, job, local_dir, token=None, repo=REPO):
        self.job, self.dir, self.token, self.repo = job, local_dir, token, repo
        os.makedirs(local_dir, exist_ok=True)

    def path(self, i):
        return os.path.join(self.dir, f"seg_{i:04d}.mp4")

    def fetch(self, i):
        p = self.path(i)
        if os.path.exists(p):
            return p
        if self.token:
            try:
                from huggingface_hub import hf_hub_download
                got = hf_hub_download(self.repo, f"renders/{self.job}/seg_{i:04d}.mp4", token=self.token, local_dir=self.dir)
                os.replace(got, p)
                return p
            except Exception:
                return None
        return None

    def save(self, i, src):
        p = self.path(i)
        if os.path.abspath(src) != os.path.abspath(p):
            subprocess.run(["cp", src, p], check=True)
        if self.token:
            from huggingface_hub import HfApi
            HfApi(token=self.token).upload_file(path_or_fileobj=p, path_in_repo=f"renders/{self.job}/seg_{i:04d}.mp4",
                                                repo_id=self.repo, commit_message=f"render {self.job} segment {i}")
        return p


# ------------------------------------------------------------ ffmpeg helpers
def read_frames(path):
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, H, W, 3)


def write_frames(frames, path, fps=FPS):
    import numpy as np
    arr = np.asarray(frames, dtype=np.uint8)
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                          "-r", str(fps), "-i", "-", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", path],
                         stdin=subprocess.PIPE)
    p.communicate(arr.tobytes())
    if p.returncode:
        raise RuntimeError("ffmpeg encode failed")
    return path


def probe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def stitch(segments, out, seconds=None, crossfade=0.4, overlay=None, overlap=OVERLAP, fps=FPS):
    """Join segments, dropping the repeated overlap frames of continuation segments, with crossfades."""
    import numpy as np
    clips = []
    for k, s in enumerate(segments):
        fr = read_frames(s)
        clips.append(fr[overlap:] if k > 0 and len(fr) > overlap else fr)
    xf = max(1, int(round(crossfade * fps)))
    result = list(clips[0])
    for nxt in clips[1:]:
        n = min(xf, len(result), len(nxt))
        blended = []
        for j in range(n):
            a = (j + 1) / (n + 1)
            blended.append(((1 - a) * result[-n + j].astype(np.float32) + a * nxt[j].astype(np.float32)).astype(np.uint8))
        result = result[:-n] + blended + list(nxt[n:])
    if seconds:
        result = result[: int(round(seconds * fps))]
    tmp = out + ".tmp.mp4"
    write_frames(result, tmp, fps)
    if overlay:
        text = overlay.replace("\\", "").replace("'", "").replace(":", "\\:").replace("%", "")
        vf = (f"drawtext=text='{text}':fontcolor=white:fontsize=44:borderw=3:bordercolor=black:"
              f"x=(w-text_w)/2:y=h*0.18")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", tmp, "-vf", vf, "-c:v", "libx264", "-crf", "18",
                        "-pix_fmt", "yuv420p", out], check=True)
        os.remove(tmp)
    else:
        os.replace(tmp, out)
    return out


# ------------------------------------------------------------ generation
class WanLongGenerator:
    """Loads Wan T2V for the first segment and Wan VACE 1.3B for continuations. Needs a GPU."""
    def __init__(self, lora_dir=None):
        import torch
        from diffusers import AutoencoderKLWan, WanPipeline
        self.torch = torch
        self.vae = AutoencoderKLWan.from_pretrained("Wan-AI/Wan2.1-T2V-1.3B-Diffusers", subfolder="vae", torch_dtype=torch.float32)
        self.t2v = WanPipeline.from_pretrained("Wan-AI/Wan2.1-T2V-1.3B-Diffusers", vae=self.vae, torch_dtype=torch.float16)
        self.lora = False
        try:
            self.t2v.load_lora_weights(lora_dir or REPO, subfolder=None if lora_dir else "lora")
            self.lora = True
        except Exception:
            pass
        self.t2v.enable_model_cpu_offload()
        self.vace = None
        self.reference = None

    def first(self, prompt, seed):
        g = self.torch.Generator("cpu").manual_seed(int(seed))
        frames = self.t2v(prompt=prompt, height=H, width=W, num_frames=SEG_FRAMES, guidance_scale=5.0,
                          num_inference_steps=30, generator=g).frames[0]
        self.reference = frames[0]
        return frames

    def _load_vace(self):
        if self.vace is None:
            from diffusers import WanVACEPipeline
            self.vace = WanVACEPipeline.from_pretrained("Wan-AI/Wan2.1-VACE-1.3B-diffusers", vae=self.vae, torch_dtype=self.torch.float16)
            self.vace.enable_model_cpu_offload()
        return self.vace

    def cont(self, prompt, prev_frames, seed):
        """Extend: the first OVERLAP frames are the previous segment's tail; the rest is masked for generation."""
        import numpy as np
        from PIL import Image
        pipe = self._load_vace()
        tail = [Image.fromarray(np.asarray(f)) for f in prev_frames[-OVERLAP:]]
        blank = Image.new("RGB", (W, H), (128, 128, 128))
        video = tail + [blank] * (SEG_FRAMES - OVERLAP)
        mask = [Image.new("L", (W, H), 0)] * OVERLAP + [Image.new("L", (W, H), 255)] * (SEG_FRAMES - OVERLAP)
        ref = self.reference
        if ref is not None and not isinstance(ref, Image.Image):
            ref = Image.fromarray((np.asarray(ref) * 255).astype(np.uint8) if np.asarray(ref).max() <= 1.0 else np.asarray(ref))
        g = self.torch.Generator("cpu").manual_seed(int(seed))
        out = pipe(prompt=prompt, video=video, mask=mask, reference_images=[ref] if ref is not None else None,
                   height=H, width=W, num_frames=SEG_FRAMES, guidance_scale=5.0, num_inference_steps=30, generator=g).frames[0]
        return out


def render(prompt, seconds, style_prefix="", seed=7, overlay=None, out="sentinel_long.mp4", work="/content/sentinel_render",
           token=None, generator=None, log=print):
    shots = shot_list(prompt, seconds, style_prefix)
    job = job_id(prompt, seconds, style_prefix, seed)
    store = SegmentStore(job, os.path.join(work, job), token)
    gen = generator
    done = []
    prev = None
    for shot in shots:
        i = shot["index"]
        p = store.fetch(i)
        if p:
            log(f"segment {i}: resumed from saved copy")
        else:
            if gen is None:
                gen = WanLongGenerator()
            if i == 0:
                frames = gen.first(shot["prompt"], seed)
            else:
                frames = gen.cont(shot["prompt"], prev, seed + i)
            tmp = os.path.join(store.dir, f"tmp_{i:04d}.mp4")
            from diffusers.utils import export_to_video
            export_to_video(frames, tmp, fps=FPS)
            p = store.save(i, tmp)
            os.remove(tmp)
            log(f"segment {i}: generated and saved")
        prev = list(read_frames(p))
        done.append(p)
    stitch(done, out, seconds=seconds, overlay=overlay)
    with open(os.path.join(store.dir, "shots.json"), "w") as f:
        json.dump({"prompt": prompt, "seconds": seconds, "shots": shots}, f, indent=1)
    return out, shots
