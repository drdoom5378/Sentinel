"""Sentinel Builder: plan -> write files -> test/lint in a sandbox -> fix, up to N rounds.

Sentinel by Vijay Kumar Reddy. Apache-2.0.

Backends:
  --backend transformers   local model: Qwen/Qwen2.5-Coder-7B-Instruct + DRDOOM5378/Sentinel-Coder adapter
                           (falls back to the base model until the adapter exists)
  --backend openai         any OpenAI-compatible endpoint (vLLM, llama.cpp, TGI) via --base-url
  --backend mock           scripted replies for testing the loop without a GPU
"""
import argparse, json, os, re, shutil, subprocess, sys, urllib.request

BASE = "Qwen/Qwen2.5-Coder-7B-Instruct"
ADAPTER = "DRDOOM5378/Sentinel-Coder"
SYS = ("You are Sentinel, an expert backend engineer. You build complete, runnable Python backends "
       "(FastAPI, SQLAlchemy/SQLite, JWT auth, pytest tests) with clean structure.")

# ---------------------------------------------------------------- backends
class MockBackend:
    """Deterministic scripted model used to test the agent loop."""
    def __init__(self, script):
        self.script = list(script)
        self.calls = []

    def chat(self, system, user, max_new_tokens=2048):
        self.calls.append(user)
        if not self.script:
            raise RuntimeError("mock script exhausted")
        return self.script.pop(0)

class OpenAIBackend:
    def __init__(self, base_url, model, api_key=None):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.key = api_key or os.environ.get("OPENAI_API_KEY", "none")

    def chat(self, system, user, max_new_tokens=2048):
        body = json.dumps({"model": self.model, "temperature": 0.2, "max_tokens": max_new_tokens,
                           "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}).encode()
        req = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.load(r)["choices"][0]["message"]["content"]

class TransformersBackend:
    def __init__(self, base=BASE, adapter=ADAPTER, load_4bit=True):
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(base)
        kw = {"device_map": "auto"}
        if load_4bit and torch.cuda.is_available():
            from transformers import BitsAndBytesConfig
            kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                           bnb_4bit_compute_dtype=torch.float16, bnb_4bit_use_double_quant=True)
        model = AutoModelForCausalLM.from_pretrained(base, **kw)
        self.adapter_loaded = False
        if adapter:
            try:
                from huggingface_hub import HfApi
                files = [s.rfilename for s in HfApi().model_info(adapter).siblings]
                if any(f.endswith("adapter_config.json") for f in files):
                    from peft import PeftModel
                    sub = "adapter" if "adapter/adapter_config.json" in files else None
                    model = PeftModel.from_pretrained(model, adapter, subfolder=sub) if sub else PeftModel.from_pretrained(model, adapter)
                    self.adapter_loaded = True
            except Exception as e:
                print("adapter not loaded, using base model:", type(e).__name__)
        print("Sentinel-Coder adapter loaded:" , self.adapter_loaded)
        self.model = model.eval()

    def chat(self, system, user, max_new_tokens=2048):
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        prompt = self.tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        ids = self.tok(prompt, return_tensors="pt").to(self.model.device)
        with self.torch.no_grad():
            out = self.model.generate(**ids, max_new_tokens=max_new_tokens, do_sample=False, pad_token_id=self.tok.eos_token_id)
        return self.tok.decode(out[0][ids["input_ids"].shape[1]:], skip_special_tokens=True)

# ---------------------------------------------------------------- parsing
FENCE = chr(96) * 3

def code_blocks(text):
    return re.findall(FENCE + r"[\w+-]*\n(.*?)" + FENCE, text, re.S)

def parse_plan(text):
    """Plan is a JSON object {"files": [{"path": ..., "purpose": ...}]} (optionally in a code block)."""
    cands = code_blocks(text) + [text]
    for c in cands:
        m = re.search(r"\{.*\}", c, re.S)
        if not m:
            continue
        try:
            obj = json.loads(m.group(0))
        except json.JSONDecodeError:
            continue
        files = obj.get("files") if isinstance(obj, dict) else obj
        out = []
        for f in files or []:
            p = f["path"] if isinstance(f, dict) else str(f)
            p = p.strip().lstrip("/")
            if p and ".." not in p.split("/"):
                out.append({"path": p, "purpose": f.get("purpose", "") if isinstance(f, dict) else ""})
        if out:
            return out
    raise ValueError("could not parse a file plan")

def parse_file(text):
    blocks = code_blocks(text)
    return (blocks[-1] if blocks else text).rstrip() + "\n"

# ---------------------------------------------------------------- sandbox
def run_checks(project, timeout=120):
    """Run byte-compile, optional lint (ruff/pyflakes if installed) and pytest inside the project folder."""
    results = []
    def run(cmd):
        try:
            p = subprocess.run(cmd, cwd=project, capture_output=True, text=True, timeout=timeout,
                               env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONPATH": project})
            return p.returncode, (p.stdout + p.stderr)[-6000:]
        except subprocess.TimeoutExpired:
            return 124, "timeout"
    rc, out = run([sys.executable, "-m", "compileall", "-q", "."])
    results.append(("compile", rc, out))
    lint = shutil.which("ruff")
    if lint:
        rc, out = run([lint, "check", "--select", "E9,F63,F7,F82", "."])
        results.append(("lint", rc, out))
    try:
        import pytest  # noqa: F401
        have_pytest = True
    except ImportError:
        have_pytest = False
    if not have_pytest:
        results.append(("pytest", 1, "pytest is not installed in this environment"))
    elif os.path.isdir(os.path.join(project, "tests")) or any(f.startswith("test_") for f in os.listdir(project)):
        rc, out = run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"])
        results.append(("pytest", rc, out))
    else:
        results.append(("pytest", 1, "no tests found: add tests/ with pytest tests"))
    ok = all(rc == 0 for _, rc, _ in results)
    report = "\n".join(f"[{name}] exit {rc}\n{out.strip()}" for name, rc, out in results)
    return ok, report

def failing_files(report, paths):
    hits = []
    for p in paths:
        base = os.path.basename(p)
        # generic names such as __init__.py appear in unrelated tracebacks; require the full path for them
        if p in report or (base not in ("__init__.py", "conftest.py") and base in report):
            hits.append(p)
    return hits or [p for p in paths if p.endswith(".py")]

# ---------------------------------------------------------------- agent loop
def build(spec, out_dir, backend, rounds=4, log=print):
    os.makedirs(out_dir, exist_ok=True)
    history = []
    plan_prompt = (f"Plan the file tree for this backend project:\n\n{spec}\n\n"
                   "Reply with JSON only: {\"files\": [{\"path\": \"app/main.py\", \"purpose\": \"...\"}, ...]}. "
                   "Include requirements.txt, the app package, and tests/.")
    plan_text = backend.chat(SYS, plan_prompt)
    try:
        plan = parse_plan(plan_text)
    except ValueError:
        plan_text = backend.chat(SYS, plan_prompt + "\nYour last reply was not valid JSON. Reply with JSON only.")
        plan = parse_plan(plan_text)
    paths = [f["path"] for f in plan]
    log("plan:", ", ".join(paths))
    tree = "\n".join(f"- {f['path']}: {f['purpose']}" for f in plan)

    for f in plan:
        existing = read_project(out_dir)
        prompt = (f"Project spec:\n{spec}\n\nPlanned files:\n{tree}\n\nFiles written so far:\n{existing}\n\n"
                  f"Write the complete contents of {f['path']} ({f['purpose']}). Reply with one code block only.")
        write_file(out_dir, f["path"], parse_file(backend.chat(SYS, prompt, 3072)))
        log("wrote", f["path"])

    ok = False
    for rnd in range(1, rounds + 1):
        ok, report = run_checks(out_dir)
        history.append({"round": rnd, "ok": ok, "report": report[-3000:]})
        log(f"round {rnd}: checks {'passed' if ok else 'failed'}")
        if ok:
            break
        for path in failing_files(report, paths):
            current = read_file(out_dir, path)
            prompt = (f"Project spec:\n{spec}\n\nFiles:\n{read_project(out_dir)}\n\n"
                      f"Checks failed:\n{report[-3000:]}\n\nFix {path}. Current contents:\n{FENCE}python\n{current}\n{FENCE}\n"
                      "Reply with the complete corrected file in one code block only.")
            write_file(out_dir, path, parse_file(backend.chat(SYS, prompt, 3072)))
            log("fixed", path)
    ok, report = run_checks(out_dir)
    history.append({"round": "final", "ok": ok, "report": report[-3000:]})
    json.dump({"spec": spec, "plan": plan, "passed": ok, "history": history}, open(os.path.join(out_dir, "sentinel_build_report.json"), "w"), indent=1)
    log("final:", "passed" if ok else "still failing (see sentinel_build_report.json)")
    return ok

def write_file(root, path, content):
    full = os.path.join(root, path)
    os.makedirs(os.path.dirname(full) or root, exist_ok=True)
    with open(full, "w") as f:
        f.write(content)

def read_file(root, path):
    try:
        return open(os.path.join(root, path)).read()
    except OSError:
        return ""

def read_project(root, limit=12000):
    parts = []
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in ("__pycache__", ".pytest_cache")]
        for fn in sorted(files):
            if fn == "sentinel_build_report.json":
                continue
            p = os.path.join(d, fn)
            rel = os.path.relpath(p, root)
            try:
                parts.append(f"### {rel}\n{FENCE}\n{open(p).read()}\n{FENCE}")
            except (UnicodeDecodeError, OSError):
                pass
    return "\n".join(parts)[-limit:]

def main():
    ap = argparse.ArgumentParser(description="Sentinel Builder")
    ap.add_argument("spec", help="what backend to build, e.g. 'A todo API with user accounts'")
    ap.add_argument("--out", default="sentinel_project")
    ap.add_argument("--backend", choices=["transformers", "openai", "mock"], default="transformers")
    ap.add_argument("--base-url", default="http://localhost:8000/v1")
    ap.add_argument("--model", default=ADAPTER)
    ap.add_argument("--rounds", type=int, default=4)
    ap.add_argument("--mock-script", help="JSON list of replies for --backend mock")
    a = ap.parse_args()
    if a.backend == "mock":
        backend = MockBackend(json.load(open(a.mock_script)))
    elif a.backend == "openai":
        backend = OpenAIBackend(a.base_url, a.model)
    else:
        backend = TransformersBackend()
    ok = build(a.spec, a.out, backend, a.rounds)
    sys.exit(0 if ok else 1)

if __name__ == "__main__":
    main()
