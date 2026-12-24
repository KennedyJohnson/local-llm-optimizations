# opencode/ — client config and agent rules

The client config points a coding agent (OpenCode, which also powers T3 Code) at your local model server instead of a cloud API. Two files matter: the provider config and the agent rules.

## What to configure (any client)

- **Provider entry.** An OpenAI-compatible `baseURL` pointing at your local server, and a model entry with its real context limits.
- **Input limit below the server's limit.** Make `limit.input` plus `limit.output` fit inside the server's `--max-context`, so the client compacts conversations before the server rejects them. The reference machine serves 96K context, so the client declares 98304 total, 81920 input and 16384 output. A client that declares more than the server serves will send prompts the server cannot answer.
- **Modalities.** Declare text + image input if your server has a vision model loaded; reasoning and tool-call flags if the model supports them.
- **Sharing off.** `"share": "disabled"` keeps conversations local — the point of running local.
- **Agent rules (AGENTS.md).** Tell the agent how to work with a local server: everything stays on the machine (private files are fine to read, secrets never leave), and never restart the server from inside a session — a restart kills the running session, so config changes need the user to restart. Include an "advisor" rule too: when stuck or needing a second opinion, consult a free cloud model as a subagent (this setup uses `opencode/deepseek-v4.1-flash-free`).

## Reference machine

Provider `strata` (it points at Strata through `strata-proxy` on `http://127.0.0.1:8081/v1`; the proxy starts the server on demand and forwards to port 18081), model `strata/qwen4`: 96K context, `limit.input` 81920, output 16384, text + image, reasoning and tool calls on. Those limits must track the server's `--max-context` (`strata/strata-qwen4.json`).

```bash
cp opencode.json ~/.config/opencode/
cp opencode-AGENTS.md ~/.config/opencode/AGENTS.md
```

`opencode-AGENTS.md` is the live agent rules file, synced with `~/.config/opencode/AGENTS.md`. One caveat: copying a new config while a run starts can stall that run.
