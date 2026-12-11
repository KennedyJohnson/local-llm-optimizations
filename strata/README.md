# strata/ — the model server

A model server turns GGUF model files into an OpenAI-compatible API so any client (OpenCode, chat apps, scripts) can use the local model. This folder's config is the fast path of the reference setup: Strata serving Qwen4-35B-A3B.

## The knobs that matter (any server)

- **Speculative decoding.** A small drafter proposes tokens; the main model verifies them in one pass. Output is unchanged, throughput rises. Knobs: which drafter (a separate pack like DFlash2 vs. the model's built-in MTP head vs. n-grams), how many tokens to draft (`--spec`), and the acceptance confidence (`--draft-conf`). Bigger drafter or more draft tokens is not automatically faster — test.
- **Prompt caching across conversations.** Checkpoints let a new chat reuse the shared start of its prompt (system prompt, tool definitions) instead of re-reading it. Knobs: number of cache slots, checkpoint interval, and whether to spread/keep the tail. The interval must be coarser than your reuse pattern or one chat fills every slot.
- **VRAM reserve.** How much GPU memory to leave for other apps vs. hand to the model. More reserve headroom for the model = more expert slots on the GPU = faster, but video/desktop can stutter. Find the floor where your browser still plays video.
- **KV cache size and quantization.** int8 KV plus a small resident window keeps long context (128K) inside limited VRAM.
- **Idle unload.** Unload after N idle minutes so the GPU is free between sessions; the next request pays a reload cost. Size the reload against your storage speed.
- **Model aliases.** Give the model a short alias so clients don't need the full file name.

## Reference machine

Strata 0.2.28 Terminal (control 0.1.76, engine strata-q4-lite 0.1.76 CUDA 13) serving Qwen4-35B-A3B (SC117's abliterated Unsloth UD-IQ4_XS) on `http://127.0.0.1:8081/v1`, model name `qwen4`. ~90 tok/s writing, ~1237 tok/s prefill, 128K context, images on.

### Build it from scratch

1. Strata from the [GitHub releases](https://github.com/Niko1221/Strata) into `~/.local/opt/strata/` (check `SHA256SUMS.txt`). The engine copy goes in `~/.local/share/strata/components/`.
2. Model files:
   - [SC117's abliterated Unsloth UD-IQ4_XS](https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-UD-GGUF) into `~/.local/share/llm/abliterated-ud/` (20.5 GB shard 1 + 11.5 GB n-gram table shard 2). Uncensored: only refusal-related tensors differ from Unsloth's file. Shard 1 has Unsloth's updated MTP head (2026-12-07) grafted in; a fresh SC117 download has the old head.
   - `mmproj-Qwen4-35B-A3B-Q8_0.gguf` (0.61 GB, IsValorum's Qwen4 GGUF repo) into `~/.local/share/llm/` — needed for images.
3. Strata reads the model through links in `~/.local/opt/strata/models/UD-IQ4_XS/` named like Unsloth's files (it doesn't recognise the SC117 names), plus the mmproj. On first launch it writes a 19 GB prepared copy of shard 1 to `models/qwen4-35b-a3b/prepared/`.
4. Build the DFlash2 drafter pack (223 MB). Download `model.safetensors` and `config.json` from [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2) into `~/.local/opt/strata/models/qwen4-35b-a3b/dflash2/`, then:
   ```bash
   cd ~/.local/opt/strata/control
   D=~/.local/opt/strata/models/qwen4-35b-a3b/dflash2
   ./python/bin/python3.12 tools/dflash2_pack.py $D/model.safetensors $D/config.json $D/qwen4-dflash2-q4.pack --q4_0 --q4_0-selector
   ```
   The safetensors file can be deleted afterwards.
5. Install the config and service:
   ```bash
   cp strata-qwen4.json ~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json
   cp strata.service ~/.config/systemd/user/
   systemctl --user daemon-reload && systemctl --user enable --now strata
   ```

### The hand edits in `strata-qwen4.json` and why

- **DFlash2 drafting** (`"drafting": "dflash2"`, the `dflash2` block, `--draft-conf 0.65`, `--spec 4`): beat the built-in MTP head, a Q8 pack and `--spec 6` in tests.
- **Prompt-cache checkpoints** (`--prompt-cache 16 --prompt-cache-every 2048 --prompt-cache-tail --prompt-cache-spread`): a new chat reuses ~8.5K of ~10K tokens of its prompt. Every 1024 filled all 12 slots with one chat.
- **`--vram-reserve-mib 1024`:** more GPU expert slots, still ~1 GB free for Brave. Lower it if video stutters while the model writes.
- **`--kv int8`, `--kv-resident 8192`, `--prefill 4096`.**
- **`idle_unload_s: 600`:** cold reload is ~2 min from SATA.
- **`aliases: qwen4`.**
- **`effort: low`, `thinking: on`, `reasoning_budget_tokens: 0`:** low reasoning effort, no budget cap.

### Rebuild the run config from scratch

Stop the service, then:

```bash
cd ~/.local/opt/strata
./control/bin/strata launch --model-path ~/.local/opt/strata/models/UD-IQ4_XS \
  --model ud-iq4_xs --family qwen4-35b-a3b --context 128k --vision on \
  --tune skip --port 8082 --yes --no-tui
strata launch --stop
```

Then copy the hand edits above back in from `strata-qwen4.json`.

Logs: `journalctl --user -u strata`. Per-request speeds: `~/.local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.log`.
