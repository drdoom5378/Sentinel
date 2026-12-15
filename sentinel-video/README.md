---
base_model: Wan-AI/Wan2.1-T2V-1.3B-Diffusers
library_name: diffusers
license: apache-2.0
tags:
  - lora
  - text-to-video
  - wan
  - sentinel
---

# Sentinel-Video

**Sentinel by Vijay Kumar Reddy**

Sentinel-Video is a LoRA adapter for **Wan-AI/Wan2.1-T2V-1.3B-Diffusers** (Apache-2.0). It turns a text prompt into a short vertical clip and can follow style instructions such as cartoon coding-reel, cinematic, anime, code-tutorial and 3D character styles. Characters are synthetic or generic only; it is not trained to clone real people's faces.

## Training data

| Source | Licence | Use |
|---|---|---|
| codeinreallife_ Dev Tools Reels (the author's own videos) | author's own work | 29 vertical clips, captioned "devreel style" |
| finetrainers/OpenVid-1k-split (OpenVid-1M subset) | CC-BY-4.0 | 220 short clips with aesthetic score >= 5.3 and no people mentioned, center-cropped to 9:16 |

Clips are 480x832, 16 fps, about 3 s. No other creators' Instagram Reels were used.

## Usage

```python
import torch
from diffusers import AutoencoderKLWan, WanPipeline
from diffusers.utils import export_to_video
base = "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"
vae = AutoencoderKLWan.from_pretrained(base, subfolder="vae", torch_dtype=torch.float32)
pipe = WanPipeline.from_pretrained(base, vae=vae, torch_dtype=torch.float16).to("cuda")
pipe.load_lora_weights("DRDOOM5378/Sentinel-Video", subfolder="lora")
frames = pipe(prompt="devreel style, cartoon developer typing on a laptop", height=832, width=480, num_frames=33).frames[0]
export_to_video(frames, "sentinel.mp4", fps=16)
```

## Demo

sentinel_video_demo.ipynb opens a Gradio page on a free Colab or Kaggle GPU: type a prompt, pick a style, generate a clip.

## Status

Training status and sample clips are added here as runs finish.

---
Copyright 2026 Vijay Kumar Reddy. Released under Apache-2.0.

## Long videos (15 s, 60 s, 5 min, custom)

`long_video.py` and the demo notebook `sentinel_video_demo.ipynb` add a long mode:

1. The prompt is split into a scene-by-scene shot list, one shot per segment of 81 frames (about 5 s at 16 fps).
2. The first segment is generated with Wan2.1-T2V-1.3B (plus the Sentinel-Video LoRA when it exists).
3. Each later segment continues from the previous segment's last 8 frames with Wan2.1-VACE-1.3B-diffusers, using the first frame of the video as a fixed character/style reference to limit drift.
4. Every finished segment is saved to `renders/<job>/` in this repo when an HF token is available, so a 5+ minute render can resume in a later Kaggle or Colab session.
5. ffmpeg joins the segments, drops the repeated overlap frames, adds short crossfades, keeps 9:16 (480x832) and can burn in an optional text overlay.

Training data for continuation: 26 longer continuous clips (10 s windows from the author's own reels) and 19 continuation pairs (clip N, then clip N+1) are stored in the private dataset DRDOOM5378/sentinel-video-data under `long/`.

### Render time estimate (not measured)

No long render has been run on a GPU yet. A rough estimate, assuming a free T4 or P100 needs roughly 2 to 5 minutes per 5 s segment at 30 steps and 480x832 (a P100 is usually somewhat faster than a T4 for this), is about 25 to 60 minutes of GPU time per minute of video. That puts 60 s at roughly 25 to 60 minutes and 5 min at roughly 2 to 5 hours, which is longer than one free session, so long renders rely on the saved segments to resume. Real timings will replace this estimate after the first GPU run.

Copyright 2026 Vijay Kumar Reddy. Apache-2.0.
