# local-llm-optimizations

Configs and methods for running a local LLM faster on modest hardware (reference: Qwen4-35B-A3B on an RTX 3070 8 GB + 32 GB RAM, Strata with DFlash2, ~90 tok/s writing). The folders hold reference configs for that machine.

## Commands
- Checks (also CI): `cd ~/Documents/Github/local-llm-optimizations && bash scripts/check.sh` — parses the Strata, OpenCode, llama.cpp and service configs, checks required paths, context/VRAM ranges and the README's "96K context" / "1500 MiB" claims.
- `python3 scripts/check_configs.py --check-paths` also requires every referenced model/config path to exist on this machine.

## Rules
- Never restart or stop Strata from an agent session: the session may be running on it. Config changes need a restart, so ask Ken.
- Config changes must keep the README and `EXPERIMENT-QUEUE.md` claims in sync with the JSON/INI values; the checker enforces the quoted numbers.
- Keep the rollback steps in the README current when paths or flags change, and do not present `/home/ken` paths or the 8 GB cache sizes as universal defaults.
- No secrets: configs only.

Done when: `bash scripts/check.sh` passes and any config change matches the README and `EXPERIMENT-QUEUE.md` numbers and rollback steps.
