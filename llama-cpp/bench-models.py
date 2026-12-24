#!/usr/bin/env python3
"""A/B benchmark: two model files through the same llama.cpp flags and prompts.

Five prompts, answers checked here (math, two code tasks, format, prose length),
so speed comparisons are quality-controlled. Edit MODELS to compare your own
files; an entry whose file is missing is skipped with a message.

Strata must be stopped (it holds ~20 GB RAM and 6 GB VRAM):

  systemctl --user stop strata
  python3 llama-cpp/bench-models.py
  systemctl --user start strata

Results: ~/.local/share/llm/bench/<timestamp>.json and .md
"""

import json
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HOME = Path.home()
LLAMA = HOME / ".local/opt/llama.cpp/b12992/llama-b12992/llama-server"
BENCH = HOME / ".local/share/llm/bench"
PORT = 8083
URL = f"http://127.0.0.1:{PORT}"

MODELS = {
    "base": HOME / ".local/share/llm/abliterated-ud/Qwen4-35B-A3B-abliterated-UD-IQ4_XS-00001-of-00002.gguf",
    # add a second file to compare against, e.g.
    # "swift": HOME / ".local/share/llm/swift/Swift-Qwen4-35B-A3B-IQ4_XS-00001-of-00002.gguf",
}


def server_args(model, spec=True):
    a = [str(LLAMA), "-m", str(model), "--host", "127.0.0.1", "--port", str(PORT),
         "-c", "32768", "-ngl", "99", "-fa", "on", "-ctk", "q8_0", "-ctv", "q4_0",
         "-b", "2048", "-ub", "512", "-t", "6", "-np", "1", "--jinja",
         "-rea", "on", "--reasoning-effort", "default",
         "--temp", "1.0", "--top-p", "0.95", "--top-k", "20", "--min-p", "0",
         "-cmoe", "-ot", "per_layer_token_embd|token_embd=CPU",
         "--moe-cache-mib", "600", "--moe-cache-cpu-share", "0.90"]
    if spec:
        a += ["--spec-type", "draft-mtp,ngram-mod", "--spec-draft-n-max", "3", "--spec-draft-n-ubatch", "32"]
    return a


def run_py(code, tests):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "t.py"
        p.write_text(code + "\n\n" + tests + "\n")
        try:
            r = subprocess.run([sys.executable, str(p)], capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            return False, "timeout"
        tail = (r.stdout + r.stderr).strip().splitlines()[-1:] or [""]
        return r.returncode == 0, tail[0][:300]


def extract_code(text):
    m = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S)
    return m[0] if m else text


def primes_upto(n):
    s = bytearray([1]) * (n + 1)
    s[0:2] = b"\x00\x00"
    for i in range(2, int(n ** 0.5) + 1):
        if s[i]:
            s[i * i::i] = bytearray(len(range(i * i, n + 1, i)))
    return [i for i, v in enumerate(s) if v]


MATH_N, MATH_EXPECT = 2026, len(primes_upto(int(2026 ** 0.5)))

LCS_TESTS = '''
import random
def brute(a, b):
    best, n = 0, len(a)
    for mask in range(1 << n):
        sub = "".join(a[i] for i in range(n) if mask >> i & 1)
        it = iter(b)
        if all(c in it for c in sub):
            best = max(best, len(sub))
    return best
assert lcs_len("ABCBDAB", "BDCABA") == 4
random.seed(0)
for _ in range(50):
    a = "".join(random.choice("abc") for _ in range(random.randint(0, 6)))
    b = "".join(random.choice("abc") for _ in range(random.randint(0, 6)))
    assert lcs_len(a, b) == brute(a, b), (a, b)
print("OK")
'''

MEDIAN_TESTS = '''
assert median([3, 1, 2]) == 2
assert median([4, 1, 3, 2]) == 2.5
assert median([7]) == 7
assert abs(median([1, 2, 3, 4, 5, 6, 7, 8]) - 4.5) < 1e-9
print("OK")
'''

UNIT_RE = re.compile(r"^- Link: [a-z0-9][a-z0-9@._-]*\.service$")
BANNED = ("cutting-edge", "seamless", "revolutionize", "leverage", "robust", "empower")


def check_math(t):
    nums = re.findall(r"-?\d+", t.replace(",", ""))
    return bool(nums) and int(nums[-1]) == MATH_EXPECT, f"last={nums[-1] if nums else None} want={MATH_EXPECT}"


def check_lcs(t):
    return run_py(extract_code(t), LCS_TESTS)


def check_median(t):
    return run_py(extract_code(t), MEDIAN_TESTS)


def check_units(t):
    lines = [ln.rstrip() for ln in t.strip().splitlines() if ln.strip()]
    if len(lines) != 4:
        return False, f"{len(lines)} lines"
    bad = [ln[:40] for ln in lines if not UNIT_RE.match(ln)]
    return not bad, (bad[0] if bad else "4 valid lines")


def check_prose(t):
    words = t.strip().split()
    low = t.lower()
    hit = [w for w in BANNED if w in low]
    if hit:
        return False, f"banned {hit[0]}"
    return len(words) <= 60, f"{len(words)} words"


PROMPTS = [
    ("math", 8192, "How many positive integers n with 1 <= n <= 2026 have exactly three positive divisors? "
                   "Write the integer alone on the last line.", check_math),
    ("code-lcs", 4096, "Write a Python function `lcs_len(a, b)` returning the length of the longest common "
                       "subsequence of two strings (either may be empty). Reply with one ```python block only.",
     check_lcs),
    ("code-fix", 4096, "This function is wrong: it must return the middle value for an odd count and the average "
                       "of the two middle values for an even count. Reply with one ```python block containing the "
                       "fixed `median` only.\n\n```python\ndef median(xs):\n    xs = sorted(xs)\n"
                       "    return xs[len(xs) // 2]\n```", check_median),
    ("format", 1024, "Output exactly four lines and nothing else. Each line starts with `- Link: ` followed by a "
                     "different plausible systemd unit name ending in `.service`.", check_units),
    ("prose", 1024, "Rewrite for a README in 60 words or fewer, plain language, no marketing words: 'Our platform "
                    "leverages cutting-edge, seamless orchestration to revolutionize how developers deploy robust "
                    "containerized workloads across heterogeneous infrastructure at unprecedented scale.' "
                    "Reply with the rewrite only.", check_prose),
]


def strata_up():
    """What is holding the RAM/VRAM this run needs: the strata service (active even when the model
    is idle-unloaded, since the next request reloads it) or a stray engine process."""
    why = []
    r = subprocess.run(["systemctl", "--user", "is-active", "strata"], capture_output=True, text=True)
    if r.stdout.strip() == "active":
        why.append("strata.service is active")
    r = subprocess.run(["pgrep", "-af", "strata (serve|launch|--serve)"], capture_output=True, text=True)
    if r.stdout.strip():
        why.append(r.stdout.strip())
    return "\n  ".join(why)


def post(path, body):
    req = urllib.request.Request(URL + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3600) as r:
        return json.load(r)


def wait_ready(proc, timeout=420):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if proc.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(URL + "/health", timeout=2):
                return True
        except Exception:
            time.sleep(2)
    return False


def bench(name, path, logdir):
    log = open(logdir / f"{name}.log", "w")
    spec = True
    proc = subprocess.Popen(server_args(path, spec), stdout=log, stderr=subprocess.STDOUT)
    if not wait_ready(proc):
        proc.kill()
        log.close()
        print(f"[{name}] failed to start with spec flags, retrying without them")
        log = open(logdir / f"{name}.log", "w")
        spec = False
        proc = subprocess.Popen(server_args(path, spec), stdout=log, stderr=subprocess.STDOUT)
        if not wait_ready(proc):
            proc.kill()
            log.close()
            return {"error": "server did not start", "spec": spec}
    try:
        post("/v1/chat/completions", {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 8})
        out = {"model": name, "file": path.name, "spec": spec, "results": []}
        for pid, max_tokens, text, check in PROMPTS:
            t0 = time.time()
            d = post("/v1/chat/completions", {
                "messages": [{"role": "user", "content": text}], "max_tokens": max_tokens,
                "temperature": 1.0, "top_p": 0.95, "top_k": 20, "min_p": 0, "seed": 42, "stream": False})
            wall = time.time() - t0
            msg = d["choices"][0]["message"]
            content = msg.get("content") or ""
            think = msg.get("reasoning_content") or ""
            if not think and "</think>" in content:
                think, _, content = content.partition("</think>")
            u = d.get("usage", {})
            ok, why = check(content)
            row = {"id": pid, "ok": ok, "check": why, "wall_s": round(wall, 1),
                   "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
                   "thinking_chars": len(think), "answer_chars": len(content),
                   "tok_s": round(u.get("completion_tokens", 0) / wall, 1) if wall else None,
                   "answer": content.strip()[-700:]}
            out["results"].append(row)
            print(f"[{name}] {pid:9s} ok={ok} {row['completion_tokens']} tok, "
                  f"think {row['thinking_chars']} ch, {row['tok_s']} tok/s - {why}")
        return out
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


def main():
    wanted = [a for a in sys.argv[1:] if not a.startswith("-")] or list(MODELS)
    running = strata_up()
    if running:
        sys.exit("strata is running (it holds the RAM/VRAM this needs):\n"
                 f"  {running}\nStop it first: systemctl --user stop strata")
    BENCH.mkdir(parents=True, exist_ok=True)
    logdir = BENCH / f"logs-{time.strftime('%Y%m%d-%H%M%S')}"
    logdir.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    all_out = []
    for name in wanted:
        path = MODELS[name]
        if not path.exists():
            print(f"[{name}] missing {path}")
            continue
        print(f"[{name}] loading {path.name} ...")
        res = bench(name, path, logdir)
        all_out.append(res)
        (BENCH / f"{stamp}.json").write_text(json.dumps(all_out, indent=1))

    lines = [f"# Qwen4-35B-A3B A/B, {stamp}", ""]
    for r in all_out:
        if "error" in r:
            lines.append(f"- {r['model']}: {r['error']}")
            continue
        tok = sum(x["completion_tokens"] or 0 for x in r["results"])
        ok = sum(1 for x in r["results"] if x["ok"])
        think = sum(x["thinking_chars"] for x in r["results"])
        lines.append(f"- **{r['model']}** spec={r['spec']}: {ok}/{len(r['results'])} checks, "
                     f"{tok} completion tokens total, {think} thinking chars")
        for x in r["results"]:
            lines.append(f"  - {x['id']}: {'pass' if x['ok'] else 'FAIL'} ({x['check']}), "
                         f"{x['completion_tokens']} tok, {x['tok_s']} tok/s")
    (BENCH / f"{stamp}.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\nwritten: {BENCH / (stamp + '.md')}")


if __name__ == "__main__":
    main()
