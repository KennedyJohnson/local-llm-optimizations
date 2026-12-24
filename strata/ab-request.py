#!/usr/bin/env python3
"""Paired A/B of Strata's per-request tuning knobs against a running server.

Three settings can change per request, so they need no restart and no config
edit (serve/server.py: `spec_min_p`, `pcie_frac`, `aux_cpus`). This script sends
the same prompt to each arm in alternating rounds and reads the engine's own
numbers back out of its log, because those are the numbers the docs quote.

It never starts, stops or reconfigures anything: the server must already be up
and serving. It also does not load a model of its own, so it cannot evict a
running one.

  strata/ab-request.py --arm aux_cpus=0 --arm aux_cpus=1 --rounds 3
  strata/ab-request.py --arm pcie_frac=0.2 --arm pcie_frac=0.35
  strata/ab-request.py --arm spec_min_p=0.5 --arm spec_min_p=0.7 --url http://127.0.0.1:8081

What to look at: decode tok/s (answers per second) is the comparable number.
Prefill is not: the second arm of a round reuses the first arm's prompt prefix,
so its "read" time is near zero. The script reports both and marks reuse.
"""

import argparse
import json
import re
import statistics
import sys
import time
import urllib.request
from pathlib import Path

DEFAULT_CONFIG = Path.home() / ".local/share/strata/install/strata-qwen4-35b-a3b-ud-iq4_xs.json"
DEFAULT_URL = "http://127.0.0.1:8081"

# One prompt for every arm, long enough that decode speed settles, and asking
# for a fixed length so rounds are comparable.
PROMPT = (
    "Write a Python module of about 120 lines that parses systemd unit files "
    "with configparser-free code, validates the directives you know, and prints "
    "one sorted line per unit. Include docstrings and a __main__ block. "
    "Reply with one ```python block and nothing else."
)
MAX_TOKENS = 500

LINE = re.compile(
    r"strata serve: prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms "
    r"\(([\d.]+) tok/s\), (\d+) generated in (\d+) ms \(([\d.]+) tok/s\), "
    r"drafts accepted (\d+) of (\d+)"
)
HIT = re.compile(r"decode expert cache hit rate: ([\d.]+)%")


def log_path(config):
    try:
        return Path(json.loads(Path(config).read_text())["log"])
    except (OSError, KeyError, ValueError) as e:
        sys.exit(f"cannot read the log path from {config}: {e} (pass --log)")


def healthy(url, timeout=45):
    try:
        with urllib.request.urlopen(url + "/health", timeout=timeout):
            return True
    except Exception:                                     # noqa: BLE001 - any failure means not serving
        return False


def tune_dict(arm):
    """'spec_min_p=0.5' -> {'spec_min_p': 0.5}; aux_cpus stays an int."""
    if "=" not in arm:
        sys.exit(f"--arm needs NAME=VALUE, got {arm!r}")
    name, _, value = arm.partition("=")
    name = name.strip()
    if name not in ("spec_min_p", "pcie_frac", "aux_cpus"):
        sys.exit(f"unknown per-request setting {name!r}: spec_min_p, pcie_frac or aux_cpus")
    try:
        return {name: int(value) if name == "aux_cpus" else float(value)}
    except ValueError:
        sys.exit(f"--arm {arm}: {value!r} is not a number")


def post(url, tune, timeout):
    body = {
        "messages": [{"role": "user", "content": PROMPT}],
        "max_tokens": MAX_TOKENS,
        "temperature": 0,
        "seed": 42,
        "stream": False,
        # a one-shot probe: no conversation checkpoint, so the run does not push
        # real chats out of the prompt cache
        "strata_checkpoint": False,
        "strata_tune": tune,
    }
    req = urllib.request.Request(url + "/v1/chat/completions",
                                 data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.load(r)
    return time.time() - t0, data


def read_log_after(path, offset, want=LINE, wait=120):
    """The first engine line (matching `want`) appended after `offset`."""
    end = time.time() + wait
    while time.time() < end:
        try:
            with open(path, "rb") as f:
                if offset > f.seek(0, 2):          # the log was rotated under us
                    offset = 0
                f.seek(offset)
                text = f.read().decode("utf-8", "replace")
        except OSError:
            return None
        m = want.search(text)
        if m:
            return m
        time.sleep(1)
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arm", action="append", required=True, metavar="NAME=VALUE",
                    help="spec_min_p / pcie_frac / aux_cpus; repeat for each arm, the first is the baseline")
    ap.add_argument("--rounds", type=int, default=2, help="paired rounds per arm (default 2)")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--config", default=str(DEFAULT_CONFIG), help="run config, for its log path")
    ap.add_argument("--log", help="engine log (default: the run config's \"log\")")
    ap.add_argument("--timeout", type=int, default=900, help="seconds per request (a cold start needs ~20 s on NVMe)")
    ap.add_argument("--out", help="write the rows as JSON here")
    a = ap.parse_args()

    url = a.url.rstrip("/")
    log = Path(a.log) if a.log else log_path(a.config)
    if not log.exists():
        sys.exit(f"no engine log at {log}")
    if not healthy(url):
        sys.exit(f"{url} is not serving (it may still be cold-starting through strata-proxy; re-run in a minute).\n"
                 "Check: systemctl --user status strata; this script never starts or stops the server.")

    arms = [tune_dict(x) for x in a.arm]
    names = [", ".join(f"{k}={v}" for k, v in t.items()) or "default" for t in arms]
    print(f"{len(arms)} arms x {a.rounds} rounds against {url}; reading {log.name}")
    print("Two arms in one round share a prompt prefix, so compare decode tok/s, not prefill.")

    print("warming up (a request after the 10 min idle unload pays the ~2 min reload) ...")
    post(url, {}, a.timeout)

    rows = []
    for r in range(1, a.rounds + 1):
        for name, tune in zip(names, arms):
            offset = log.stat().st_size
            wall, data = post(url, tune, a.timeout)
            usage = data.get("usage") or {}
            m = read_log_after(log, offset)
            row = {"round": r, "arm": name, "wall_s": round(wall, 1),
                   "prompt_tokens": usage.get("prompt_tokens"),
                   "completion_tokens": usage.get("completion_tokens")}
            if m:
                (ptok, reused, fresh, readms, prefill, gen, genms, decode, acc, drafts) = m.groups()
                row.update({"fresh": int(fresh), "reused": int(reused),
                            "prefill_tok_s": float(prefill), "decode_tok_s": float(decode),
                            "accepted": int(acc), "drafts": int(drafts)})
            hit = read_log_after(log, offset, HIT, wait=1)
            if hit:
                row["cache_hit_pct"] = float(hit.group(1))
            rows.append(row)
            decode = row.get("decode_tok_s")
            print(f"  round {r}  {name:28s} " +
                  (f"{decode:6.1f} tok/s" if decode else f"{wall:6.1f} s (no log line)") +
                  (f"  {row['accepted']}/{row['drafts']} drafts" if "drafts" in row else "") +
                  (f"  cache {row['cache_hit_pct']:.0f}%" if "cache_hit_pct" in row else "") +
                  (f"  [reused {row['reused']}]" if row.get("reused") else ""))

    print("\narm                          decode tok/s (median)   vs first    drafts accepted")
    base = None
    for name in names:
        got = [x["decode_tok_s"] for x in rows if x["arm"] == name and "decode_tok_s" in x]
        acc = [f"{x['accepted']}/{x['drafts']}" for x in rows if x["arm"] == name and "drafts" in x]
        if not got:
            print(f"{name:28s} -")
            continue
        med = statistics.median(got)
        base = base or med
        delta = f"{(med / base - 1) * 100:+.1f}%" if base else "-"
        print(f"{name:28s} {med:8.1f}  ({', '.join(f'{g:.1f}' for g in got)})  {delta:>8s}   {', '.join(acc)}")

    if a.out:
        Path(a.out).write_text(json.dumps(rows, indent=1) + "\n")
        print(f"\nwritten: {a.out}")
    print("\nKeep an arm only if it clears 3% on every round's pairing, not just the median.")


if __name__ == "__main__":
    main()
