# OpenCode config

The client config that points OpenCode at the local Strata server.

- `opencode.json` → `~/.config/opencode/opencode.json`. Provider `llamacpp` (the name is historical; it points at Strata on `http://127.0.0.1:8081/v1`), model `llamacpp/qwen4` with 128K context and `limit.input` 126976 so OpenCode compacts before the server's limit, text + image input, `"share": "disabled"`.
- `opencode-AGENTS.md` → `~/.config/opencode/AGENTS.md`: the agent rules for this setup — everything stays on the machine, and never restart or stop `strata` from inside a session (a restart kills the session; config changes need a restart, so ask the user to do it).

```bash
cp opencode.json ~/.config/opencode/
cp opencode-AGENTS.md ~/.config/opencode/AGENTS.md
```

Copying a new config while a run starts can stall that run.
