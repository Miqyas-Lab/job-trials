#!/usr/bin/env python3
"""Self-test for scripts/mac_fit_report.py (Job Trial #2 Tier A Mac 'fit' step).

    python3 scripts/test_mac_fit.py

The logs below are the real lines of llama-server (build 7df8b87, Metal) on a Mac mini M4 with 32 GB, Jais 3 7B at the
stage-2 window, 11 Dec 2026: at the default log level the memory report is absent; with -lv 4 it is present, and the
GPU limit is given only by the device line. Prints "all mac fit tests passed" or the first failure (exit 1).
"""
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mac_fit_report as m  # noqa: E402

DEFAULT_LEVEL = """0.04.051.321 I srv  llama_server: initializing ...
0.04.051.336 I cmn  common_param: common_params_print_info: verbosity = 3 (adjust with the `-lv N` CLI arg)
0.04.053.432 I srv    load_model: loading model 'models/gpu/Jais-3-7B-Q4_K_M.gguf'
0.05.213.176 I srv    load_model: initializing, n_slots = 1, n_ctx_slot = 32768, kv_unified = 'false'
0.05.220.779 I srv  server_run_i: model loaded
0.05.220.780 I srv  server_on_li: listening on http://127.0.0.1:8080
0.07.254.542 I srv    operator(): operator(): cleaning up before exit...
"""
LV4 = """0.00.049.366 I cmn  common_param:   - MTL0    : Apple M4 (25559 MiB, 25558 MiB free)
0.00.283.795 I print_info: max token length      = 1024
0.00.487.437 I load_tensors:   CPU_Mapped model buffer size =   550.69 MiB
0.00.487.439 I load_tensors:  MTL0_Mapped model buffer size =   803.10 MiB
0.00.487.439 I load_tensors:  MTL0_Mapped model buffer size =  3968.44 MiB
0.00.490.441 I ggml_metal_init: found device: Apple M4
0.00.490.534 I llama_context:        CPU  output buffer size =     0.96 MiB
0.00.734.634 I llama_kv_cache:       MTL0 KV buffer size =  4608.00 MiB
0.00.747.539 I sched_reserve:       MTL0 compute buffer size =   226.36 MiB
0.00.747.541 I sched_reserve:        CPU compute buffer size =    64.02 MiB
"""
OLD_STYLE = """ggml_metal_device_init: recommendedMaxWorkingSetSize  = 26800.60 MB
load_tensors:  Metal_Mapped model buffer size =  4771.54 MiB
llama_kv_cache:      Metal KV buffer size =  4608.00 MiB
"""
TOO_BIG = """0.00.049.366 I cmn  common_param:   - MTL0    : Apple M4 (25559 MiB, 25558 MiB free)
0.00.487.439 I load_tensors:  MTL0_Mapped model buffer size = 16000.00 MiB
0.00.734.634 I llama_kv_cache:       MTL0 KV buffer size = 10240.00 MiB
"""


def check(cond, msg):
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def main():
    v = m.verdict("jais3-7b", LV4, "0", "32768", "x.log")
    check(v.startswith("FIT jais3-7b: fits at window 32768: 9380 MiB of a 25559 MiB working-set limit (device 25559 MiB)"), v)
    check("weights 4772 MiB + context cache 4608 MiB" in v and "CPU_Mapped model buffer size 551" in v, v)
    v = m.verdict("jais3-7b", DEFAULT_LEVEL, "0", "32768", "x.log")
    check(v.startswith("FIT jais3-7b: could not read the memory report (server started)"), v)
    v = m.verdict("x", OLD_STYLE, "0", "32768", "x.log")
    check(v.startswith("FIT x: fits at window 32768: 9380 MiB of a 25559 MiB working-set limit (recommendedMaxWorkingSetSize 26800.60 MB)"), v)
    v = m.verdict("fanar-2-27b", TOO_BIG, "0", "32768", "x.log")
    check(v.startswith("FIT fanar-2-27b: DOES NOT FIT at window 32768: 26240 MiB > working-set limit 25559 MiB"), v)
    v = m.verdict("x", "", "1", "32768", "x.log")
    check("server did not start" in v, v)
    with tempfile.TemporaryDirectory() as d:   # the command line, as run_jt02_mac.sh calls it
        log = os.path.join(d, "s.log")
        open(log, "w", encoding="utf-8").write(LV4)
        out = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "mac_fit_report.py"),
                              "jais3-7b", log, "0", "32768"], capture_output=True, text=True).stdout
        check(out.startswith("FIT jais3-7b: fits at window 32768: 9380 MiB"), out)
    sh = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_jt02_mac.sh"), encoding="utf-8").read()
    check('start_server "$b" "$gguf" "$win" "$tpl" "$log" "-lv 4"' in sh, "fit must start the server with -lv 4")
    check('python3 scripts/mac_fit_report.py "$key" "$log" "$up" "$win"' in sh, "fit must call mac_fit_report.py")
    check(sh.count('"-lv 4"') == 1, "only the fit step raises the log level")
    check('start_server "$b" "$gguf" "$win" "$tpl" "$OUT/$key-run-server.log" ||' in sh, "the timed run starts the server unchanged")
    print("all mac fit tests passed")


if __name__ == "__main__":
    main()
