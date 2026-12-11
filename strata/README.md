# Strata (the model server)

Strata serves Qwen4-35B-A3B as an OpenAI-compatible API on `http://127.0.0.1:8081/v1` (model name `qwen4`) from a systemd user service. See the top-level README for speeds.

## Install

1. Strata 0.2.28 Terminal (control 0.1.76, engine strata-q4-lite 0.1.76 CUDA 13) from the [GitHub releases](https://github.com/Niko1221/Strata) into `~/.local/opt/strata/` (check `SHA256SUMS.txt`). The engine copy goes in `~/.local/share/strata/components/`.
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

## What makes it fast (the hand edits in `strata-qwen4.json`)

- **DFlash2 drafting** (`"drafting": "dflash2"`, the `dflash2` block, `--draft-conf 0.65`, `--spec 4`): beat the built-in MTP head, a Q8 pack and `--spec 6` in tests. Output is unchanged; the model checks every drafted token.
- **Prompt-cache checkpoints** (`--prompt-cache 16 --prompt-cache-every 2048 --prompt-cache-tail --prompt-cache-spread`): a checkpoint every 2K tokens, so a new chat — even in another repo — reuses the shared start of its prompt (~8.5K of ~10K tokens in OpenCode). Every 1024 filled all 12 slots with one chat.
- **`--vram-reserve-mib 1024`:** more GPU expert slots (faster prompts and writing), still ~1 GB free for Brave. Lower it if video stutters while the model writes.
- **`--kv int8`, `--kv-resident 8192`, `--prefill 4096`:** 128K context with a small KV cache.
- **`idle_unload_s: 600`:** unloads after 10 idle minutes; the next request reloads (~2 min from SATA).
- **`aliases: qwen4`:** the name OpenCode and other apps use.
- **`effort: low`, `thinking: on`, `reasoning_budget_tokens: 0`:** low reasoning effort, no budget cap.

## Rebuild the run config from scratch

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
