# local-llm-optimizations

Configs and tweaks that make a local LLM fast on a modest PC. Current setup: **Qwen4-35B-A3B** (35B MoE, 3B active, uncensored) on a desktop with an RTX 3070 8 GB and 32 GB DDR4-3200 RAM (4x 8 GB) — ~90 tok/s writing new code, ~1237 tok/s prefill, 128K context, images. Everything runs on the machine; no cloud.

The RAM matters as much as the GPU here: the model's expert weights stay in system memory, so RAM speed and capacity directly set the tokens/second. `gpu/ram-overclock.md` is the plan to push the mixed DDR4 kits from 3200 to 3600 MT/s (~8-12% expected).

## Speeds (measured, cold cache unless noted)

| Setup | Writing | Notes |
|---|---|---|
| Strata + DFlash2 (current) | ~90 tok/s new code, ~75 prose | ~1237 tok/s prefill, 89 tok/s decode on a 3K-token prompt. 13/15 on a coding test |
| llama.cpp fallback | ~70 tok/s whole-file edits, ~46 new code | ~40-48 writing / ~500 reading with the built-in MTP head alone |

Cold start after the 10 min idle unload is ~2 min (reads 16 GB of experts from a SATA SSD). An NVMe move is planned: expected ~20-35 s.

## Layout

- `strata/` — the model server and its run config (the fast path): speculative drafting, prompt-cache checkpoints, VRAM reserve
- `llama-cpp/` — fallback router config, Ollama override, A/B benchmark script
- `opencode/` — OpenCode client config and the agent rules for working on a local model
- `gpu/` — GPU power/memory tune, BIOS Re-Size BAR fix, RAM overclock plan
- `system/` — swappiness setting

Each folder's README has the install steps and what each flag does.

## What makes it fast

- **MoE split:** experts stay in system RAM, attention + KV cache on the GPU (`cpu-moe`, token embeddings on CPU). Fits a 35B model on 8 GB VRAM.
- **Speculative drafting:** a DFlash2 drafter (4 tokens, confidence 0.65) beats the model's built-in MTP head in tests. Output is unchanged — the model checks every drafted token.
- **Prompt-cache checkpoints** every 2K tokens: a new chat reuses the shared start of its prompt (~8.5K of ~10K tokens in OpenCode) instead of re-reading it.
- **int8 KV cache**, 8K resident; idle unload after 10 min frees the GPU.
- **GPU tune:** 250 W power limit + memory +1000 MHz, ~7% faster writing.
- **Re-Size BAR** (BIOS): BAR1 at 8192 MiB, which also stops Brave's video decode from freezing the PC.

## Tried and rejected

- **Dense Qwen3.8-27B:** ~4 tok/s — too little active VRAM bandwidth on 8 GB.
- **Qwen3.8-Flash-Next, DeepSeek V4.1 Flash:** too big for 32 GB RAM.
- **Inkling 2 Mini:** ~13 tok/s writing; its 48 layer passes per token read ~2x more expert weights from RAM.
- **gpu-unlock kernel module** (FP16/BF16 rate unlock): Secure Boot would not enroll the MOK key, and the expected gain for int4 GGUF is only 0-15%. Not kept.
- **DFlash2 Q8 pack and `--spec 6`:** both slower than the Q4 pack at `--spec 4`.
- **Prompt-cache checkpoints every 1024 tokens:** one chat filled all 12 cache slots; 2048 fixed it.

No secrets in this repo — configs only. Paths assume `/home/ken`; adjust or symlink on another machine.
