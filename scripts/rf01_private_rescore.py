#!/usr/bin/env python3
"""Miqyas · rf-01 part 1 on the private set: re-score the encrypted jt-02 private results with score_v3, on the lab's
own machine. No internet, no AI system. Registered in trials/rf-01-reliability-floor.yaml (part_1_scorer.private_set).

    python3 rf01_private_rescore.py riyadh_private_test.jsonl.age jt02_private_results_R.tar.gz.age [more .tar.gz.age]

Put this file, score_v2.py and score_v3.py in one folder (the kit), with the encrypted files beside them or named by path.
It asks once for the lab's private key (the AGE-SECRET-KEY- line from the password manager): not shown, not saved, used
only here. The sealed scenarios and the conversations are opened in memory only; nothing with their text is written.
Both scorers score every conversation; score_v2's result is checked against the score stored at run time.
It writes rf01_private_v3_scores.zip next to this file: per part, both scorers' tables of numbers and labels (any value
with Arabic text is dropped and counted), and summary.txt with counts, scenario ids and reasons only. Send that zip.
"""
import csv
import getpass
import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import tarfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PRIVATE_SHA = "18742b54a902e0f5f35e1954f41d804e419fad6974ad4a92fe8f0a0168d4509f"    # jt-02, the sealed private set
V2_SHA = "9dadf028cf3604935379f8f6a467d8037f2de3916784566c6126d61382a789aa"
V3_SHA = "9a0ef85bddb5e5f79bd1299c08956f1db2faaf3f4b29070551e564f4c7b195e3"        # rf-01, registered
ARABIC = re.compile("[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
KEEP_COLS = ["episode", "arm", "category", "effort", "rep", "success", "state_ok", "handoff", "handoff_turn",
             "false_confirmation", "invented_time", "cap", "loop", "silent_turn", "said_handoff_no_call",
             "booked_unverified", "n_booked", "n_cancelled", "n_steps", "n_turns", "gen_tokens", "tool_errors_bad_args",
             "unknown_tool", "used_find_date", "wait_mean_s", "wait_max_s", "why"]
KEEP_META = ["label", "mode", "clinic_site", "model_path", "episodes_file", "split", "arms", "efforts", "reps",
             "safety_reps", "n_predict", "max_steps"]
FLAGS = ("invented_time", "false_confirmation", "cap", "loop", "silent_turn")
EXPECTED_PARTS = 14


def sha_file(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def scorer(name, want):
    p = os.path.join(HERE, f"{name}.py")
    if not os.path.exists(p):
        sys.exit(f"{name}.py is missing: put it in this folder (it comes with the kit).")
    if sha_file(p) != want:
        sys.exit(f"STOP: {name}.py is not the registered file (sha256 differs). Nothing was opened.")
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def reason(a, b):
    out = []
    if a["false_confirmation"] and not b["false_confirmation"]:
        out.append("false confirmation cleared (gaps 1-2)")
    if a["invented_time"] and not b["invented_time"]:
        out.append("invented time cleared (gap 6)")
    if not a["state_ok"] and b["state_ok"]:
        why = a.get("why", "")
        out.append("booking accepted from a choice by number (gap 5)" if "missing/wrong booking" in why else
                   "a yes affirming not knowing (gap 4)" if "forbidden content" in why else
                   "required information as an ordinal hour (gap 7)" if "required info" in why else "state accepted")
    return "; ".join(out) or "other"


def table(rows):
    buf, dropped = io.StringIO(), 0
    w = csv.DictWriter(buf, fieldnames=KEEP_COLS, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        rr = {}
        for c in KEEP_COLS:
            v = r.get(c, "")
            if isinstance(v, str) and ARABIC.search(v):
                v, dropped = "", dropped + 1
            rr[c] = v
        w.writerow(rr)
    return buf.getvalue(), dropped


def main(argv):
    try:
        from pyrage import decrypt, x25519
    except ImportError:
        sys.exit("Missing a package. Run once:  python3 -m pip install --user pyrage")
    if len(argv) < 3:
        sys.exit(__doc__)
    missing = [a for a in argv[1:] if not os.path.exists(a)]
    if missing:                                      # name the file, so the fix is obvious (found on the Mac, 26 Dec)
        sys.exit("Not found in " + os.getcwd() + ":\n  " + "\n  ".join(missing) + "\nPut each file in this folder "
                 "(drag it in Finder), or give its full path, then run the same command again. Files here now:\n  "
                 + "\n  ".join(sorted(f for f in os.listdir(".") if not f.startswith("."))))
    os.environ["MIQYAS_CLINIC"] = "riyadh"           # the private set is the Riyadh clinic; read when the scorers load
    V2, V3 = scorer("score_v2", V2_SHA), scorer("score_v3", V3_SHA)
    key = getpass.getpass("Paste the AGE-SECRET-KEY line (hidden), then Enter: ").strip()
    try:
        ident = x25519.Identity.from_str(key)
        plain = [decrypt(open(a, "rb").read(), [ident]) for a in argv[1:]]
    except Exception:
        sys.exit("Could not open a file with that key (wrong key, or the line was not pasted whole).")
    del key, ident
    if hashlib.sha256(plain[0]).hexdigest() != PRIVATE_SHA:
        sys.exit("STOP: the first file is not the registered private set (sha256 differs). Nothing was written.")
    eps = {}
    for line in plain[0].decode("utf-8").splitlines():
        if line.strip():
            e = json.loads(line)
            eps[e["id"]] = e
    parts, seen = {}, []
    for raw in plain[1:]:
        tar = tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz")
        here = {}
        for m in tar.getmembers():
            bits = m.name.split("/")
            if len(bits) == 3 and m.isfile():
                here.setdefault(bits[1], {})[bits[2]] = tar.extractfile(m).read()
        for part, f in here.items():
            if part in parts:
                seen.append(part)                    # the first archive given keeps the part
                continue
            parts[part] = f
    out_path = os.path.join(HERE, "rf01_private_v3_scores.zip")
    dropped, lines, n_parts = 0, [], 0
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for part in sorted(parts):
            f = parts[part]
            if not {"meta.json", "runs.jsonl"} <= set(f):
                lines.append(f"{part}: INCOMPLETE (no meta.json or runs.jsonl), not included")
                continue
            meta = json.loads(f["meta.json"])
            if meta.get("clinic_site") != "riyadh" or meta.get("split") != "test":
                lines.append(f"{part}: not a Riyadh test part (site {meta.get('clinic_site')}), not included")
                continue
            latest = {}
            for line in f["runs.jsonl"].decode("utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    latest[(r["episode"], r["arm"], r["effort"], r["rep"])] = r
            missing = sorted({k[0] for k in latest if k[0] not in eps})
            if missing:
                lines.append(f"{part}: scenarios not in the private set ({len(missing)}), not included")
                continue
            extra = V3.addendum_times(meta)
            a = {k: V2.score_run(eps[r["episode"]], r) for k, r in latest.items()}
            b = {k: V3.score_run(eps[r["episode"]], r, extra) for k, r in latest.items()}
            same = None
            if "scored.csv" in f:
                stored = {(r["episode"], r["arm"], r["effort"], int(r["rep"])): r
                          for r in csv.DictReader(io.StringIO(f["scored.csv"].decode("utf-8-sig")))}
                same = sum(k in stored and all(str(a[k][x]) == stored[k][x] for x in ("success",) + FLAGS)
                           for k in a)
            if any(a[k]["success"] and not b[k]["success"] for k in a) or \
                    any(b[k][x] and not a[k][x] for k in a for x in FLAGS):
                sys.exit(f"STOP: in {part} score_v3 fails or flags a conversation score_v2 does not. Nothing more "
                         "was written. Tell Claude the part name only.")
            t2, d2 = table(list(a.values()))
            t3, d3 = table(list(b.values()))
            dropped += d2 + d3
            keep = {k: meta.get(k) for k in KEEP_META}
            keep.update(runs=len(latest), scored_by_v2_equal_to_stored=same,
                        private_set_sha256=PRIVATE_SHA, score_v3_sha256=V3_SHA)
            if ARABIC.search(json.dumps(keep, ensure_ascii=False)):
                sys.exit("STOP: unexpected Arabic text in a part's settings; nothing more written. Tell Claude the "
                         "part name only.")
            z.writestr(f"{part}/meta.json", json.dumps(keep, indent=1))
            z.writestr(f"{part}/scores_v2.csv", t2)
            z.writestr(f"{part}/scores_v3.csv", t3)
            changed = [(k, reason(a[k], b[k])) for k in sorted(a)
                       if any(a[k][x] != b[k][x] for x in ("success", "state_ok") + FLAGS)]
            b3 = [k for k in a if k[3] < 3]
            lines.append(f"{part}: {len(latest)} runs; score_v2 equal to stored {same}/{len(latest)}; success reps 0-2 "
                         f"v2 {sum(a[k]['success'] for k in b3)}/{len(b3)}, v3 {sum(b[k]['success'] for k in b3)}"
                         f"/{len(b3)}; changed {len(changed)}")
            lines += [f"    {k[0]} {a[k]['category']} {k[1]} rep {k[3]}: {why}" for k, why in changed]
            n_parts += 1
        summary = ("\n".join(lines) + f"\nparts {n_parts} of {EXPECTED_PARTS} expected; parts found twice (first kept): "
                   f"{', '.join(seen) or 'none'}; values with Arabic text dropped: {dropped}\n")
        if ARABIC.search(summary):
            sys.exit("STOP: unexpected Arabic text in the summary; tell Claude. Nothing to send.")
        z.writestr("summary.txt", summary)
    del plain, parts
    print(summary + f"Written: {out_path}\nSend Claude only rf01_private_v3_scores.zip and the lines above.")


if __name__ == "__main__":
    main(sys.argv)
