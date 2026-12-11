# llama.cpp fallback

The same model on a plain llama.cpp router, kept as a fallback. Strata and llama-server both use port 8081, so stop `strata` before starting `llama-server`.

Speeds: ~70 tok/s on whole-file edits, ~46 writing new code. With the built-in MTP draft head alone (no DFlash2): ~40-48 tok/s writing, ~500 tok/s reading (~300 near 100K tokens), 6.0 GB VRAM.

## Files

- `llama-models.ini` — the model router preset (see below).
- `llama-server.service` — systemd user service; loads a model on first request, one at a time, unloads after 10 idle minutes. Disabled by default. Install:
  ```bash
  cp llama-server.service ~/.config/systemd/user/
  systemctl --user daemon-reload && systemctl --user enable --now llama-server
  ```
  Requires llama.cpp b12973+ (b12992 is used here, in `~/.local/opt/llama.cpp/b12992/`).
- `ollama-override.conf` — Ollama env (flash attention, q8_0 KV cache, one model, 2 min keep-alive). Ollama is installed but has no models; optional. Install:
  ```bash
  sudo mkdir -p /etc/systemd/system/ollama.service.d
  sudo cp ollama-override.conf /etc/systemd/system/ollama.service.d/override.conf
  sudo systemctl daemon-reload && sudo systemctl restart ollama
  ```
- `bench-models.py` — A/B benchmark: runs two model files through the same llama.cpp flags on five prompts (math, two code tasks, format, prose) and checks the answers. Strata must be stopped first. Results go to `~/.local/share/llm/bench/`.

## Key flags in `llama-models.ini`

- `cpu-moe = true` + `override-tensor = per_layer_token_embd|token_embd=CPU` — experts in RAM, attention and the context cache on the GPU. This is what fits a 35B model on 8 GB.
- `moe-cache-mib = 600`, `moe-cache-cpu-share = 0.90` — hot experts cached on the GPU (90% of misses computed on the CPU; copying misses to the GPU is slower with MTP). Kept at 600, not 900, so Brave fits alongside it.
- `ctk = q8_0`, `ctv = q4_0` — 128K context fits with the draft head only with the V cache at q4_0 (K stays q8_0).
- `spec-type = draft-mtp,ngram-mod`, `spec-draft-n-max = 3`, `spec-draft-n-ubatch = 32` — the model's built-in MTP head drafts 3 tokens (output unchanged) plus n-gram drafting.
- `b = 2048`, `ub = 512` — batch/ubatch sizes; the smaller draft ubatch frees VRAM for the expert cache.
- `no-mmproj-offload = true` — the vision encoder runs on the CPU, freeing VRAM for the expert cache (images read slower).
- `sleep-idle-seconds = 600` — unload after 10 idle minutes.
- `np = 1`, 6 threads (one per core; 12 halves speed).
