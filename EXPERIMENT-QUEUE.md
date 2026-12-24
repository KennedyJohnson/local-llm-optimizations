# Experiment queue

Ranked A/B tests for the reference machine, cheapest and safest first. Labels:

- **measured** — a number from this machine's own engine log or a saved bench run (`~/.local/share/llm/bench/`).
- **proposal** — documented by the engine's help / upstream tuner tables, or measured on different hardware; not tested here yet.
- **unverified** — nobody measured it. Only worth a run if the cheaper items are flat.

Nothing from llama.cpp's flag list applies here: Strata is not llama.cpp, and the knobs that overlap (`--flash-attn`, `--cache-type-k/v`, `--n-cpu-moe`, `--mlock`, `--no-mmap`, `--numa`, `--threads-batch`) are llama.cpp spellings of decisions Strata already makes itself (`--kv`, `--expert-cache`, the CPU pool, the host core). The llama.cpp knobs that do still matter are in `llama-cpp/` and only affect the fallback router.

The commands below assume the CLI, which is not on `PATH`:

```bash
S=~/.local/opt/strata/control/bin/strata
```

## What the log already says (measured)

From `~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.log` (1450 requests, 140 engine starts):

| Signal | Number | Why it matters |
|---|---|---|
| Expert cache hit rate | median 50.6%, min 20.1% | About half of every token's experts are computed on the CPU, at **72 µs per missed expert** (same log line). Decode speed is set here, not by any flag left in the config. |
| Draft acceptance | 853,318 of 1,067,843 drafts = **79.9%** (median per request 78%) | Healthy. A wider verify window is not obviously paying, which matches `--spec 6` being slower. |
| KV streaming | median **91.5%** of block reads hit VRAM, min 74.2% | `--kv-resident 8192` is enough for the short prompts this machine actually sends. |
| Prefill, 2.5-4K fresh tokens | 890-1270 tok/s, median **1018** (181 requests ≥2K) | The README's ~1237 tok/s is the top of the range, not the average. |
| Decode, answers ≥500 tokens | median **77 tok/s**, max 143.6 | 660 answers. Shorter ones read higher (75-97 tok/s today, on 3 requests), so compare like with like. |
| Expert arena load | 16.25 GiB at 0.47 GiB/s ≈ **35 s** | This was the SATA SSD read that dominated the cold start; after moving the model files to NVMe the cold start is ~20 s to first token. |
| GEMM library warm | **39.3 s, 40.0 s, 2.5 s** on the last three starts | Up to 40 s of the cold start is a warm-up, and it varied 16x between starts on unchanged hardware. |
| Prompt chunk | `prompt chunk 4096 -> 2048 tokens so its buffers fit in every expert cache` | The configured `--prefill 4096` is being halved at every start. |
| VRAM sanity warning | `464 MiB of the card's memory are free at the start of this request` | The engine's own line asks for `--vram-reserve-mib 1280` when this nears 512 MiB; below that the driver pages VRAM to system RAM and decode collapses. |
| PLE table storage (2026-12-14) | HDD `~270 rows/s, about 1 MB/s` → **~8 tok/s decode**; SSD copy → **~65-72 tok/s overall, 90-98 generated** | Shard 2 (`--ple-gguf`) is read at random while serving, not just at load. Keep it on the SSD and linked from `models/UD-IQ4_XS/`. |

Read them yourself:

```bash
L=~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.log
grep -a "decode expert cache hit rate" $L | tail -5
grep -a "^strata serve: prompt " $L | tail -10
grep -a "loaded .* GiB at\|GEMM libraries\|prompt chunk\|expert cache auto" $L | tail -8
```

## The stopping rule

Keep a change only if it is **≥3% faster on decode** (the margin the engine's own tuner uses) on two paired rounds with the same prompt, or if it removes a whole cold-start stage. Record the cache slot count (`expert cache auto: ... -> N slots`) with every run: `auto` gave 767, 761 and 1139 slots on three starts of the same config, so runs without that number are not comparable.

## Tier 0 — no restart, no config change (run these first)

**0.1 Per-request PCIe share and spare cores.** Run from the repo root. The engine picks its own PCIe/CPU split per request and re-tunes it as it learns (`pcie_frac 0.36 -> 0.35 -> 0.25` in the log lines). Both knobs are settable per request, so nothing is restarted: *(proposal — upstream's per-request candidates; +5.5% for `pcie_frac 0.2` measured on an Intel Arc, not on CUDA)*

```bash
strata/ab-request.py --arm aux_cpus=0 --arm aux_cpus=1 --rounds 3
strata/ab-request.py --arm pcie_frac=0.2 --arm pcie_frac=0.35 --rounds 3
```

The script also accepts `spec_min_p`, but with `--draft-conf 0.65` set the drafter's confidence floor comes from that flag instead, so the arm does nothing here. Compare `decode tok/s`; prefill is not comparable because the second arm reuses the first arm's prefix.

**0.2 A noise floor you can trust.** Two saved runs of the *same* config, so a later 3% difference means something:

```bash
$S bench run --url http://127.0.0.1:8081 --suite serving-smoke --out ~/.local/share/llm/bench/strata-baseline-a --no-start
$S bench run --url http://127.0.0.1:8081 --suite serving-smoke --out ~/.local/share/llm/bench/strata-baseline-b --no-start
$S bench compare ~/.local/share/llm/bench/strata-baseline-a \
  ~/.local/share/llm/bench/strata-baseline-b
```

`serving-smoke` sends a few requests to the running server; run it when you are not waiting on an answer. The official `standard-v1` suite needs a profile and a stopped server, not a URL.

## Tier 1 — restart, same config (prerequisite, not a gain)

**1.1 Pin the expert cache size.** With `--expert-cache auto` the cache size follows whatever VRAM happens to be free at load: 767 slots on Dec 7, 1139 today. That is a 48% swing in the thing that sets decode speed, so every later A/B is noise until it is fixed. Pin it about 10% under today's slot count and confirm the free-VRAM figure:

```bash
# in ~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json, args:
#   "--expert-cache", "auto"   ->   "--expert-cache", "1000"
systemctl --user stop strata; sleep 5
nvidia-smi --query-gpu=memory.used,memory.free --format=csv   # expect a few hundred MiB used
systemctl --user start strata
journalctl --user -u strata -n 40 | grep "expert cache"
```

Record the `-> N slots` and the `MiB of VRAM free` lines from the load. Risk: a fixed number that is too high leaves under 512 MiB free and decode collapses (the engine warns about exactly this), so `auto` stays the safe default; the pinned number is for measurement runs, not necessarily for daily use.

**1.2 The ready-made sweep.** The engine ships a tuner that tries single-knob changes against the current config in interleaved rounds, keeps only gains above its noise margin, and saves the winner as a preset (`tune apply` / `tune rollback`). It starts engines itself, so the server must be stopped. Its plan for this exact run config is one command and starts nothing:

```bash
$S tune auto --plan ~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json
```

Output today: quick mode has **one** candidate — "Keep more of the conversation in graphics memory" (`--kv-resident 65536`, item 2.3) — 5 engine runs, ~12 minutes. The thorough plan adds `--spec 3` ("Shorter speculative window"), `--adapt-every 1 --adapt-swaps 80 --adapt-decay 0.97` and `--adapt-decay 0.9` ("Re-balance the expert cache faster"), `--host-core last`, and `--kv-grow`; 35 runs, ~88 minutes. It leaves out what upstream measured as flat, and it needs `--allow-small-differences` for the three that can change answers slightly, plus `--use coding` to judge long-prompt speed:

```bash
systemctl --user stop strata
$S tune auto --mode thorough --allow-small-differences --use coding \
  ~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json
systemctl --user start strata        # then compare against 0.2
```

This is the cheapest route through the restart-level items below: it knows the safe bounds, refuses the values upstream measured as harmful (`--spec 6`, a fixed `--prefill` below `auto`, `--lookup-chain`, `--ple-io ram`, more pool threads than the engine chose), and reverts whatever does not clear the margin.

## Tier 2 — one flag per restart

**2.1 `--prefill auto` instead of `--prefill 4096`.** *(proposal, evidence in the log)* 4096 is clamped to 2048 because the expert cache cannot lend more prompt buffers. `auto` asks for the largest chunk (up to 8192) that fits, so it can never be worse and can be larger when VRAM is free at load. Upstream's setup writes `auto` for desktop CUDA cards, and its never-list records that fixed chunks below `auto` made long prompts 11-75% slower.

```bash
sed -i 's/"--prefill", "4096"/"--prefill", "auto"/' \
  ~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json
systemctl --user stop strata; sleep 5; systemctl --user start strata
grep -a "prompt chunk" ~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.log | tail -2
$S bench run --url http://127.0.0.1:8081 --suite serving-smoke --out ~/.local/share/llm/bench/strata-prefill-auto --no-start
```

Record the chunk size in that log line: if it still says 2048, the change bought nothing on its own.

**2.2 `--prefill-head-alias`.** *(proposal, unverified here)* Unloads the native output head (0.42 GB, `experimental native Q6_K head, 417177600 bytes`) while a prompt is read, so the prompt buffers get its VRAM — the direct fix for the 2048 clamp in 2.1. Costs one head reload per request, so it should help long prompts and leave decode alone. Measure long-prompt prefill only.

**2.3 `--kv-resident 65536` (or 49152).** *(proposal)* Upstream measured 49152 and 65536 as flat-or-better at 96K+ context on another card, and anything else below the context as 22-34% slower. Here the window is 8192 cells with a 91.5% VRAM hit rate, so a gain can only appear on conversations past ~8K tokens. It costs VRAM taken from the expert cache: from the log, 122,880 streamed cells = 1.29 GiB, i.e. ~11 KB per cell, so 65536 resident cells ≈ 700 MiB, about 450 of today's 1139 slots. Measure decode at 30K context *and* short-prompt decode: 2.3 can lose short-prompt speed to win long-context speed.

**2.4 `--draft-conf` 0.5 vs 0.65.** *(proposal)* 0.65 was chosen by hand; the engine's default on this card is 0.35. Acceptance is already 80%, median 78% per request, so a lower floor may let windows reach their 4-token cap. Same prompt, one restart per value.

**2.5 `--kv-grow`.** *(proposal, upstream tried it last and measured no gain)* Allocates KV VRAM only for the cells requests reach and gives the rest to the expert cache — the shape of the problem here, where 464 MiB free is the warning. One run, only if 2.3 is flat.

**2.6 Cold start: `STRATA_PREFILL_WARM=0`.** *(measured, done)* Set as `"env": {"STRATA_PREFILL_WARM": "0"}` in the run config (Strata passes config `env` to the engine). The log reported the warm at 39.3 s, 40.0 s and 45.1 s across starts; skipping it cut the start to ~60 s and the first request still ran ~69 tok/s overall (98 tok/s generated). Long-prompt prefill after the skip has not been re-measured separately; run 0.2 if long prompts feel slower.

## Tier 3 — hardware

**3.1 NVMe.** *(done)* A 1 TB NVMe was installed and the expert arena, PLE table, prepared model and swap moved onto it. The cold start after the 10 min idle unload dropped from ~1 min to ~20 s to first token, and the desktop no longer lags during a reload; writing and prompt speed are unchanged, as expected (storage only affects load time).

**3.2 Nothing else on this box.** RAM is already 4x8 GB DDR4-3200 and the expert path is bandwidth-bound; the GPU tune (250 W, +1000 MHz VRAM offset) is applied; BAR1 reports the full 8192 MiB, so Re-Size BAR is on; swap is 8 GB zram at priority 100 plus a 16 GB NVMe swapfile, with swappiness 100 / page-cluster 0 for zram and dirty writeback capped at 128 MiB / 1 GiB. The RAM overclock to 3600 was decided against. The next bandwidth win is a different platform, not a flag.

## Why this needs you, not the agent

The server serves the session doing the work: `systemctl --user stop/start strata` kills the conversation mid-answer, and starting a second engine to benchmark would evict the live one or OOM the 32 GB of RAM (the expert arena alone is 16.25 GiB plus ~1 GiB of pinned KV). So the agent can read configs and logs and propose the arms; only you can stop the server, run an arm, and start it again.

Suggested sequence for one sitting: 0.2 (noise floor), 1.1 (pin the cache), 2.1 (prefill), 2.6 (warm), 2.4 (draft floor), 2.3 (long context). The NVMe (3.1) is done. Keep any arm that clears 3% on two paired rounds; revert anything that leaves under 512 MiB VRAM free.
