# llama-cpp/ — baseline server, fallback and benchmarking

llama.cpp is the baseline every local-LLM setup should be able to run: it serves GGUF models with fine-grained flags, needs no extra tooling, and its config file doubles as documentation of what each knob does. This folder keeps the reference setup's llama.cpp router (a fallback behind Strata), an Ollama override, and an A/B benchmark script for comparing model files.

## The knobs that matter (llama.cpp router)

- **GPU/CPU split.** `cpu-moe = true` keeps MoE experts in system RAM; `override-tensor` puts token embeddings on the CPU too. Attention and the KV cache stay on the GPU. This is what runs a model larger than your VRAM.
- **Expert cache.** `moe-cache-mib` caches hot experts on the GPU; `moe-cache-cpu-share` computes most cache misses on the CPU (copying misses to the GPU can be slower than computing them). Size the cache so other apps still fit — the reference setup uses 600 MiB, not 900, so a browser fits alongside. Check the load log: at 600 MiB this GGUF says `MoE cache budget is too small for 1 layers, they are not cached`, so no layer fits and the reservation caches nothing.
- **Prompt reuse across edits.** `cache-reuse` is off by default in llama.cpp (`0`); a non-zero value (e.g. 256) lets it shift and reuse the KV for the unchanged part of a re-sent file. Whole-file edits are the fallback's best case, so this is the setting to measure for coding use.
- **KV cache quantization.** Split K and V quantization (`ctk q8_0`, `ctv q4_0`) is often what makes very long context fit alongside a draft head.
- **Speculative decoding.** `spec-type = draft-mtp,ngram-mod` combines the model's built-in MTP head with n-gram drafting; `spec-draft-n-max` sets how many tokens are drafted (3 here), `spec-draft-n-ubatch` the draft batch size.
- **Batch sizes.** `b` (batch) and `ub` (ubatch) trade VRAM for throughput; a smaller draft ubatch frees VRAM for the expert cache.
- **Vision offload.** `no-mmproj-offload = true` runs the vision encoder on the CPU, freeing VRAM for the expert cache at the cost of slower image reads.
- **Idle sleep.** `sleep-idle-seconds` unloads the model after idle time; `--models-max 1` guarantees only one model can be loaded, so a second model can never overfill the GPU.
- **Threads.** One thread per physical core usually beats SMT for inference (12 threads halved speed vs 6 in the reference tests).

## Reference machine

RTX 3070 8 GB + 32 GB RAM, llama.cpp b12992 (needs b12973+), model in `~/.local/share/llm/`. Fallback speeds: ~70 tok/s whole-file edits, ~46 writing new code; ~40-48 writing / ~500 reading with the MTP head alone. Strata (through `strata-proxy`) and llama-server both use port 8081 — stop `strata-proxy` before starting llama-server, and vice versa.

### Files

- `llama-models.ini` — the router preset (flags explained above, with the measured reasoning in its comments).
- `llama-server.service` — systemd user service. Install:
  ```bash
  cp llama-server.service ~/.config/systemd/user/
  systemctl --user daemon-reload && systemctl --user enable --now llama-server
  ```
- `ollama-override.conf` — Ollama env (flash attention, q8_0 KV cache, one model, 2 min keep-alive). Ollama is an alternative server, not faster here; optional. Install:
  ```bash
  sudo mkdir -p /etc/systemd/system/ollama.service.d
  sudo cp ollama-override.conf /etc/systemd/system/ollama.service.d/override.conf
  sudo systemctl daemon-reload && sudo systemctl restart ollama
  ```
- `bench-models.py` — A/B benchmark: runs two model files through the same llama.cpp flags on five prompts (math, two code tasks, format, prose) and checks the answers, so speed comparisons are quality-controlled. Stop the main server first (it holds the RAM/VRAM). Results go to `~/.local/share/llm/bench/`. Edit the `MODELS` dict to compare your own files.

## Old setup: dense Qwen3.8-27B (removed 2026-10-30)

Before settling on MoE, the daily model was a dense 27B (Qwen3.8-27B UD-Q4_K_XL) on the same llama.cpp router, listed in OpenCode as a "slower" option next to the MoE default. Dense models read every weight per token, so on 8 GB VRAM most of the model streamed from RAM: ~1.3-2.2 tok/s writing at `ngl = 18`. Tuning lifted it to ~3.5-4.9 tok/s writing and ~310-330 tok/s prompt reading (~6.9 GB VRAM peak) — still 5-8x slower than the MoE Qwen3.6-35B-A3B on the same hardware (~23-30 tok/s writing), so it was uninstalled and replaced. Its tuned settings stay commented out in `llama-models.ini` as a reference.

What helped (all lossless):

- **Built-in MTP draft head:** `spec-type = draft-mtp`, 3 tokens ahead, ~80-100% accepted.
- **`ngl = auto`** with ~1 GB VRAM spare: let llama.cpp fit the GPU split itself instead of guessing a layer count.
- **2048-token batches** for faster prompt reading.

Tried and dropped:

- Separate MTP draft file — costs VRAM the model needs.
- N-gram drafts — only ~4% accepted on this model.
- 3-bit quantization file — barely faster, worse quality.
- `-ncffn` whole-layer FFN offload — doesn't fit 8 GB.
- `--load-mode none` — same speed, but its RAM can't be reclaimed.

Lesson: on bandwidth-bound hardware, *active* parameters matter more than total parameters. A dense model that doesn't fit the GPU is a bandwidth wall no flag fully fixes; an MoE with a small active size is the real fix.
