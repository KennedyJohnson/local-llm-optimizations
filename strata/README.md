# strata/ — the model server

A model server turns GGUF model files into an OpenAI-compatible API so any client (OpenCode, chat apps, scripts) can use the local model. This folder's config is the fast path of the reference setup: Strata serving Qwen4-35B-A3B.

## The knobs that matter (any server)

- **Speculative decoding.** A small drafter proposes tokens; the main model verifies them in one pass. Output is unchanged, throughput rises. Knobs: which drafter (a separate pack like DFlash2 vs. the model's built-in MTP head vs. n-grams), how many tokens to draft (`--spec`), and the acceptance confidence (`--draft-conf`). Bigger drafter or more draft tokens is not automatically faster — test.
- **Prompt caching across conversations.** Checkpoints let a new chat reuse the shared start of its prompt (system prompt, tool definitions) instead of re-reading it. Knobs: number of cache slots, checkpoint interval, and whether to spread/keep the tail. The interval must be coarser than your reuse pattern or one chat fills every slot.
- **VRAM reserve.** How much GPU memory to leave for other apps vs. hand to the model. More reserve headroom for the model = more expert slots on the GPU = faster, but video/desktop can stutter. Find the floor where your browser still plays video.
- **KV cache size and quantization.** int8 KV plus a resident window: the window stays in VRAM, the rest of the conversation sits in pinned RAM and streams back. That is what keeps a long context inside 8 GB — and it is why lowering the context to 96K freed RAM, not VRAM.
- **Idle unload.** Unload after N idle minutes so the GPU is free between sessions; the next request pays a reload cost. Size the reload against your storage speed.
- **Storage for runtime-read files.** The 11.5 GB n-gram (PLE) table (`--ple-gguf`) is read directly at random on every prompt and token, not just at load. On the HDD Strata measured ~270 rows/s (about 1 MB/s) and decode fell to ~8 tok/s; with an SSD copy decode ran ~65-72 tok/s overall (~90-98 tok/s generated) on the same config, with a 432-slot expert cache and ~1.2 GB VRAM free.
- **Model aliases.** Give the model a short alias so clients don't need the full file name.

## Reference machine

Strata 0.2.28 Terminal (control 0.1.76, engine strata-q4-lite 0.1.76 CUDA 13) serving Qwen4-35B-A3B (SC117's abliterated Unsloth UD-IQ4_XS) on `http://127.0.0.1:18081/v1`, behind `strata-proxy` on `http://127.0.0.1:8081/v1`, model name `qwen4`. 96K context, images on. ~1237 tok/s prefill at the top of the measured range (890-1270 tok/s at 2.5-4K fresh tokens), ~77-90 tok/s decode, ~50% expert cache hit.

The engine's own numbers and how to reproduce them are in "What the log tells you" below; the ranked A/B tests that follow from them are in `../EXPERIMENT-QUEUE.md`.

## Start on demand

`strata.service` is deliberately not enabled: the model holds almost all of an 8 GB card. `strata-proxy.service` starts at login, listens on `127.0.0.1:8081` (the address the client config uses) and forwards to Strata on port 18081. When a request arrives while Strata is stopped, the proxy starts `strata.service`, waits for the model to load, then forwards the request; the first request pays the cold-load time and later ones do not.

```bash
cp strata-proxy ~/.local/bin/strata-proxy && chmod +x ~/.local/bin/strata-proxy
cp strata-proxy.service strata.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now strata-proxy   # enables the proxy; strata stays disabled
systemctl --user start strata                # or just send a request to :8081
```

llama-server (fallback) also uses port 8081, so stop `strata-proxy` before starting it, and stop llama-server before starting the proxy.

## Keep the desktop alive: VRAM guard and other GPU apps

An 8 GB card shared with a desktop has little margin. `vram-guard.py` and `vram-guard.service` poll free VRAM every 5 s and stop Strata below 400 MiB for two polls, which frees the GPU and keeps KWin/Wayland from running out of display memory. It notifies on the desktop with the restart command.

```bash
cp vram-guard.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now vram-guard
python3 vram-guard.py --check           # free MiB, thresholds, whether strata is up
journalctl --user -u vram-guard -n 20
```

Other apps can load GPU models without using the browser: on the reference PC, T3 Code's local dictation (Parakeet) took ~0.7 GiB of VRAM on its default `"speechAcceleration": "auto"` and stayed loaded for 15 minutes, which dropped free VRAM under the guard's floor and stopped Strata after each dictation. Set `"speechAcceleration": "cpu"` (and a short `"speechModelUnloadTimeout"`, e.g. `"min_2"`) in the app's settings, or keep enough reserve headroom for it. A running game still does not fit next to the model; close it and start Strata again after the guard stops it.

### What the log tells you

Every request appends one line with the engine's own accounting — read that instead of timing a stopwatch:

```
strata serve: prompt 2569 tokens = 0 reused + 2569 read in 2807 ms (915.2 tok/s),
  2525 generated in 19081 ms (132.3 tok/s), drafts accepted 2251 of 2361, 1 checkpoints
strata serve: decode expert cache hit rate: 56.8% (3365 hits / 5926 lookups); 1754 more
  read by the GPU over PCIe or from another GPU (22.8% of all 7680 routed)
```

- `read in ... (X tok/s)` is prefill, `generated in ... (Y tok/s)` is decode. Decode is the number to compare between runs; prefill is not, when `reused` is non-zero.
- `drafts accepted N of M` is the drafter's hit rate; this machine sits at 79.9% overall. Upstream measured both `--spec 2` and `--spec 6` as slower than 4, which is the value its setup writes; `--spec 3` is the one window still worth a try.
- `decode expert cache hit rate` is the real bottleneck: at ~50% the CPU pool computes half of every token's experts (`72 us per missed expert`), and no flag left in the config changes that by much.
- `expert cache auto: ... -> N slots` must be recorded with every measurement: `auto` sized 767, 761 and 1139 slots on three starts of the same config, depending on how much VRAM other programs held at load.
- Start-up lines give the cold start: `loaded 16.25 GiB at 0.47 GiB/s` (~35 s from the SATA SSD before the NVMe move; the same files on NVMe cut the full cold start to ~20 s to first token) and `warmed the BF16 and FP16 GEMM libraries ... in 39306 ms` (`STRATA_PREFILL_WARM=0 skips`).
- `prompt chunk 4096 -> 2048 tokens so its buffers fit in every expert cache` means the configured `--prefill` is being clamped; the chunk size is what actually runs.

```bash
L=~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.log
grep -a "decode expert cache hit rate" $L | tail -5
grep -a "^strata serve: prompt " $L | tail -10
grep -a "loaded .* GiB at\|GEMM libraries\|prompt chunk\|expert cache auto" $L | tail -8
```

`ab-request.py` in this folder runs the per-request knobs (`pcie_frac`, `aux_cpus`, and `spec_min_p` when `--draft-conf` is 0) as a paired A/B against a server that is already running; it never starts or stops anything.

### Build it from scratch

1. Strata from the [GitHub releases](https://github.com/Niko1221/Strata) into `~/.local/opt/strata/` (check `SHA256SUMS.txt`). The engine copy goes in `~/.local/share/strata/components/`.
2. Model files:
   - [SC117's abliterated Unsloth UD-IQ4_XS](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF) into `~/.local/share/llm/abliterated-ud/` (20.5 GB shard 1 + 11.5 GB n-gram table shard 2). Uncensored: only refusal-related tensors differ from Unsloth's file. Shard 1 has Unsloth's updated MTP head (2026-12-07) grafted in; a fresh SC117 download has the old head.
   - Keep the **11.5 GB shard 2** on the SSD: it is the PLE table Strata reads at random while serving. The reference machine keeps a copy at `~/.local/share/llm/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00002-of-00002.gguf` (sha256 `419b93856e79a6f2...`) and links `~/.local/opt/strata/models/UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf` to it; the same file on the HDD dropped decode from ~70 to ~8 tok/s.
   - `mmproj-Qwen4-35B-A3B-Q8_0.gguf` (0.61 GB, IsValorum's Qwen4 GGUF repo) into `~/.local/share/llm/` — needed for images.
3. Strata reads the model through links in `~/.local/opt/strata/models/UD-IQ4_XS/` named like Unsloth's files (it doesn't recognise the SC117 names), plus the mmproj. On first launch it writes a 19 GB prepared copy of shard 1 to `models/qwen4-35b-a3b/prepared/`; keep that on the SSD too.
4. Build the DFlash2 drafter pack (223 MB). Download `model.safetensors` and `config.json` from [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) into `~/.local/opt/strata/models/qwen4-35b-a3b/dflash2/`, then:
   ```bash
   cd ~/.local/opt/strata/control
   D=~/.local/opt/strata/models/qwen4-35b-a3b/dflash2
   ./python/bin/python3.12 tools/dflash2_pack.py $D/model.safetensors $D/config.json $D/qwen4-dflash2-q4.pack --q4_0 --q4_0-selector
   ```
   The safetensors file can be deleted afterwards.
5. Install the config, service and start-on-demand proxy:
   ```bash
   cp strata-qwen4.json ~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json
   cp strata-proxy ~/.local/bin/strata-proxy && chmod +x ~/.local/bin/strata-proxy
   cp strata.service strata-proxy.service ~/.config/systemd/user/
   systemctl --user daemon-reload
   systemctl --user enable --now strata-proxy   # strata stays disabled; the proxy starts it on demand
   ```

### The hand edits in `strata-qwen4.json` and why

- **DFlash2 drafting** (`"drafting": "dflash2"`, the `dflash2` block, `--draft-conf 0.65`, `--spec 4`): beat the built-in MTP head, a Q8 pack and `--spec 6` in tests. Acceptance measures 79.9% over 1.07M drafts.
- **Prompt-cache checkpoints** (`--prompt-cache 16 --prompt-cache-every 2048 --prompt-cache-tail --prompt-cache-spread`): a new chat reuses ~8.5K of ~10K tokens of its prompt. Every 1024 filled all 12 slots with one chat.
- **`--max-context 98304` and `--vram-reserve-mib 1500`:** everything past the 8192 resident KV cells lives in pinned RAM — 0.97 GiB at 96K against 1.29 GiB at 128K — inside the engine's 31.3 GiB memory guard alongside the 16.25 GiB expert arena. 1500 MiB of reserve leaves ~1.5 GiB free with the browser and editor open, enough for a ~0.7 GiB GPU model from another app (local dictation) without tripping the VRAM guard. Raise the reserve, or move the other app to CPU, if free VRAM dips again.
- **`--kv int8`, `--kv-resident 8192`, `--prefill 4096`.** `--kv-resident 8192` covers the short prompts this machine sends (91.5% of KV block reads hit VRAM); it is not enough for conversations past ~8K tokens, which is why the tuner offers 49152/65536. `--prefill 4096` is clamped to 2048 at every start because the expert cache cannot lend more prompt buffers — see the queue's item 2.1.
- **`env: {"STRATA_PREFILL_WARM": "0"}`:** skips the CUDA GEMM warm-up at start (measured 24-45 s across starts). The first request still ran ~69 tok/s overall (98 tok/s generated).
- **`idle_unload_s: 600`:** cold reload was ~1 min from SATA (~35 s is 16.25 GiB of experts at 0.47 GiB/s, the rest weights and engine init; the GEMM warm-up is skipped); after moving the model files to NVMe it is ~20 s to first token.
- **`aliases: qwen4`.**
- **`effort: low`, `thinking: on`, `reasoning_budget_tokens: 0`:** low reasoning effort, no budget cap.

`args_written` in the JSON is Strata's own record of what the launcher first wrote; `args` is what the engine starts with.

### Rebuild the run config from scratch

Stop the service, then:

```bash
cd ~/.local/opt/strata
./control/bin/strata launch --model-path ~/.local/opt/strata/models/UD-IQ4_XS \
  --model ud-iq4_xs --family qwen4-35b-a3b --context 128k --vision on \
  --tune skip --port 8082 --yes --no-tui
strata launch --stop
```

Then copy the hand edits above back in from `strata-qwen4.json` (the launcher writes 128K and a 512 MiB reserve; the running config is 96K and 1500).

Logs: `journalctl --user -u strata` (and `-u strata-proxy` for the proxy). Per-request speeds: `~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.log`.
