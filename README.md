# Sentinel

**Sentinel by Vijay Kumar Reddy**

Sentinel is a set of openly released models trained on free GPUs:

- **Sentinel-Coder**: a QLoRA adapter on Qwen2.5-Coder-7B-Instruct for writing, debugging, fixing and explaining Python. Weights: https://huggingface.co/DRDOOM5378/Sentinel-Coder
- **Sentinel-Video**: a LoRA on Wan2.1-T2V-1.3B that turns prompts into short vertical clips and follows style instructions. Weights: https://huggingface.co/DRDOOM5378/Sentinel-Video

Model weights are hosted on Hugging Face only, not in this repository.

## Use Sentinel-Coder

```python
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel
base = "Qwen/Qwen2.5-Coder-7B-Instruct"
tok = AutoTokenizer.from_pretrained(base)
model = PeftModel.from_pretrained(AutoModelForCausalLM.from_pretrained(base, device_map="auto"), "DRDOOM5378/Sentinel-Coder")
msgs = [{"role": "user", "content": "Write a Python function that returns the n-th Fibonacci number."}]
ids = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt").to(model.device)
print(tok.decode(model.generate(ids, max_new_tokens=512)[0][ids.shape[1]:], skip_special_tokens=True))
```

## Evaluation

Execution eval: 12 problems (8 write, 4 bug-fix), each generated solution run against unit-test asserts.

| Model | Passed |
|---|---|
| Base Qwen2.5-Coder-7B-Instruct | pending |
| Sentinel-Coder | pending |

## Reel maker

reel-maker/ holds the browser-only reel maker (Pyodide + ffmpeg.wasm), also live at https://huggingface.co/spaces/DRDOOM5378/codeinreallife-reel-maker

## Licence

Apache-2.0. Copyright 2026 Vijay Kumar Reddy.
