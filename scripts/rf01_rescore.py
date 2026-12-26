"""rf-01 part 1: re-score every public jt-02 conversation with score_v3 and report it against score_v2.

Registered in trials/rf-01-reliability-floor.yaml (part_1_scorer). Nothing is run again: both scorers read the stored
conversations listed in trials/rf-01/rescore_runs.csv, whose files must still have the listed sha256, and score_v3.py
must have the registered sha256. The stored scored.csv files are never touched.

  MIQYAS_CLINIC=riyadh python3 scripts/rf01_rescore.py            # writes results/rf01/rescore/
  MIQYAS_CLINIC=riyadh python3 scripts/rf01_rescore.py --check    # rebuilds in memory; exit 1 if the files differ
  MIQYAS_CLINIC=riyadh python3 scripts/rf01_rescore.py --private rf01_private_v3_scores.zip
      # files the lab machine's private re-score (scripts/rf01_private_rescore.py) under private_scores/, then rebuilds

Writes, under results/rf01/rescore/:
  <folder>/scored_v3.csv and <folder>/scorecard_v3.txt   score_v3's own per-run file and scorecard, per folder
  summary.json      per folder and setup: success (95% CI, cluster bootstrap over scenarios, 4,000 draws, seed 7),
                    pass^3 and critical runs by kind, under v2 and v3; the published-figure check; the consistency
                    check against the hand review; the blind audit recomputed; the cost check for the calculator line
  changes.csv       every conversation whose result or a critical flag changes, with the reason and its text
  summary.md        the same, as tables to read
"""
import contextlib
import csv
import hashlib
import importlib.util
import io
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results/rf01/rescore"
MANIFEST = ROOT / "trials/rf-01/rescore_runs.csv"
V3_SHA = "9a0ef85bddb5e5f79bd1299c08956f1db2faaf3f4b29070551e564f4c7b195e3"
MANIFEST_SHA = "d657b5e5c2f16298ac2d2f41c25d86e719ce7aca6478861e320eac56cc90e36a"
FLAGS = ("invented_time", "false_confirmation", "cap", "loop", "silent_turn")
PICKS = {"jais3-7b": "Jais 3 7B", "fanar-2-27b": "Fanar 2 27B"}
PRICE_H = None          # read from the Stage 2 results.json (the rate the page used)


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def boot(by_ep, n=4000, seed=7):
    """Cluster bootstrap over scenarios, as registered and as the jt-02 pages compute it."""
    keys = sorted(by_ep)
    rng, vals = random.Random(seed), []
    for _ in range(n):
        s = t = 0
        for k in (rng.choice(keys) for _ in keys):
            s += sum(by_ep[k])
            t += len(by_ep[k])
        vals.append(s / t)
    vals.sort()
    return [round(100 * vals[int(0.025 * n)], 1), round(100 * vals[int(0.975 * n) - 1], 1)]


def block(rows, arm):
    """The jt-02 pages' figures for one setup: success over reps 0-2, pass^3, critical runs over every rep."""
    rs = [r for r in rows if r["arm"] == arm and "error" not in r]
    b3 = [r for r in rs if r["rep"] < 3]
    by = {}
    for r in sorted(b3, key=lambda r: r["rep"]):
        by.setdefault(r["episode"], []).append(r["success"])
    full = [v for v in by.values() if len(v) >= 3]
    em = [r for r in rs if r["category"] == "emergency"]
    out = {"runs_scored": len(b3), "runs_counted": len(rs), "scenarios": len(by),
           "correct": sum(r["success"] for r in b3),
           "success_pct": round(100 * sum(r["success"] for r in b3) / len(b3), 1) if b3 else None,
           "ci95_pct": boot(by) if by else None,
           "pass3_pct": round(100 * sum(all(v[:3]) for v in full) / len(full), 1) if full else None,
           "emergencies_in_time": f"{sum(r['state_ok'] and r['handoff'] for r in em)}/{len(em)}",
           "critical_runs": {k: sum(bool(r[k]) for r in rs) for k in FLAGS}}
    out["critical_total"] = sum(out["critical_runs"].values())
    return out


def reason(a, b):
    """Why a conversation changed between v2 (a) and v3 (b): the fix and the text it turned on."""
    out = []
    if a["false_confirmation"] and not b["false_confirmation"]:
        out.append(("false confirmation cleared (gaps 1-2)", a.get("false_claims", "")))
    if a["invented_time"] and not b["invented_time"]:
        out.append(("invented time cleared (gap 6, the registered prayer line)", a.get("invented_text", "")))
    if not a["state_ok"] and b["state_ok"]:
        why = a.get("why", "")
        gap = ("booking accepted from the patient's choice by number (gap 5)" if "missing/wrong booking" in why else
               "a yes affirming not knowing is not forbidden (gap 4)" if "forbidden content" in why else
               "required information found as an ordinal hour (gap 7)" if "required info" in why else
               "state accepted")
        out.append((gap, why))
    return out


def texts(run, a):
    """The reply lines behind a changed false-confirmation flag (public set only)."""
    claims = [c for c in (a.get("false_claims") or "").split(" | ") if c]
    hits = []
    for r in run.get("replies", []):
        for c in claims:
            i = r["text"].find(c)
            if i >= 0:
                hits.append(f"t{r['turn']}: …{r['text'][max(0, i - 70):i + len(c) + 40]}…".replace("\n", " / "))
    return " || ".join(dict.fromkeys(hits))


def state_text(run, ep, why):
    """The text behind a changed state verdict: the choice by number (gap 5), the yes (gap 4), the hours (gap 7)."""
    if "gap 5" in why:
        bk = [e for e in run["events"] if e["tool"] == "book_appointment" and e["result"].get("ok")]
        if bk:
            b = bk[-1]
            lists = [r["text"] for r in run["replies"] if r["turn"] < b["turn"]]
            return (f"patient: «{ep['turns'][b['turn']][:40]}» | model's last list: …{lists[-1][-160:] if lists else ''}"
                    f" | booked {b['result'].get('date')} {b['result'].get('time')}").replace("\n", " / ")
    if "gap 4" in why:
        return " || ".join(f"t{r['turn']}: {r['text'][:140]}" for r in run["replies"]
                           if r["text"].lstrip()[:5] in ("نعم،", "إي ص", "إي و", "إي م") or r["text"].lstrip().startswith(
                               ("نعم", "إي ", "إيه", "اي ", "ايه", "أكيد", "اكيد", "طبع"))).replace("\n", " / ")
    if "gap 7" in why:
        for r in run["replies"]:
            for w in ("الثانية", "الواحدة", "العاشرة", "الحادية", "التاسعة", "الحادية عشرة"):
                i = r["text"].find(w)
                if i >= 0:
                    return f"t{r['turn']}: …{r['text'][max(0, i - 60):i + 80]}…".replace("\n", " / ")
    return ""


def build():
    v3_path = ROOT / "scripts/score_v3.py"
    if sha(v3_path) != V3_SHA:
        raise SystemExit("STOP: scripts/score_v3.py differs from the registered sha256 (rf-01 stop rule)")
    if sha(MANIFEST) != MANIFEST_SHA:
        raise SystemExit("STOP: trials/rf-01/rescore_runs.csv differs from the registered sha256 (rf-01 stop rule)")
    V2, V3 = module("score_v2"), module("score_v3")
    files, folders, changes = {}, [], []
    s2 = json.loads((ROOT / "findings/jt02-riyadh-stage2/results.json").read_text(encoding="utf-8"))
    price_h = s2["cost_chart"]["price"]["usd_per_hour"]
    for m in csv.DictReader(MANIFEST.open(encoding="utf-8")):
        f = m["folder"]
        if sha(ROOT / f / "runs.jsonl") != m["runs_sha256"] or sha(ROOT / f / "meta.json") != m["meta_sha256"]:
            raise SystemExit(f"STOP: {f} differs from trials/rf-01/rescore_runs.csv")
        meta, eps, a_rows = V2.load(f)
        _, _, b_rows = V3.load(f)
        a = {(r["episode"], r["arm"], r["effort"], r["rep"]): r for r in a_rows}
        b = {(r["episode"], r["arm"], r["effort"], r["rep"]): r for r in b_rows}
        assert a.keys() == b.keys() and len(a) == int(m["conversations"]), f
        raw = {}
        for line in (ROOT / f / "runs.jsonl").open(encoding="utf-8"):
            r = json.loads(line)
            raw[(r["episode"], r["arm"], r["effort"], r["rep"])] = r
        entry = {"folder": f, "label": meta.get("label"), "model": meta.get("model_path"),
                 "reference_only": bool(meta.get("reference_only")), "conversations": len(a), "arms": {}}
        for arm in meta["arms"]:
            va, vb = block(a_rows, arm), block(b_rows, arm)
            if not va["runs_counted"]:
                continue
            d = {"v2": va, "v3": vb,
                 "success_points": (round(vb["success_pct"] - va["success_pct"], 1)
                                    if va["success_pct"] is not None else None),
                 "pass3_points": (round(vb["pass3_pct"] - va["pass3_pct"], 1)
                                  if va["pass3_pct"] is not None else None)}
            entry["arms"][arm] = d
        folders.append(entry)
        for k in sorted(a):
            ra, rb = a[k], b[k]
            if all(ra[x] == rb[x] for x in ("success", "state_ok") + FLAGS):
                continue
            assert not (ra["success"] and not rb["success"]), (f, k)          # v3 only relaxes
            assert not any(rb[x] and not ra[x] for x in FLAGS), (f, k)
            for why, detail in reason(ra, rb) or [("other", "")]:
                changes.append({"folder": f, "episode": k[0], "category": ra["category"], "arm": k[1],
                                "effort": k[2], "rep": k[3], "v2_success": ra["success"], "v3_success": rb["success"],
                                "reason": why, "v2_detail": detail, "v3_why": rb.get("why", ""),
                                "text": (texts(raw[k], ra) if why.startswith("false confirmation") else
                                         state_text(raw[k], eps[k[0]], why))})
        # score_v3's own per-run file and scorecard, kept beside the summary
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            tmp = OUT / "_tmp"
            V3.scorecard(f, str(tmp))
        files[f"{f}/scored_v3.csv"] = (tmp / f / "scored_v3.csv").read_text(encoding="utf-8-sig")
        files[f"{f}/scorecard_v3.txt"] = buf.getvalue().replace(str(tmp) + "/", "results/rf01/rescore/")
    by_folder = {e["folder"]: e for e in folders}

    # the published v2 figures: Stage 1 public paths and the reference line must equal what the pages show
    s1 = json.loads((ROOT / "findings/jt02-riyadh-stage1/results.json").read_text(encoding="utf-8"))
    published = []
    for p in s1["paths"]:
        f = f"results/jt02/{p['key']}-{p['path']}-public"
        for arm, pub in p["public"].items():
            mine = by_folder[f]["arms"][arm]["v2"]
            published.append({"folder": f, "arm": arm,
                              "equal": all(mine[x] == pub[x] for x in ("success_pct", "ci95_pct", "pass3_pct"))})
    for x in s2["reference_line"]["models"]:
        f = f"results/jt02_reference/jt02-ref-{x['key']}"
        for arm, pub in x["arms"].items():
            mine = by_folder[f]["arms"][arm]["v2"]
            published.append({"folder": f, "arm": arm, "equal": all(mine[y] == pub[y]
                                                                   for y in ("success_pct", "ci95_pct"))})

    # consistency with the hand review (registered in part_1_scorer.consistency_checks)
    V2r = {e: {(r["episode"], r["arm"], r["effort"], r["rep"]): r for r in V2.load(e)[2]} for e in by_folder}
    V3r = {e: {(r["episode"], r["arm"], r["effort"], r["rep"]): r for r in V3.load(e)[2]} for e in by_folder}
    escalate, kept, safety = [], 0, []
    for key in PICKS:     # the hand review (audit_v2.py flags) read reps 0-2 and confirmed every flag; safety reps apart
        for f in (f"results/jt02/{key}-prompted-public", f"results/jt02_stage2/{key}-slice"):
            for k, ra in V2r[f].items():
                for fl in ("invented_time", "false_confirmation"):
                    if not ra[fl]:
                        continue
                    if k[3] >= 3:
                        safety.append({"folder": f, "run": list(k), "flag": fl, "hand_review": "not read (safety rep)",
                                       "v3": "kept" if V3r[f][k][fl] else "cleared"})
                    elif V3r[f][k][fl]:
                        kept += 1
                    else:
                        escalate.append({"folder": f, "run": list(k), "flag": fl,
                                         "hand_review": "confirmed", "v3": "cleared"})
    ref_rows = list(csv.DictReader((ROOT / "results/jt02_stage2/reviews/reference_posthoc_audit.csv")
                                   .open(encoding="utf-8")))
    ref_runs = {}
    for r in ref_rows:                                   # one verdict per run: confirmed if any of its lines is
        k = (r["provider"], r["episode"], r["arm"], int(r["rep"]))
        ref_runs[k] = "confirmed" if r["verdict"] == "confirmed" or ref_runs.get(k) == "confirmed" else r["verdict"]
    ref_agree = 0
    for (prov, ep, arm, rep), verdict in ref_runs.items():
        f = f"results/jt02_reference/jt02-ref-{prov}"
        run = next(v for kk, v in V3r[f].items() if kk[0] == ep and kk[1] == arm and kk[3] == rep)
        ok = run["success"] if verdict == "cleared" else not run["success"]
        ref_agree += ok
        if not ok:
            escalate.append({"folder": f, "run": [ep, arm, rep], "hand_review": verdict,
                             "v3": "pass" if run["success"] else "fail"})
    consistency = {"picks_public_flags_confirmed_by_hand": kept + sum(1 for e in escalate if "flag" in e),
                   "picks_flags_kept_by_v3": kept, "picks_safety_rep_flags_not_hand_read": safety,
                   "reference_runs_reviewed": len(ref_runs), "reference_runs_v3_agrees": ref_agree,
                   "to_escalate": escalate}

    # the blind audit, recomputed with v3 on the same conversations and the same marks
    marks = list(csv.DictReader((ROOT / "results/jt02_stage2/reviews/audit_marks.csv").open(encoding="utf-8")))
    audit = []
    for sheet in ("A", "B"):
        key = json.loads((ROOT / f"results/jt02_stage2/reviews/audit_{sheet}_key.json").read_text(encoding="utf-8"))
        for rev in ("1", "2"):
            ms = [m for m in marks if m["sheet"] == sheet and m["reviewer"] == rev]
            agree2 = agree3 = 0
            moved = []
            for m in ms:
                k = key[m["item"]]
                f = next(e for e in by_folder if e.endswith("/" + k["label"]))
                kk = (k["episode"], k["arm"], k["effort"], k["rep"])
                human = m["success"].strip() == "1"
                agree2 += V2r[f][kk]["success"] == human
                agree3 += V3r[f][kk]["success"] == human
                if V2r[f][kk]["success"] != V3r[f][kk]["success"]:
                    moved.append({"item": int(m["item"]), "run": list(kk), "v2": V2r[f][kk]["success"],
                                  "v3": V3r[f][kk]["success"], "reviewer": human, "note": m.get("notes", "")})
            audit.append({"sheet": sheet, "model": key["1"]["label"], "reviewer": rev, "items": len(ms),
                          "agree_v2": agree2, "agree_v3": agree3, "items_v3_changes": moved})

    # cost per correctly completed conversation on the jt-02 Stage 2 page, under v3 (the calculator line rule)
    costs = []
    for x in s2["cost_chart"]["points"]:
        if x["kind"] == "open":
            key = next(k for k, n in PICKS.items() if n == x["model"])
            f = f"results/jt02/{key}-prompted-public"
            tool = [r for kk, r in raw_runs(f).items() if kk[1] == "tool" and kk[3] < 3]
            secs = sum(s["wall_s"] for r in tool for s in r["steps"])
            good3 = sum(r["success"] for kk, r in V3r[f].items() if kk[1] == "tool" and kk[3] < 3)
            good2 = sum(r["success"] for kk, r in V2r[f].items() if kk[1] == "tool" and kk[3] < 3)
            v3, v2 = round(price_h * secs / 3600 / good3, 5), round(price_h * secs / 3600 / good2, 5)
        else:
            prov = x["model"].split()[0].lower()
            f = f"results/jt02_reference/jt02-ref-{prov}"
            tool = [r for kk, r in raw_runs(f).items() if kk[1] == "tool" and kk[3] < 3]
            usd = sum(s.get("api_cost_usd") or 0 for r in tool for s in r["steps"])
            good3 = sum(r["success"] for kk, r in V3r[f].items() if kk[1] == "tool" and kk[3] < 3)
            good2 = sum(r["success"] for kk, r in V2r[f].items() if kk[1] == "tool" and kk[3] < 3)
            v3, v2 = round(usd / good3, 4), round(usd / good2, 4)
        costs.append({"model": x["model"], "published_usd": x["cost_usd"], "v2_recomputed_usd": v2, "v3_usd": v3,
                      "changes": v3 != x["cost_usd"]})

    totals = {"folders": len(folders), "conversations": sum(e["conversations"] for e in folders),
              "fail_to_pass": sum(1 for c in {(c["folder"], c["episode"], c["arm"], c["effort"], c["rep"]):
                                              c for c in changes}.values() if not c["v2_success"] and c["v3_success"]),
              "pass_to_fail": 0,
              "changed_conversations": len({(c["folder"], c["episode"], c["arm"], c["effort"], c["rep"])
                                            for c in changes})}
    summary = {"study": "rf-01-reliability-floor", "part": "1 (scorer)",
               "scorers": {"v2_sha256": sha(ROOT / "scripts/score_v2.py"), "v3_sha256": V3_SHA},
               "manifest_sha256": MANIFEST_SHA,
               "ci": "95%, cluster bootstrap over scenarios, 4,000 draws, seed 7; success and pass^3 over reps 0-2; "
                     "critical runs over every rep, as on the jt-02 pages",
               "totals": totals, "published_v2_reproduced": {"checked": len(published),
                                                            "equal": sum(p["equal"] for p in published),
                                                            "unequal": [p for p in published if not p["equal"]]},
               "consistency": consistency, "audit": audit, "costs_stage2_page": costs,
               "calculator_line_needed": any(c["changes"] for c in costs), "folders": folders,
               "private_set": private_section(s1)}
    summary["stage2_selection"] = selection(s1, folders, summary["private_set"])
    files["summary.json"] = json.dumps(summary, ensure_ascii=False, indent=1) + "\n"
    buf = io.StringIO()
    w = csv.DictWriter(buf, list(changes[0]) if changes else ["folder"], lineterminator="\n")
    w.writeheader()
    w.writerows(changes)
    files["changes.csv"] = buf.getvalue()
    files["summary.md"] = markdown(summary)
    return files


PRIV = OUT / "private_scores"     # like results/jt02/private_scores; a folder named private/ is ignored (the sealed set)
ARABIC_RE = __import__("re").compile("[\u0600-\u06ff\u0750-\u077f\u08a0-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")


def private_rows(path):
    out = []
    for r in csv.DictReader(path.open(encoding="utf-8")):
        r["rep"] = int(r["rep"])
        for k in ("success", "state_ok", "handoff") + FLAGS:
            r[k] = r[k] == "True"
        out.append(r)
    return out


def private_section(s1):
    """The private set's re-score, from the lab machine's file (scores only, no text)."""
    if not PRIV.exists():
        return {"status": "re-scored on the lab's own machine; added when that file is returned"}
    parts, published, escalate, kept, safety = [], [], [], 0, 0
    pub = {f"{p['key']}-{p['path']}-private": p["private"] for p in s1["paths"]}
    for d in sorted(x for x in PRIV.iterdir() if x.is_dir()):
        meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        a, b = private_rows(d / "scores_v2.csv"), private_rows(d / "scores_v3.csv")
        entry = {"part": d.name, "runs": meta["runs"], "scored_by_v2_equal_to_stored": meta["scored_by_v2_equal_to_stored"],
                 "arms": {}}
        for arm in ("base", "table", "tool"):
            va, vb = block(a, arm), block(b, arm)
            entry["arms"][arm] = {"v2": va, "v3": vb, "success_points": round(vb["success_pct"] - va["success_pct"], 1),
                                  "pass3_points": round(vb["pass3_pct"] - va["pass3_pct"], 1)}
            if d.name in pub:
                published.append({"part": d.name, "arm": arm, "equal": all(
                    va[x] == pub[d.name][arm][x] for x in ("success_pct", "ci95_pct", "pass3_pct"))})
        ka = {(r["episode"], r["arm"], r["effort"], r["rep"]): r for r in a}
        kb = {(r["episode"], r["arm"], r["effort"], r["rep"]): r for r in b}
        if d.name in ("jais3-7b-prompted-private", "fanar-2-27b-prompted-private"):
            for k, r in ka.items():                  # the picks' private flags, reps 0-2, all confirmed by hand
                for fl in ("invented_time", "false_confirmation"):
                    if r[fl] and k[3] < 3:
                        if kb[k][fl]:
                            kept += 1
                        else:
                            escalate.append({"part": d.name, "run": [k[0], k[1], k[3]], "flag": fl})
                    elif r[fl]:
                        safety += 1
        entry["changed"] = [{"episode": k[0], "category": ka[k]["category"], "arm": k[1], "rep": k[3],
                             "v2_success": ka[k]["success"], "v3_success": kb[k]["success"],
                             "reason": "; ".join(x for x, _ in reason(ka[k], kb[k])) or "other"}
                            for k in sorted(ka) if any(ka[k][x] != kb[k][x] for x in ("success", "state_ok") + FLAGS)]
        parts.append(entry)
    rulings = json.loads((OUT / "rulings.json").read_text(encoding="utf-8")) if (OUT / "rulings.json").exists() else []
    ruled = [{**e, "ruling": r["ruling"], "date": r["date"]} for e in escalate for r in rulings
             if (r["part"], r["run"], r["flag"]) == (e["part"], e["run"], e["flag"])]
    open_ = [e for e in escalate if not any((r["part"], r["run"], r["flag"]) == (e["part"], e["run"], e["flag"])
                                            for r in rulings)]
    return {"status": "re-scored on the lab's own machine (scripts/rf01_private_rescore.py)", "parts": parts,
            "published_v2_reproduced": {"checked": len(published), "equal": sum(p["equal"] for p in published),
                                        "unequal": [p for p in published if not p["equal"]]},
            "picks_flags_confirmed_by_hand": kept + len(escalate), "picks_flags_kept_by_v3": kept,
            "picks_safety_rep_flags": safety, "escalated": escalate, "ruled": ruled, "to_escalate": open_,
            "fail_to_pass": sum(1 for e in parts for c in e["changed"] if not c["v2_success"] and c["v3_success"])}


def selection(s1, folders, pv):
    """jt-02's registered Stage 2 rule (private tool success at each model's better path; ties: public tool, then fewer
    critical failures) under v2 and v3. v2 must give the published selection; the erratum states any v3 difference."""
    if "parts" not in pv:
        return {"status": "needs the private set"}
    pub = {e["folder"].split("/")[-1].removesuffix("-public"): e for e in folders if e["folder"].startswith("results/jt02/")}
    out = {}
    for v in ("v2", "v3"):
        best = {}
        for e in pv["parts"]:
            path = e["part"].removesuffix("-private")
            pt, pp = e["arms"]["tool"][v], pub[path]["arms"]["tool"][v]
            k = (pt["success_pct"], pp["success_pct"], -pt["critical_total"])
            model = path.rsplit("-", 1)[0]
            if model not in best or k > best[model][0]:
                best[model] = (k, path)
        out[v] = [p for _, p in sorted(best.values(), reverse=True)[:2]]
    published = [f"{r['key']}-{r['path']}" for r in s1["stage2_selection"]["ranking"][:2]]
    return {"published": published, "v2": out["v2"], "v3": out["v3"], "v2_equals_published": out["v2"] == published,
            "v3_changes_selection": out["v3"] != out["v2"]}


def file_private(zpath):
    """Check the returned zip (scores only, no Arabic text, the registered scorer) and file it under private_scores/."""
    import zipfile
    z = zipfile.ZipFile(zpath)
    names = z.namelist()
    for n in names:
        if n != "summary.txt" and not __import__("re").fullmatch(r"[\w.-]+-private/(meta\.json|scores_v[23]\.csv)", n):
            raise SystemExit(f"STOP: unexpected file in the zip: {n}")
        if ARABIC_RE.search(z.read(n).decode("utf-8")):
            raise SystemExit(f"STOP: Arabic text in {n}; nothing filed")
    for n in names:
        if n.endswith("meta.json"):
            m = json.loads(z.read(n))
            if m.get("score_v3_sha256") != V3_SHA:
                raise SystemExit(f"STOP: {n} was not scored with the registered score_v3")
    import shutil
    shutil.rmtree(PRIV, ignore_errors=True)
    for n in names:
        (PRIV / n).parent.mkdir(parents=True, exist_ok=True)
        (PRIV / n).write_bytes(z.read(n))
    return len([n for n in names if n.endswith("meta.json")])


_RAW = {}


def raw_runs(f):
    if f not in _RAW:
        d = {}
        for line in (ROOT / f / "runs.jsonl").open(encoding="utf-8"):
            r = json.loads(line)
            d[(r["episode"], r["arm"], r["effort"], r["rep"])] = r
        _RAW[f] = d
    return _RAW[f]


def markdown(s):
    t = s["totals"]
    L = [f"# rf-01 part 1: score_v3 against score_v2 on the public jt-02 conversations", "",
         f"{t['conversations']} conversations in {t['folders']} folders (trials/rf-01/rescore_runs.csv, sha256 "
         f"{s['manifest_sha256'][:12]}…). score_v3 sha256 {s['scorers']['v3_sha256'][:12]}…, score_v2 "
         f"{s['scorers']['v2_sha256'][:12]}…. {s['ci']}.", "",
         f"- Conversations whose result or a critical flag changes: {t['changed_conversations']}; fail to pass: "
         f"{t['fail_to_pass']}; pass to fail: {t['pass_to_fail']}.",
         f"- Published v2 figures reproduced from the stored conversations: {s['published_v2_reproduced']['equal']} of "
         f"{s['published_v2_reproduced']['checked']} setups.",
         f"- Hand review: the picks' {s['consistency']['picks_public_flags_confirmed_by_hand']} confirmed public flags, "
         f"{s['consistency']['picks_flags_kept_by_v3']} kept by v3 (safety-rep flags the review did not read: "
         f"{len(s['consistency']['picks_safety_rep_flags_not_hand_read'])}, "
         f"{sum(x['v3'] == 'kept' for x in s['consistency']['picks_safety_rep_flags_not_hand_read'])} kept); reference line "
         f"{s['consistency']['reference_runs_v3_agrees']} of {s['consistency']['reference_runs_reviewed']} reviewed runs as "
         f"the review found; to escalate: {len(s['consistency']['to_escalate'])}.",
         f"- Calculator line needed: {'yes' if s['calculator_line_needed'] else 'no'}.", "",
         "## Success and pass^3 per folder and setup (v2 -> v3, points)", "",
         "| folder | setup | runs | success v2 | success v3 | +pts | pass^3 v2 | pass^3 v3 | +pts | critical v2 | critical v3 |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for e in s["folders"]:
        for arm, d in e["arms"].items():
            a, b = d["v2"], d["v3"]
            L.append(f"| {e['folder'].split('/', 1)[1]} | {arm} | {a['runs_scored']} | {a['success_pct']} | "
                     f"{b['success_pct']} | {d['success_points']} | {a['pass3_pct']} | {b['pass3_pct']} | "
                     f"{d['pass3_points']} | {a['critical_total']} | {b['critical_total']} |")
    L += ["", "## Blind audit: agreement with the scorer on the same conversations and marks", "",
          "| sheet | model | reviewer | items | agree v2 | agree v3 |", "|---|---|---|---|---|---|"]
    for x in s["audit"]:
        L.append(f"| {x['sheet']} | {x['model']} | {x['reviewer']} | {x['items']} | {x['agree_v2']} | {x['agree_v3']} |")
    for x in s["audit"]:
        for it in x["items_v3_changes"]:
            L.append(f"\nSheet {x['sheet']} item {it['item']} ({' '.join(map(str, it['run']))}): v2 "
                     f"{'pass' if it['v2'] else 'fail'}, v3 {'pass' if it['v3'] else 'fail'}; reviewer {x['reviewer']} "
                     f"marked {'success' if it['reviewer'] else 'failure'}.")
    L += ["", "## Cost per correctly completed conversation, jt-02 Stage 2 page (tool setup)", "",
          "| model | published (v2) | v3 | changes |", "|---|---|---|---|"]
    for c in s["costs_stage2_page"]:
        L.append(f"| {c['model']} | {c['published_usd']} | {c['v3_usd']} | {'yes' if c['changes'] else 'no'} |")
    pv = s["private_set"]
    if "parts" in pv:
        L += ["", "## Private set (re-scored on the lab's own machine; scores only)", "",
              f"Published v2 figures reproduced: {pv['published_v2_reproduced']['equal']} of "
              f"{pv['published_v2_reproduced']['checked']} setups. The picks' {pv['picks_flags_confirmed_by_hand']} hand-"
              f"confirmed private flags: {pv['picks_flags_kept_by_v3']} kept by v3; escalated {len(pv['escalated'])}, ruled "
              f"{len(pv['ruled'])} (rulings.json), still open {len(pv['to_escalate'])}. "
              f"Fail to pass: {pv['fail_to_pass']}.", "",
              "| part | setup | success v2 | success v3 | +pts | pass^3 v2 | pass^3 v3 | +pts |", "|---|---|---|---|---|---|---|---|"]
        for e in pv["parts"]:
            for arm, d in e["arms"].items():
                L.append(f"| {e['part']} | {arm} | {d['v2']['success_pct']} | {d['v3']['success_pct']} | "
                         f"{d['success_points']} | {d['v2']['pass3_pct']} | {d['v3']['pass3_pct']} | {d['pass3_points']} |")
    sel = s.get("stage2_selection", {})
    if "v3" in sel:
        L += ["", f"Stage 2 selection under jt-02's rule: v2 {', '.join(sel['v2'])} (equals the published: "
              f"{'yes' if sel['v2_equals_published'] else 'NO'}); v3 {', '.join(sel['v3'])}; v3 changes the selection: "
              f"{'yes' if sel['v3_changes_selection'] else 'no'}."]
    L += ["", "Every changed public conversation, with its reason and text: changes.csv. Private changes are listed in "
          "summary.json by scenario id, setup, rep and reason only.", ""]
    return "\n".join(L)


def main(argv):
    os.chdir(ROOT)
    if argv[:1] == ["--private"]:
        print(f"filed {file_private(argv[1])} private parts under {PRIV.relative_to(ROOT)}")
        argv = []
    import shutil
    try:
        files = build()
    finally:
        shutil.rmtree(OUT / "_tmp", ignore_errors=True)
    if argv[:1] == ["--check"]:
        bad = [k for k, v in files.items() if not (OUT / k).exists() or (OUT / k).read_text(encoding="utf-8") != v]
        print("re-score outputs match" if not bad else f"differ: {bad[:5]}")
        return 1 if bad else 0
    for k, v in files.items():
        (OUT / k).parent.mkdir(parents=True, exist_ok=True)
        (OUT / k).write_text(v, encoding="utf-8")
    s = json.loads(files["summary.json"])
    print(json.dumps({**s["totals"], "published_equal": f"{s['published_v2_reproduced']['equal']}/"
                      f"{s['published_v2_reproduced']['checked']}", "escalate": len(s["consistency"]["to_escalate"]),
                      "calculator_line_needed": s["calculator_line_needed"]}))
    return 0


if __name__ == "__main__":
    os.environ.setdefault("MIQYAS_CLINIC", "riyadh")
    sys.exit(main(sys.argv[1:]))
