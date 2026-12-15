import json, os, re, shutil, subprocess, sys, tempfile, time
from pathlib import Path
import gradio as gr

ROOT = Path(__file__).resolve().parent
PIPE = ROOT / "pipeline"
PY_ = sys.executable
MAX_LINES = 400

SAMPLE_CODE = (ROOT / "sample_vault.py").read_text()

def _clean(s, n):
    s = (s or "").replace("\t", " ").strip()
    return s[:n]

def _fit_out(lines):
    out = []
    for ln in lines:
        ln = ln.rstrip()
        if not ln.strip():
            continue
        out.append(ln if len(ln) <= 31 else ln[:30] + "\u2026")
        if len(out) == 5:
            break
    return out or ["Done"]

def make_reel(code_text, code_file, tool_no, hook, output_text, command, level, keyword, bubble, next_tool, progress=gr.Progress()):
    code = code_text or ""
    if code_file:
        code = Path(code_file).read_text(encoding="utf-8", errors="replace")
    code = code.replace("\r\n", "\n").expandtabs(4).rstrip() + "\n"
    if not code.strip():
        raise gr.Error("Paste a Python script or upload a .py file.")
    n_lines = len([l for l in code.split("\n") if l.strip()])
    if len(code.split("\n")) > MAX_LINES:
        raise gr.Error(f"Script has more than {MAX_LINES} lines. Please shorten it.")
    hook = _clean(hook, 28) or "Tiny Python tool \U0001F440"
    tool_no = _clean(str(tool_no), 4) or "1"
    cmd = _clean(command, 31) or "$ python tool.py"
    if not cmd.startswith("$"):
        cmd = "$ " + cmd
    cmd = cmd[:31]
    outs = _fit_out((output_text or "").split("\n"))
    level = level if level in ("Beginner", "Beginner+", "Intermediate", "Advanced") else "Intermediate"
    keyword = _clean(keyword, 30) or "Python tool"
    bubble = _clean(bubble, 34) or "Save this for later"
    next_tool = _clean(next_tool, 30) or "More tiny tools"

    work = Path(tempfile.mkdtemp(prefix="reel_"))
    script = work / "tool.py"
    script.write_text(code, encoding="utf-8")
    cfg = dict(
        script=str(script), chip=f"PYTHON TOOL #{tool_no}", level=level,
        out=outs, cmd=cmd,
        a_hook=[(hook, None)], a_cap=f"Tool #{tool_no} \u00b7 demo run", a_bub=[(bubble, None)],
        keyword=keyword, d_hook=[("Run it. Boom \U0001F440", None)], d_cap="Demo run, real output",
        d_bub=[("Works on your laptop", None)], teaser="Next tool", next_tool=next_tool,
        e_bub=[("Send to a friend \U0001F605", None)],
    )
    spec = work / "spec.json"
    spec.write_text(json.dumps(cfg))
    progress(0.1, desc="Rendering frames")
    t0 = time.time()
    workers = max(1, min(2, os.cpu_count() or 1))
    r = subprocess.run([PY_, str(PIPE / "render_cli.py"), str(spec), str(work / "out"), "reel", str(workers)],
                       capture_output=True, text=True, timeout=1800)
    if r.returncode != 0:
        raise gr.Error("Render failed: " + (r.stderr or r.stdout)[-600:])
    info = json.loads(r.stdout.strip().split("\n")[-1])
    mp4 = info["mp4"]
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                     "stream=width,height", "-of", "csv=p=0", mp4]).decode().strip()
    summary = (f"Done in {time.time() - t0:.0f}s \u00b7 {info['duration']} s \u00b7 {probe.replace(',', 'x')} \u00b7 "
               f"{n_lines} code lines ({info['rows']} display rows)")
    return mp4, info["cover"], summary

def load_sample():
    return (SAMPLE_CODE, None, "15", "Passwords locked? \U0001F510",
            "bank\ncollege\ngmail\n3 entries (passwords hidden)", "$ python vault.py list",
            "Intermediate", "Password vault \u00b7 Python", "Encrypted with AES!", "EMI planner")

with gr.Blocks(title="codeinreallife Reel Maker", theme=gr.themes.Soft(primary_hue="cyan", neutral_hue="slate")) as demo:
    gr.Markdown("# \U0001F3AC codeinreallife Reel Maker\n"
                "Turn a Python script into a vertical **1080x1920** 'Tiny Tools with Dev' Reel: payoff first, the full code "
                "scrolling in a big code panel, the real run, and a Comment CODE end card. Sound effects only. "
                "Long scripts are supported: the code section simply scrolls longer.")
    with gr.Row():
        with gr.Column(scale=5):
            code_text = gr.Code(label="Python script", language="python", lines=22, value=SAMPLE_CODE)
            code_file = gr.File(label="Or upload a .py file (overrides the box above)", file_types=[".py", ".txt"], type="filepath")
            with gr.Row():
                tool_no = gr.Textbox(label="Tool number", value="15", max_lines=1)
                level = gr.Dropdown(["Beginner", "Beginner+", "Intermediate", "Advanced"], value="Intermediate", label="Level")
            hook = gr.Textbox(label="Hook (top text, emoji ok, max ~28 chars)", value="Passwords locked? \U0001F510")
            output_text = gr.Textbox(label="Program output shown on screen (1-5 lines, max 31 chars each)", lines=4,
                                     value="bank\ncollege\ngmail\n3 entries (passwords hidden)")
            with gr.Row():
                command = gr.Textbox(label="Command shown in terminal", value="$ python vault.py list")
                keyword = gr.Textbox(label="Keyword caption", value="Password vault \u00b7 Python")
            with gr.Row():
                bubble = gr.Textbox(label="Dev's speech bubble", value="Encrypted with AES!")
                next_tool = gr.Textbox(label="Next tool (end card)", value="EMI planner")
            with gr.Row():
                btn = gr.Button("Make Reel", variant="primary")
                sample = gr.Button("Load #15 sample")
        with gr.Column(scale=4):
            video = gr.Video(label="Reel (1080x1920)")
            cover = gr.Image(label="Cover frame", type="filepath")
            status = gr.Textbox(label="Status", interactive=False)
    gr.Markdown("Tips: keep hooks short; output lines longer than 31 characters are shortened. Rendering on free CPU takes "
                "roughly 1-3 minutes for a 30 s Reel and longer for long scripts. Nothing is posted anywhere.")
    inputs = [code_text, code_file, tool_no, hook, output_text, command, level, keyword, bubble, next_tool]
    btn.click(make_reel, inputs, [video, cover, status])
    sample.click(load_sample, None, inputs)

if __name__ == "__main__":
    demo.queue(default_concurrency_limit=1).launch()
