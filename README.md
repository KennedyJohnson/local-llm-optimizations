# local-llm-optimizations

How to get more tokens/second out of a local LLM on modest hardware, with a complete working example. The techniques below apply to any single-GPU desktop; the folders hold the exact configs from the reference machine (Qwen4-35B-A3B on an RTX 3070 8 GB + 32 GB DDR4, ~90 tok/s writing, 96K context, images). Everything runs on the machine — no cloud.

## First, find your bottleneck

Local LLM speed is rarely "the model is slow." It's one of four limits:

- **VRAM capacity** — the model + KV cache doesn't fit on the GPU.
- **Memory bandwidth** — the model fits, but weights stream too slowly. This is the real limit on most desktops.
- **RAM capacity** — not enough system memory to hold what won't fit on the GPU.
- **Disk** — model load / cold-start time.

Check with `nvidia-smi`, your VRAM/RAM sizes, and a quick tokens/sec run (`llama-cpp/bench-models.py` shows how). Almost every technique below buys bandwidth or capacity, because those are what cap a single desktop GPU.

## Techniques that work

Ordered by how much they usually help. Each points to the folder with the concrete config.

1. **Pick a model with a small *active* size (MoE).** A mixture-of-experts model activates only a few billion parameters per token, so it reads far fewer bytes per token than a dense model of the same total size. On bandwidth-bound hardware this is the single biggest lever — see "Tried and rejected" for what a dense model costs.
2. **Split the model: attention on the GPU, experts in RAM.** Keep the bandwidth-critical parts (attention, KV cache, embeddings) on the GPU and stream expert weights from system RAM (`cpu-moe`). This runs a model much larger than your VRAM. (`llama-cpp/`, `strata/`)
3. **Speculative decoding with a small drafter.** A tiny draft model (DFlash2, the model's own MTP head, or n-grams) proposes several tokens; the big model verifies them in one pass. Output is unchanged, throughput rises. Tune draft count and confidence — more isn't always faster. (`strata/`)
4. **Cache the shared prompt across conversations.** Checkpoint the system prompt so a new chat reuses its shared start instead of re-reading it. Match the cache interval to your longest shared prefix. (`strata/`)
5. **Quantize the KV cache.** int8 / q8_0 / q4_0 KV lets long context fit in limited VRAM. On a streamed setup (`strata/`) the KV lives in pinned RAM and only the resident window is in VRAM, so the same setting buys memory instead of speed.
6. **Tune the VRAM reserve, and watch other GPU apps.** Decide how much VRAM to leave for the desktop/browser vs. hand to the model's expert cache. Trade it against stutter, and remember non-browser apps can take VRAM too (local voice dictation held ~0.7 GiB on the reference PC). Cap it with a VRAM guard below 400 MiB free. (`strata/`)
7. **Cache hot experts on the GPU.** Keep frequently-used experts on the GPU, compute the rest on the CPU. Size the cache so other apps still fit. (`llama-cpp/`)
8. **Make RAM fast.** Because experts stream from RAM, RAM speed and capacity directly set tokens/second on a split setup — up to the point where the overclock is stable: on the reference machine four mixed sticks were left at 3200 rather than risk silently corrupting files. (`gpu/ram-overclock.md`)
9. **Overclock the GPU (power limit + memory) via NVML.** Modest but free gain; works on Wayland where nvidia-settings doesn't. (`gpu/`)
10. **Turn on Re-Size BAR in the BIOS.** A larger BAR1 window helps and can stop video decode from freezing the PC. (`gpu/`)
11. **Keep weights out of disk swap.** With a disk swapfile, low swappiness stops the kernel pushing RAM-resident experts to slow disk. If you add compressed zram at a higher swap priority, swappiness 100 + page-cluster 0 sends pressure to zram first while the disk swapfile stays the fallback; cap dirty writeback so large copies cannot fill RAM and stall. (`system/`)
12. **Unload when idle; put every runtime-read model file on fast storage.** Idle unload frees the GPU/RAM between sessions; a small local proxy can start the server on the first request so the client never has to launch it by hand. Keep every file the server reads per prompt or token on an SSD or NVMe, not just the weights: on the reference machine the 11.5 GB n-gram (PLE) table sat on a spinning disk and Strata's direct random reads pulled decode down to ~8 tok/s; with the table on the SSD the same setup ran ~70 tok/s overall (~90-98 tok/s generated) with Brave and T3 Code open. Storage speed also sets the reload cost after idle unload. (`strata/`, `llama-cpp/`)

## Tune it with a bigger model — and keep searching

Two habits mattered more than any single flag:

**Use a separate, stronger LLM to do the tuning.** The local model was the subject of the work, not the tool. The process: give a cloud model your config files, hardware specs and speed/error logs; have it propose changes; A/B-test each change before keeping it. On this machine that was free DeepSeek V4.1 Flash in OpenCode (set up as an "advisor" subagent — see `opencode/`) and Claude Opus. They wrote the configs, read the logs and caught the mistakes; the local model's own benchmark numbers decided what stayed.

**Keep searching for new techniques.** New methods appear faster than any one config absorbs them:

- Twitter/X for inference-engine releases and quantization news.
- Hugging Face for new model files: quantizations, speculative-decoding drafters (the DFlash2 pack here came from there), abliterated variants.
- New inference engines — switching from llama.cpp to Strata was worth more than all the flag tuning combined (~46 → ~90 tok/s writing).
- New MoE methods — better drafters, expert caching, attention variants.

Re-benchmark whatever you find, and record the failures in "Tried and rejected" so the next person doesn't repeat them.

## Worked example: the reference machine

RTX 3070 8 GB, 32 GB DDR4-3200 (4x 8 GB), Ryzen 5 3600, SATA SSD for the root filesystem and a 1 TB NVMe for model files and swap. Measured speeds (cold cache unless noted):

| Setup | Writing | Notes |
|---|---|---|
| Strata + DFlash2 (current) | ~90 tok/s new code, ~75 prose | ~1237 tok/s prefill on a 3K prompt (890-1270 over 181 measured requests), 89 tok/s decode on that prompt, 77 tok/s median over 660 answers of 500+ tokens. 13/15 on a coding test |
| llama.cpp fallback | ~70 tok/s whole-file edits, ~46 new code | ~40-48 writing / ~500 reading with the built-in MTP head alone |

Cold start after the 10 min idle unload was ~1 min while 16.25 GiB of experts streamed at 0.47 GiB/s from a SATA SSD. Moving the expert arena and the 11.5 GB PLE table to a 1 TB NVMe (PCIe 3.0 x4, ~3.5 GB/s) cut the same cold start to ~20 s to first token. The config sets `STRATA_PREFILL_WARM=0` in `env`, skipping the 24-45 s CUDA GEMM warm-up seen in the log; the first request still ran ~69 tok/s overall (98 tok/s generated). The GPU tune adds ~7%. To adapt any folder's config to your machine, change the model paths, the VRAM reserve, and the cache sizes to fit your hardware — the flags and their effects stay the same.

Where the remaining time actually goes on this machine (50% expert-cache hit, 72 µs per CPU-computed expert), and the ranked A/B tests that follow from it: `EXPERIMENT-QUEUE.md`.

## Tried and rejected (lessons, not config)

- **Dense Qwen3.8-27B:** ~1.3-2.2 tok/s writing at `ngl = 18`; ~3.5-4.9 after tuning (MTP drafting + auto layer split) — still 5-8x slower than an MoE of similar size on the same hardware. A dense model reads every weight per token; on 8 GB that's a pure bandwidth wall. The full story and its tuned settings: `llama-cpp/README.md`. This is the counterexample to technique 1.
- **Qwen3.8-Flash-Next, DeepSeek V4.1 Flash:** too big for 32 GB RAM even split.
- **Inkling 2 Mini:** ~13 tok/s writing; its 48 layer passes per token read ~2x more expert weights from RAM. More layers ≠ faster when bandwidth-bound.
- **gpu-unlock kernel module** (FP16/BF16 rate unlock): Secure Boot wouldn't enroll the MOK key, and the expected gain for int4 GGUF is only 0-15%. Not worth it for quantized inference.
- **DFlash2 Q8 pack and `--spec 6`:** both slower than the Q4 pack at `--spec 4`. Bigger drafter / more draft tokens isn't automatically faster.
- **Prompt-cache checkpoints every 1024 tokens:** one chat filled all 12 cache slots; 2048 fixed it. Cache granularity has to match your prefix reuse pattern.
- **Overclocking four mixed DDR4 sticks from 3200 to 3600:** expected ~8-12% for local AI, decided against because unstable RAM silently corrupts files and the gain is small next to the risk. (`gpu/ram-overclock.md`)

## Repo layout

The folders are the reference configs, not a library to copy blindly — read each one's README for what every flag does, then adapt.

- `strata/` — the model server and its run config (the fast path): speculative drafting, prompt-cache checkpoints, VRAM reserve and guard, the start-on-demand proxy, plus `ab-request.py` for no-restart A/B of the per-request knobs
- `llama-cpp/` — fallback router config, Ollama override, A/B benchmark script
- `opencode/` — OpenCode client config and the agent rules for working on a local model
- `gpu/` — GPU power/memory tune, BIOS Re-Size BAR fix, RAM overclock notes
- `system/` — zram, swappiness and dirty-writeback settings
- `EXPERIMENT-QUEUE.md` — ranked A/B tests, what the engine log already proves, and why they need a stopped server

No secrets in this repo — configs only. Paths assume `/home/ken`; adjust or symlink on another machine.

## When upstream changes

New Strata, llama.cpp or OpenCode releases rename flags and move defaults. Work in this order:

1. **Check the flags before trusting a config.** Read `strata serve --help` and `llama-server --help`; `python3 scripts/check_configs.py` checks required flags still present in the config, required paths (`--check-paths` additionally verifies they exist), the context against OpenCode's limit, reserve/cache ranges, duplicate keys, ports across the service/proxy/client, and the doc claims. It does **not** know every engine flag, so a renamed optional flag can still slip through; CI runs the checker on every push and weekly.
2. **Regenerate the log-derived numbers.** The prefill/decode medians, expert-cache hit rate, draft acceptance and cold start in this README and `strata/README.md` come from the engine log; the greps under "What the log tells you" reproduce them. Update `EXPERIMENT-QUEUE.md` and the READMEs together — the checker fails if the "96K context" and "1500 MiB" claims stop matching `strata/strata-qwen4.json`.
3. **Re-run the experiment queue.** Start at the top ranked item, keep a change only if it is ≥3% faster on decode in two paired rounds, and record the cache slot count with every run.
4. **Roll back a config.** Find the last good version with `git log -p -- strata/strata-qwen4.json`, save it with `git show <sha>:strata/strata-qwen4.json > /tmp/strata-good.json`, copy that over `~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json`, then restart the service and check `/v1/models` plus one chat. Do this from a normal terminal, never from an agent session that runs on the model. `llama-cpp/llama-models.ini` rolls back the same way for `llama-server`.

## Sources and credits

The techniques and the numbers here come from these projects:

- **[llama.cpp](https://github.com/ggml-org/llama.cpp)** — the inference engine behind `llama-cpp/`; the expert-cache, KV-quantization, MTP and `cache-reuse` flags are its own.
- **[Strata](https://github.com/Niko1221/Strata)** — the model server in `strata/` (launcher, CLI, config format, log lines).
- **[DFlash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2)** — the speculative-decoding drafter pack.
- **[Unsloth](https://github.com/unslothai/unsloth)** — the UD-IQ4_XS quantization and its MTP head.
- **[Qwen](https://huggingface.co/Qwen)** — the model family.
- **[NVML API reference](https://docs.nvidia.com/deploy/nvml-api/index.html)** and **[CUDA toolkit docs](https://docs.nvidia.com/cuda/)** — the power and memory limits `gpu/gpu-tune.py` sets.
- Speculative decoding: **[Leviathan, Kalman & Matias, 2023](https://arxiv.org/abs/2211.17192)** and **[Chen et al., 2023](https://arxiv.org/abs/2302.01318)**.

Similar tools: **[Ollama](https://ollama.com/)** and **[vLLM](https://github.com/vllm-project/vllm)**.
