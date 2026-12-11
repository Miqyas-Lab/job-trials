#!/usr/bin/env python3
"""Job Trial #2 stage 2, Tier A Mac: the 'fit' verdict for one model from llama-server's own memory report.

    python3 scripts/mac_fit_report.py <key> <server log> <server exit code> <window>

Called by scripts/run_jt02_mac.sh fit, which starts llama-server with -lv 4: at the default log level (3) the builds
7df8b87 and 9c9074e print no memory report. Read from the log:
  - the GPU working-set limit: llama.cpp's device line "MTL0 : <chip> (<total> MiB, <free> MiB free)", or, in builds
    that print it, "recommendedMaxWorkingSetSize = <n> MB" (MB = 10^6 bytes; converted to MiB);
  - the GPU (Metal / MTL) buffers: model weights and the context (KV) cache, in MiB.
Weights plus context cache above the limit: "DOES NOT FIT" (the model is not run). Python 3.9 compatible (macOS).
"""
import re
import sys

DEVICE = re.compile(r"\b(?:MTL|Metal)\d*\s*:\s*[^(\n]*\(\s*([0-9.]+)\s*MiB,\s*[0-9.]+\s*MiB free\)")
RECOMMENDED = re.compile(r"recommendedMaxWorkingSetSize\s*=\s*([0-9.]+)\s*MB")
BUFFER = re.compile(r"^(.*?buffer size)\s*=\s*([0-9.]+)\s*MiB", re.M)


def limit_mib(text):
    """(limit in MiB, how it was read) or (0.0, None)."""
    rec = RECOMMENDED.findall(text)
    if rec:
        return float(rec[-1]) * 1e6 / 1048576, f"recommendedMaxWorkingSetSize {rec[-1]} MB"
    dev = DEVICE.findall(text)
    if dev:
        return float(dev[0]), f"device {dev[0]} MiB"
    return 0.0, None


def buffers(text):
    out = []
    for m in BUFFER.finditer(text):
        name = m.group(1).split(":")[-1].strip()
        out.append((name, float(m.group(2))))
    return out


def verdict(key, text, up, win, log):
    lim, src = limit_mib(text)
    bufs = buffers(text)
    gpu = [(n, v) for n, v in bufs if "Metal" in n or "MTL" in n]
    weights = sum(v for n, v in gpu if "model buffer" in n)
    cache = sum(v for n, v in gpu if "KV buffer" in n)
    compute = sum(v for n, v in gpu if "compute buffer" in n)
    detail = (f"weights {weights:.0f} MiB + context cache {cache:.0f} MiB (compute {compute:.0f} MiB); "
              + "; ".join(f"{n} {v:.0f}" for n, v in bufs))
    if not src or not weights or not cache:
        return (f"FIT {key}: could not read the memory report (server {'started' if up == '0' else 'did not start'}); "
                f"not run; see {log}")
    if weights + cache > lim:
        return (f"FIT {key}: DOES NOT FIT at window {win}: {weights + cache:.0f} MiB > working-set limit {lim:.0f} MiB "
                f"({src}) ({detail})")
    return f"FIT {key}: fits at window {win}: {weights + cache:.0f} MiB of a {lim:.0f} MiB working-set limit ({src}) ({detail})"


def main(argv):
    if len(argv) != 5:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    key, log, up, win = argv[1:]
    text = open(log, encoding="utf-8", errors="replace").read()
    print(verdict(key, text, up, win, log))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
