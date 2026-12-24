#!/usr/bin/env python3
"""Stops Strata before the GPU runs out of VRAM and freezes the desktop.

On 2026-12-12 a ~105k-token Strata context pushed the 8 GB RTX 3070 to 0 MiB free.
nvidia-drm could no longer allocate display memory, KWin froze, and the PC had to be
power-cycled (239k `Failed to allocate NVKMS memory` errors in 2.5 minutes).
This polls free VRAM every 5 s and stops strata.service when the card is starved,
which frees ~5 GiB and keeps the desktop alive.

  strata/vram-guard.py                run the guard (what the service does)
  strata/vram-guard.py --check        print free VRAM and the thresholds, then exit
  strata/vram-guard.py --simulate 300 dry-run the decision for a fake free-VRAM value
"""
import argparse
import ctypes as C
import os
import subprocess
import sys
import time

STOP_MIB = 400     # below this the display is at risk; stop strata
WARN_MIB = 600     # log/notify once when the card gets this tight
STOP_SAMPLES = 2   # consecutive polls below STOP_MIB before acting
INTERVAL_S = 5

nvml = C.CDLL("libnvidia-ml.so.1")


class NvmlMemory(C.Structure):
    _fields_ = [("total", C.c_ulonglong), ("free", C.c_ulonglong), ("used", C.c_ulonglong)]


def free_mib():
    handle = C.c_void_p()
    if nvml.nvmlDeviceGetHandleByIndex_v2(0, C.byref(handle)) != 0:
        raise RuntimeError("no NVIDIA GPU handle")
    mem = NvmlMemory()
    rc = nvml.nvmlDeviceGetMemoryInfo(handle, C.byref(mem))
    if rc != 0:
        raise RuntimeError(f"nvmlDeviceGetMemoryInfo failed ({rc})")
    return mem.free / 1024 / 1024


def strata_active():
    out = subprocess.run(
        ["systemctl", "--user", "is-active", "strata"],
        capture_output=True, text=True, check=False,
    )
    return out.stdout.strip() == "active"


def notify(title, body, urgency="normal"):
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    subprocess.run(["notify-send", "-u", urgency, "-a", "VRAM guard", title, body], check=False)


def log(msg):
    print(msg, flush=True)


def stop_strata(free):
    log(f"stopping strata: {free:.0f} MiB of VRAM free")
    rc = subprocess.run(["systemctl", "--user", "stop", "strata"], check=False).returncode
    if rc == 0:
        notify(
            "Stopped Strata to protect the display",
            f"Only {free:.0f} MiB of VRAM was free. Restart with: systemctl --user start strata "
            "(and start a fresh thread - a huge context is what filled the card).",
            "critical",
        )
        log("strata stopped")
    else:
        log(f"systemctl stop strata failed ({rc})")


def main():
    ap = argparse.ArgumentParser(description="Stop Strata when free VRAM gets too low for the desktop.")
    ap.add_argument("--check", action="store_true", help="print free VRAM and thresholds, then exit")
    ap.add_argument("--simulate", type=float, metavar="MIB", help="dry-run the decision for fake free VRAM")
    a = ap.parse_args()
    nvml.nvmlInit_v2()
    if a.check:
        free = free_mib()
        print(f"{free:.0f} MiB free, warn {WARN_MIB}, stop {STOP_MIB} below for {STOP_SAMPLES} polls, "
              f"strata {'active' if strata_active() else 'inactive'}")
        return
    if a.simulate is not None:
        simulated = a.simulate
        if simulated < STOP_MIB:
            print(f"would stop strata at {simulated:.0f} MiB free "
                  f"(after {STOP_SAMPLES} polls of {INTERVAL_S} s)")
        elif simulated < WARN_MIB:
            print(f"would warn at {simulated:.0f} MiB free, no stop")
        else:
            print(f"no action at {simulated:.0f} MiB free")
        return

    log(f"vram-guard: warn below {WARN_MIB} MiB, stop strata below {STOP_MIB} MiB "
        f"for {STOP_SAMPLES} polls ({STOP_SAMPLES * INTERVAL_S} s)")
    starved = 0
    warned = False
    last_idle = 0.0

    while True:
        try:
            free = free_mib()
        except Exception as exc:  # driver restart, GPU gone
            log(f"reading VRAM failed: {exc}")
            time.sleep(INTERVAL_S)
            continue

        if free < STOP_MIB:
            starved += 1
            log(f"{free:.0f} MiB free ({starved}/{STOP_SAMPLES} to stop)")
            if starved >= STOP_SAMPLES:
                if strata_active():
                    stop_strata(free)
                    last_idle = 0.0
                elif time.monotonic() - last_idle > 600:
                    log("strata already stopped, nothing to free")
                    last_idle = time.monotonic()
                starved = 0
                warned = False
        else:
            starved = 0
            if free < WARN_MIB and not warned:
                warned = True
                log(f"warn: {free:.0f} MiB of VRAM free")
                notify("VRAM is nearly full",
                       f"{free:.0f} MiB free. A longer context can starve the display.", "normal")
            elif free >= WARN_MIB:
                warned = False

        time.sleep(INTERVAL_S)


main()

if __name__ == "__main__":
    main()
