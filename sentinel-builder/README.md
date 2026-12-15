# Sentinel Builder

**Sentinel by Vijay Kumar Reddy**

Sentinel Builder turns a plain description into a complete backend project. It uses Sentinel-Coder (Qwen/Qwen2.5-Coder-7B-Instruct plus the adapter at DRDOOM5378/Sentinel-Coder) and falls back to the base model until the adapter is published.

## How the loop works

1. **Plan**: the model returns a JSON file tree (app package, requirements, tests).
2. **Write**: each planned file is written, with the files written so far given as context.
3. **Check**: the project is compiled, linted (ruff, if installed) and tested with pytest inside the project folder, with a timeout.
4. **Fix**: the check output is fed back and the files named in the errors are rewritten. This repeats for up to N rounds (default 4).
5. The project folder is returned with `sentinel_build_report.json` recording each round.

## Usage

```bash
pip install transformers peft bitsandbytes accelerate pytest ruff fastapi sqlalchemy pyjwt
# local 4-bit model on a GPU
python sentinel_builder.py "A todo API with user accounts, JWT auth and tests" --out todo_backend --rounds 4

# or an OpenAI-compatible server such as vLLM
python -m vllm.entrypoints.openai.api_server --model DRDOOM5378/Sentinel-Coder
python sentinel_builder.py "A blog backend" --backend openai --base-url http://localhost:8000/v1 --model DRDOOM5378/Sentinel-Coder

# test the loop without a GPU
python sentinel_builder.py "demo" --backend mock --mock-script mock_script.json --out demo_project
```

`sentinel_builder_t4.ipynb` runs the builder on a free Colab or Kaggle T4 and zips the project.

## Status

The loop logic is tested with a mock model (tests/test_builder_mock.py). It has not yet been run with the 7B model on a GPU, so there are no quality results yet.

Copyright 2026 Vijay Kumar Reddy. Apache-2.0.
