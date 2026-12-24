#!/usr/bin/env python3
"""Check the committed Strata, OpenCode and llama.cpp configs against each other and the docs.

Parses:
  strata/strata-qwen4.json   the run config Strata actually starts with (`args`)
  opencode/opencode.json     the client that talks to it
  llama-cpp/llama-models.ini the llama.cpp fallback preset
  strata/strata.service      the port and profile the service starts
  strata/strata-proxy        the start-on-demand proxy ports in front of it

and fails when:
  - a file does not parse, or a JSON object / ini section repeats a key;
  - a required path (model, pack, expert profile, tokenizer, log) is missing or
    not absolute, or a required flag is missing;
  - the numbers are outside a sane range for the 8 GB reference machine
    (context, VRAM reserve, KV window, prompt-cache slots, batch sizes, cache);
  - the client asks for more context than the server serves, or the ports
    disagree (the proxy must forward to the service, and the client must talk
    to the proxy or the service);
  - the READMEs claim a context or VRAM reserve that the config does not have
    (the "96K context" / "1500 MiB" numbers).

Stdlib only, no model files needed. Run from anywhere:

    python3 scripts/check_configs.py
    python3 scripts/check_configs.py --check-paths   # also require every referenced file to exist

Exit status is 0 when everything agrees, 1 on a problem. Warnings (numbers that
are unusual but not wrong) do not fail the run.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
STRATA = ROOT / "strata" / "strata-qwen4.json"
OPENCODE = ROOT / "opencode" / "opencode.json"
INI = ROOT / "llama-cpp" / "llama-models.ini"
SERVICE = ROOT / "strata" / "strata.service"
PROXY = ROOT / "strata" / "strata-proxy"
DOCS = (ROOT / "README.md", ROOT / "strata" / "README.md")

# Flags that take no value. Everything else needs one.
BOOL_FLAGS = {"--vision", "--prompt-cache-tail", "--prompt-cache-spread"}
KV_TYPES = {"int8", "q8_0", "q4_0", "f16", "f32", "bf16"}
TRUE = {"on", "true", "yes", "1"}
FALSE = {"off", "false", "no", "0"}


class Check:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.notes: list[str] = []

    def err(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def note(self, message: str) -> None:
        self.notes.append(message)


def rel(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


# --------------------------------------------------------------------------- JSON
def load_json(c: Check, path: Path) -> dict | None:
    """Parse JSON and report duplicate keys, which json.loads silently keeps the last of."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        c.err(f"{rel(path)}: cannot read ({e})")
        return None

    duplicates: list[str] = []

    def pairs_hook(pairs):
        seen = set()
        for key, _ in pairs:
            if key in seen:
                duplicates.append(key)
            seen.add(key)
        return dict(pairs)

    try:
        data = json.loads(text, object_pairs_hook=pairs_hook)
    except json.JSONDecodeError as e:
        c.err(f"{rel(path)}: invalid JSON at line {e.lineno} column {e.colno}: {e.msg}")
        return None
    for key in duplicates:
        c.err(f"{rel(path)}: duplicate key {key!r} (the last one silently wins)")
    if not isinstance(data, dict):
        c.err(f"{rel(path)}: top level must be an object")
        return None
    return data


def int_value(c: Check, where: str, value, name: str, lo: int, hi: int) -> int | None:
    if value is None:
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        c.err(f"{where}: {name} must be an integer, got {value!r}")
        return None
    if not lo <= n <= hi:
        c.err(f"{where}: {name} {n} is outside {lo}..{hi}")
    return n


def float_value(c: Check, where: str, value, name: str, lo: float, hi: float) -> float | None:
    if value is None:
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        c.err(f"{where}: {name} must be a number, got {value!r}")
        return None
    if not lo <= n <= hi:
        c.err(f"{where}: {name} {n} is outside {lo}..{hi}")
    return n


def check_path(c: Check, where: str, value, name: str, check_paths: bool) -> str | None:
    if not isinstance(value, str) or not value.strip():
        c.err(f"{where}: {name} is missing")
        return None
    if not value.startswith("/"):
        c.err(f"{where}: {name} {value!r} must be absolute (the repo's paths assume /home/ken)")
        return None
    if check_paths and not Path(value).exists():
        c.err(f"{where}: {name} points at a missing file: {value}")
    return value


def parse_flag_args(c: Check, where: str, args) -> dict[str, str | bool]:
    """`["--pack", "/x", "--vision"]` -> {"--pack": "/x", "--vision": True}."""
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        c.err(f"{where}: args must be a list of strings")
        return {}
    out: dict[str, str | bool] = {}
    i = 0
    while i < len(args):
        flag = args[i]
        if not flag.startswith("--"):
            c.err(f"{where}: value {flag!r} has no flag before it")
            i += 1
            continue
        if flag in out:
            c.err(f"{where}: flag {flag} appears twice")
        if flag in BOOL_FLAGS:
            out[flag] = True
            i += 1
        elif i + 1 < len(args) and not args[i + 1].startswith("--"):
            out[flag] = args[i + 1]
            i += 2
        else:
            c.err(f"{where}: {flag} needs a value")
            out[flag] = ""
            i += 1
    return out


# --------------------------------------------------------------------------- Strata
def check_strata(c: Check, path: Path, check_paths: bool) -> dict | None:
    data = load_json(c, path)
    if data is None:
        return None
    where = rel(path)
    args = parse_flag_args(c, where, data.get("args", []))
    if not args:
        return data

    required = ["--pack", "--native", "--ple-gguf", "--expert-profile", "--expert-cache",
                "--prefill", "--vram-reserve-mib", "--kv", "--max-context",
                "--kv-resident", "--prompt-cache", "--prompt-cache-every", "--spec"]
    for flag in required:
        if flag not in args:
            c.err(f"{where}: required flag {flag} is missing from args")

    for flag in ("--pack", "--native", "--native-dense-gguf", "--ple-gguf", "--expert-profile"):
        if flag in args:
            check_path(c, where, args[flag], flag, check_paths)

    context = int_value(c, where, args.get("--max-context"), "--max-context", 4096, 262144)
    if context is not None and context % 1024:
        c.err(f"{where}: --max-context {context} is not a multiple of 1024")
    reserve = int_value(c, where, args.get("--vram-reserve-mib"), "--vram-reserve-mib", 256, 4096)
    if reserve is not None and reserve > 2048:
        c.warn(f"{where}: --vram-reserve-mib {reserve} leaves little VRAM for the model on 8 GB")
    prefill = int_value(c, where, args.get("--prefill"), "--prefill", 256, 8192)
    resident = int_value(c, where, args.get("--kv-resident"), "--kv-resident", 512, 262144)
    if context is not None and resident is not None and resident > context:
        c.err(f"{where}: --kv-resident {resident} is larger than --max-context {context}")
    if prefill is not None and prefill > 8192:
        c.warn(f"{where}: --prefill {prefill} is larger than the reference machine uses")
    cache_slots = int_value(c, where, args.get("--prompt-cache"), "--prompt-cache", 1, 64)
    every = int_value(c, where, args.get("--prompt-cache-every"), "--prompt-cache-every", 256, 262144)
    if context is not None and every is not None and every > context:
        c.err(f"{where}: --prompt-cache-every {every} is larger than --max-context {context}")
    if every is not None and every < 1024:
        c.warn(f"{where}: --prompt-cache-every {every} is fine-grained; one chat can fill {cache_slots or 'all'} slots")
    conv = int_value(c, where, args.get("--conversation-cache-mib"), "--conversation-cache-mib", 0, 4096)
    if conv is not None and conv > 256:
        c.warn(f"{where}: --conversation-cache-mib {conv} is large next to the VRAM reserve")

    kv = args.get("--kv")
    if kv not in KV_TYPES:
        c.err(f"{where}: --kv {kv!r} is not one of {sorted(KV_TYPES)}")
    spec = int_value(c, where, args.get("--spec"), "--spec", 1, 8)
    if spec is not None and spec > 4:
        c.warn(f"{where}: --spec {spec} was slower than 4 in past tests; re-measure before keeping it")
    conf = args.get("--draft-conf")
    if conf is not None:
        float_value(c, where, conf, "--draft-conf", 0.0, 1.0)
    expert_cache = args.get("--expert-cache")
    if expert_cache != "auto":
        int_value(c, where, expert_cache, "--expert-cache", 1, 65536)

    port = int_value(c, where, data.get("port"), "port", 1, 65535)
    if port is not None:
        data["_port"] = port
    for key in ("model_name", "arch", "exe", "drafting", "aliases"):
        if not isinstance(data.get(key), str) or not data[key]:
            c.err(f"{where}: {key} is missing")
    for key in ("tokenizer", "log", "own_gguf_dir"):
        check_path(c, where, data.get(key), key, check_paths)

    if data.get("drafting") == "dflash2":
        dflash = data.get("dflash2")
        if not isinstance(dflash, dict):
            c.err(f"{where}: drafting is dflash2 but the dflash2 block is missing")
        else:
            check_path(c, where, dflash.get("pack"), "dflash2.pack", check_paths)
            for key in ("family", "tap"):
                if not isinstance(dflash.get(key), str) or not dflash[key]:
                    c.err(f"{where}: dflash2.{key} is missing")

    vision = data.get("vision")
    if "--vision" in args:
        if not isinstance(vision, dict):
            c.err(f"{where}: --vision is set but the vision block is missing")
        else:
            for key in ("exe", "mmproj", "model"):
                check_path(c, where, vision.get(key), f"vision.{key}", check_paths)
            if not isinstance(vision.get("gpu"), bool):
                c.err(f"{where}: vision.gpu must be true or false")

    if isinstance(data.get("args_written"), list):
        expected = parse_flag_args(c, f"{where} args_written", data["args_written"])
        for flag, value in expected.items():
            if flag in args and args[flag] != value and flag not in {
                "--max-context", "--vram-reserve-mib", "--spec", "--kv-resident",
                "--prompt-cache", "--prompt-cache-every", "--conversation-cache-mib",
                "--prompt-cache-tail", "--prompt-cache-spread", "--draft-conf",
            }:
                c.warn(f"{where}: args and args_written disagree on {flag} "
                       f"({args[flag]!r} vs {value!r}); args is what runs")
    data["_args"] = args
    return data


# --------------------------------------------------------------------------- OpenCode
def check_proxy(c: Check, service_port: int | None) -> int | None:
    """Validate the start-on-demand proxy and return the port it listens on."""
    try:
        text = PROXY.read_text(encoding="utf-8")
    except OSError as e:
        c.err(f"{rel(PROXY)}: cannot read ({e})")
        return None
    listen = re.search(r'LISTEN\s*=\s*\("127\.0\.0\.1",\s*(\d+)\)', text)
    backend = re.search(r'BACKEND\s*=\s*\("127\.0\.0\.1",\s*(\d+)\)', text)
    if not listen or not backend:
        c.err(f"{rel(PROXY)}: LISTEN/BACKEND must be (\"127.0.0.1\", port)")
        return None
    listen_port, backend_port = int(listen.group(1)), int(backend.group(1))
    if not (1 <= listen_port <= 65535 and 1 <= backend_port <= 65535):
        c.err(f"{rel(PROXY)}: ports must be in 1..65535")
        return None
    if listen_port == backend_port:
        c.err(f"{rel(PROXY)}: LISTEN and BACKEND cannot use the same port {listen_port}")
    if service_port is not None and backend_port != service_port:
        c.err(f"{rel(PROXY)}: BACKEND port {backend_port} does not match strata/strata.service --port {service_port}")
    return listen_port


def check_opencode(c: Check, path: Path, strata: dict | None, service_port: int | None,
                   proxy_port: int | None) -> int | None:
    """Validate the client and return the context it asks for."""
    data = load_json(c, path)
    if data is None:
        return None
    where = rel(path)
    providers = data.get("provider")
    provider = providers.get("strata") if isinstance(providers, dict) else None
    if not isinstance(provider, dict):
        c.err(f"{where}: provider.strata is missing")
        return None
    options = provider.get("options") or {}
    base = options.get("baseURL")
    if not isinstance(base, str):
        c.err(f"{where}: provider.strata.options.baseURL is missing")
        port = None
    else:
        parts = urlsplit(base)
        if parts.hostname not in ("127.0.0.1", "localhost"):
            c.err(f"{where}: baseURL {base!r} should point at the local machine")
        try:
            port = parts.port
        except ValueError:
            port = None
        if port is None:
            c.err(f"{where}: baseURL {base!r} has no port")
        elif port not in (service_port, proxy_port):
            allowed = ", ".join(str(p) for p in (proxy_port, service_port) if p is not None)
            c.err(f"{where}: baseURL port {port} does not match strata-proxy LISTEN or strata/strata.service --port ({allowed})")
        if not (parts.path or "").endswith("/v1"):
            c.err(f"{where}: baseURL {base!r} should end in /v1")

    models = provider.get("models") or {}
    selected = data.get("model")
    context = None
    if not isinstance(selected, str) or "/" not in selected:
        c.err(f"{where}: model should be 'provider/model', got {selected!r}")
    else:
        name = selected.split("/", 1)[1]
        if name not in models:
            c.err(f"{where}: model {selected!r} is not defined under provider.strata.models")
        model = models.get(name) or {}
        limit = model.get("limit") or {}
        context = int_value(c, where, limit.get("context"), "limit.context", 4096, 262144)
        prompt = int_value(c, where, limit.get("input"), "limit.input", 1024, 262144)
        output = int_value(c, where, limit.get("output"), "limit.output", 256, 65536)
        if context is not None and prompt is not None and output is not None and prompt + output > context:
            c.err(f"{where}: limit.input {prompt} + limit.output {output} exceed limit.context {context}")
        if context is not None and strata is not None:
            served = strata.get("_args", {}).get("--max-context")
            try:
                served_n = int(served)
            except (TypeError, ValueError):
                served_n = None
            if served_n is not None and context != served_n:
                c.err(f"{where}: limit.context {context} but strata/strata-qwen4.json "
                       f"serves --max-context {served_n}")
    return context


# --------------------------------------------------------------------------- llama.cpp ini
def parse_ini(c: Check, path: Path) -> dict[str, dict[str, str]]:
    """Small ini reader: full-line ; or # comments, `key = value`, values may contain '='."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as e:
        c.err(f"{rel(path)}: cannot read ({e})")
        return {}
    sections: dict[str, dict[str, str]] = {"": {}}
    seen_sections = {""}
    current = ""
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line[0] in ";#":
            continue
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1].strip()
            if current in seen_sections:
                c.err(f"{rel(path)}:{number}: duplicate section [{current}]")
            seen_sections.add(current)
            sections.setdefault(current, {})
            continue
        if "=" not in line:
            c.err(f"{rel(path)}:{number}: expected `key = value`, got {raw!r}")
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if key in sections[current]:
            c.err(f"{rel(path)}:{number}: duplicate key {key!r} in [{current or 'top'}]")
        sections[current][key] = value
    return sections


def ini_bool(c: Check, where: str, value, key: str) -> bool | None:
    v = str(value).lower()
    if v in TRUE:
        return True
    if v in FALSE:
        return False
    c.err(f"{where}: {key} {value!r} is not on/off")
    return None


def check_ini(c: Check, path: Path, opencode_context: int | None, check_paths: bool) -> None:
    sections = parse_ini(c, path)
    if not sections:
        return
    where = rel(path)
    if sections.get("", {}).get("version") != "1":
        c.err(f"{where}: top-level version should be 1")

    preset = sections.get("*")
    if preset is None:
        c.err(f"{where}: [*] defaults section is missing")
    else:
        for key in ("ngl", "fa", "ctk", "ctv", "np"):
            if key not in preset:
                c.err(f"{where}: [*] is missing {key}")
        ngl = preset.get("ngl")
        if ngl not in (None, "auto"):
            int_value(c, where, ngl, "[*] ngl", 0, 999)
        ini_bool(c, where, preset.get("fa"), "[*] fa")
        int_value(c, where, preset.get("np"), "[*] np", 1, 8)
        for key in ("ctk", "ctv"):
            if key in preset and preset[key] not in KV_TYPES:
                c.err(f"{where}: [*] {key} {preset[key]!r} is not one of {sorted(KV_TYPES)}")
        if "sleep-idle-seconds" in preset:
            int_value(c, where, preset["sleep-idle-seconds"], "[*] sleep-idle-seconds", 0, 86400)

    model = sections.get("qwen4")
    if model is None:
        c.err(f"{where}: [qwen4] section is missing")
        return
    for key in ("model", "c", "b", "ub", "spec-type", "spec-draft-n-max",
                "moe-cache-mib", "moe-cache-cpu-share"):
        if key not in model:
            c.err(f"{where}: [qwen4] is missing {key}")
    check_path(c, where, model.get("model"), "[qwen4] model", check_paths)
    if "mmproj" in model:
        check_path(c, where, model.get("mmproj"), "[qwen4] mmproj", check_paths)

    context = int_value(c, where, model.get("c"), "[qwen4] c", 4096, 262144)
    batch = int_value(c, where, model.get("b"), "[qwen4] b", 128, 16384)
    ubatch = int_value(c, where, model.get("ub"), "[qwen4] ub", 32, 16384)
    if batch is not None and ubatch is not None and ubatch > batch:
        c.err(f"{where}: [qwen4] ub {ubatch} is larger than b {batch}")
    int_value(c, where, model.get("spec-draft-n-max"), "[qwen4] spec-draft-n-max", 1, 8)
    int_value(c, where, model.get("moe-cache-mib"), "[qwen4] moe-cache-mib", 0, 4096)
    float_value(c, where, model.get("moe-cache-cpu-share"), "[qwen4] moe-cache-cpu-share", 0.0, 1.0)
    if "image-max-tokens" in model:
        int_value(c, where, model["image-max-tokens"], "[qwen4] image-max-tokens", 64, 16384)
    if context is not None and opencode_context is not None and context < opencode_context:
        c.err(f"{where}: [qwen4] c {context} is smaller than the OpenCode context {opencode_context}")


# --------------------------------------------------------------------------- README claims
CLAIMS = (
    ("context", re.compile(r"(\d+)K context"), lambda s: int(s) * 1024, "--max-context"),
    ("max-context", re.compile(r"--max-context (\d+)"), int, "--max-context"),
    ("vram reserve", re.compile(r"--vram-reserve-mib (\d+)"), int, "--vram-reserve-mib"),
    ("vram reserve", re.compile(r"(\d+) MiB of reserve"), int, "--vram-reserve-mib"),
)


def check_docs(c: Check, strata: dict | None) -> None:
    args = strata.get("_args", {}) if strata else {}
    seen: set[tuple[str, str, int]] = set()
    found = 0
    for path in DOCS:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            c.err(f"{rel(path)}: cannot read ({e})")
            continue
        for label, pattern, convert, flag in CLAIMS:
            for match in pattern.finditer(text):
                claimed = convert(match.group(1))
                if (str(path), label, flag, claimed) in seen:
                    continue
                seen.add((str(path), label, flag, claimed))
                found += 1
                configured = args.get(flag)
                try:
                    configured_n = int(configured)
                except (TypeError, ValueError):
                    continue
                if claimed != configured_n:
                    shown = (f"{claimed // 1024}K context ({claimed})" if label == "context"
                             else f"{claimed} ({label})")
                    c.err(f"CLAIM MISMATCH {rel(path)}: docs say {shown}, "
                          f"but strata/strata-qwen4.json has {flag} {configured_n}")
                else:
                    c.note(f"ok   {rel(path)}: {label} claim {claimed} matches {flag}")
    if found == 0:
        c.warn("no context/reserve claims found in the READMEs; the doc check has nothing to compare")


# --------------------------------------------------------------------------- service
def check_service(c: Check) -> int | None:
    try:
        text = SERVICE.read_text(encoding="utf-8")
    except OSError as e:
        c.err(f"{rel(SERVICE)}: cannot read ({e})")
        return None
    port = re.search(r"--port\s+(\d+)", text)
    if not port:
        c.err(f"{rel(SERVICE)}: no --port in ExecStart")
        return None
    value = int(port.group(1))
    if not 1 <= value <= 65535:
        c.err(f"{rel(SERVICE)}: --port {value} is not a valid port")
        return None
    profile = re.search(r"--profile\s+(\S+)", text)
    if not profile or not profile.group(1).startswith(("/", "%h/")):
        c.err(f"{rel(SERVICE)}: --profile should be an absolute path (or %h/...)")
    return value


# --------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check-paths", action="store_true",
                    help="also require every referenced model/pack/log file to exist")
    opts = ap.parse_args()

    c = Check()
    service_port = check_service(c)
    proxy_port = check_proxy(c, service_port)
    strata = check_strata(c, STRATA, opts.check_paths)
    if strata and service_port is not None and strata.get("_port") not in (None, service_port):
        c.err(f"{rel(STRATA)}: port {strata['_port']} does not match strata/strata.service --port {service_port}")
    opencode_context = check_opencode(c, OPENCODE, strata, service_port, proxy_port)
    check_ini(c, INI, opencode_context, opts.check_paths)
    check_docs(c, strata)

    for note in c.notes:
        print(note)
    for warning in c.warnings:
        print(f"warn {warning}")
    if c.errors:
        print(f"\nFAIL: {len(c.errors)} problem(s)")
        for error in c.errors:
            print(f"- {error}")
        return 1
    print(f"\nPASS: {len(c.notes)} doc claim(s) checked, configs agree")
    return 0


if __name__ == "__main__":
    sys.exit(main())
