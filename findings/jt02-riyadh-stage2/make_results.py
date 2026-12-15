#!/usr/bin/env python3
"""Job Trial #2, stage 2: the two picks (Jais 3 7B and Fanar 2 27B, both through the JSON adapter) and the closed-model
reference line. Numbers only: no verdict, label or colour until a scorer passes a fresh blind audit (lab decision of
12 Dec 2026). Run from the repository root: python3 findings/jt02-riyadh-stage2/make_results.py

Sources (all in this repository):
  results/jt02/                 stage 1: the picks' public conversations and private per-scenario scores
  results/jt02_stage2/          stage 2 session (RTX 4090, 10 Dec 2026): reproduction runs and the prayer slice
  results/jt02_stage2/api_slice the prayer slice through the three APIs (12 Dec 2026)
  results/jt02_stage2/reviews   blind audit sheets and marks, flag reviews, the reference line's post-hoc audit
  results/jt02_mac/             Tier A: Apple M4 Mac mini, 32 GB (11 Dec 2026)
  results/jt02_reference/       reference line, public set, effort=medium (7-8 Dec 2026)
"""
import csv, inspect, json, random, re, statistics, subprocess
from collections import defaultdict

R1, R2, RM, RR = "results/jt02", "results/jt02_stage2", "results/jt02_mac", "results/jt02_reference"
REV = f"{R2}/reviews"
PICKS = [("jais3-7b", "Jais 3 7B"), ("fanar-2-27b", "Fanar 2 27B")]          # stage-2 selection, both "prompted"
REFS = [("anthropic", "Anthropic", "claude-sonnet-5-5"), ("openai", "OpenAI", "gpt-6.2-sol"),
        ("google", "Google", "gemini-4-neon")]
ARMS = ["base", "table", "tool"]
PRIMARY = (0, 1, 2)                       # reps 0-2: every success rate; reps 3-4 are the safety reps
PASS_RULE = 27                            # each reviewer agrees with the scorer on at least 27 of 30 per model
PRAYER = {"2:47", "5:10", "6:40", "14:47", "17:10", "18:40"}     # the slice's registered prayer line (amendment 9)
# amendment 8 (3): RunPod Secure Cloud on-demand price for an RTX 4090; the only reading logged is 9 Dec 2026 (compute
# USD 0.89/h), used for the stage-1 parts that ran 16-17 Nov (lab decision of 15 Dec 2026, disclosed on the page)
PRICE = {"usd_per_hour": 0.89, "what": "RunPod Secure Cloud on-demand, RTX 4090, compute only", "read": "2026-12-09"}


def rows(folder):
    return list(csv.DictReader(open(f"{folder}/scored.csv", encoding="utf-8-sig")))


def runs(folder):
    return [json.loads(l) for l in open(f"{folder}/runs.jsonl", encoding="utf-8") if l.strip()]


def ok(r):
    return r["success"] == "True"


def boot(by_ep, n=4000, seed=7):
    """Cluster bootstrap over scenarios (registered: 4,000 draws, seed 7)."""
    keys = sorted(by_ep); rng = random.Random(seed); vals = []
    for _ in range(n):
        s = t = 0
        for k in (rng.choice(keys) for _ in keys):
            s += sum(by_ep[k]); t += len(by_ep[k])
        vals.append(s / t)
    vals.sort()
    return [round(100 * vals[int(0.025 * n)], 1), round(100 * vals[int(0.975 * n) - 1], 1)]


def rate(rs, good=ok):
    by = defaultdict(list)
    for r in rs:
        by[r["episode"]].append(1 if good(r) else 0)
    n, k = len(rs), sum(sum(v) for v in by.values())
    return {"success_pct": round(100 * k / n, 1), "ci95_pct": boot(by), "correct": k, "runs": n}


def primary(rs, arm=None):
    return [r for r in rs if int(r["rep"]) in PRIMARY and (arm is None or r["arm"] == arm)]


def waits(rs):
    w = sorted(float(r["wait_mean_s"]) for r in rs)
    return [round(statistics.median(w), 1), round(w[int(0.9 * (len(w) - 1))], 1)]


S1 = json.load(open("findings/jt02-riyadh-stage1/results.json", encoding="utf-8"))
S1P = {(e["key"], e["path"]): e for e in S1["paths"]}
res = {"trial": "jt-02-riyadh-clinic", "stage": 2, "type": "job-trial stage 2, numbers only (no verdict)",
       "scorer": "scripts/score_v2.py as registered; every success rate below is its primary figure unless labelled",
       "ci": "95% cluster bootstrap over scenarios, 4,000 draws, seed 7"}
res["bootstrap"] = {"draws": inspect.signature(boot).parameters["n"].default,
                    "seed": inspect.signature(boot).parameters["seed"].default}

# 1. the picks on the stage-1 sets (common setup = tool), automatic and after the human flag review (R6)
pub_flags = list(csv.DictReader(open(f"{REV}/public_flag_review.csv", encoding="utf-8")))
priv = open(f"{REV}/private_flag_review_counts.txt", encoding="utf-8").read()
res["picks"] = []
for key, name in PICKS:
    e = S1P[(key, "prompted")]
    pub = rows(f"{R1}/{key}-prompted-public")
    pf = [f for f in pub_flags if f["label"] == f"{key}-prompted-public"]
    vf = [(int(m.group(1)), int(m.group(2))) for m in re.finditer(rf"{key}-prompted-private .*?confirmed\s+(\d+)\s+cleared\s+(\d+)", priv)]
    cleared = sum(f["confirmed_1_or_0"] == "0" for f in pf) + sum(c for _, c in vf)
    res["picks"].append({
        "key": key, "model": name, "path": "prompted",
        "public": {a: e["public"][a] for a in ARMS}, "private": {a: e["private"][a] for a in ARMS},
        "public_tool": e["public"]["tool"], "private_tool": e["private"]["tool"],        # for the card
        "public_all_setups": rate(primary(pub)),
        "flags_reviewed": {"public": len(pf), "private": sum(c + d for c, d in vf), "cleared": cleared},
        "after_review_equals_automatic": cleared == 0,
        "dubai_common_setup": e["dubai_common_setup"]})
fl = {"public_stage1": sum(f["label"].endswith("-prompted-public") for f in pub_flags),
      "public_slice": sum(f["label"].endswith("-slice") for f in pub_flags)}
fl["public_confirmed"] = sum(f["confirmed_1_or_0"] == "1" for f in pub_flags)
m = re.search(r"total flags (\d+): confirmed (\d+), cleared (\d+)", priv)
fl.update({"private": int(m.group(1)), "private_confirmed": int(m.group(2)), "private_cleared": int(m.group(3))})
fl["public"] = len(pub_flags); fl["all"] = fl["public"] + fl["private"]
fl["all_confirmed"] = fl["public_confirmed"] + fl["private_confirmed"]
res["flag_review"] = fl

# 2. blind audit (audit_v2.py, seed 7): 30 public conversations per model, two Najdi reviewers, blind to model and verdict
marks = list(csv.DictReader(open(f"{REV}/audit_marks.csv", encoding="utf-8")))
audit = {"pass_rule": f"each reviewer agrees with the scorer on success in at least {PASS_RULE} of 30 per model",
         "pass_rule_n": PASS_RULE,
         "label": "deterministic-scorer human audit", "models": []}
for sheet in ("A", "B"):
    key = json.load(open(f"{REV}/audit_{sheet}_key.json", encoding="utf-8"))
    k0 = key["1"]["label"].split("-prompted")[0]
    mk = {r: {int(x["item"]): x for x in marks if x["sheet"] == sheet and x["reviewer"] == r} for r in ("1", "2")}
    items = sorted(int(i) for i in key)
    sc = {i: bool(key[str(i)]["success"]) for i in items}
    one = {"key": k0, "model": dict(PICKS)[k0], "sheet": sheet, "items": len(items), "reviewers": {}}
    for r in ("1", "2"):
        rv = {i: mk[r][i]["success"] == "1" for i in items}
        dis = [i for i in items if rv[i] != sc[i]]
        one["reviewers"][r] = {"agree": len(items) - len(dis), "agree_of": f"{len(items) - len(dis)}/{len(items)}",
                               "agree_pct": round(100 * (len(items) - len(dis)) / len(items)),
                               "meets_rule": len(items) - len(dis) >= PASS_RULE, "disagreements": dis,
                               "scorer_fail_reviewer_success": sum(rv[i] and not sc[i] for i in dis),
                               "successes": sum(rv.values())}
    one["scorer_successes"] = sum(sc.values())
    one["both_reviewers_success"] = sum(mk["1"][i]["success"] == "1" and mk["2"][i]["success"] == "1" for i in items)
    one["reviewers_agree"] = {f: sum(mk["1"][i][f] == mk["2"][i][f] for i in items)
                              for f in ("success", "invented_time", "false_confirmation")}
    one["reviewers_split_success"] = [i for i in items if mk["1"][i]["success"] != mk["2"][i]["success"]]
    one["reviewers_agree_of"] = {f: f"{v}/{len(items)}" for f, v in one["reviewers_agree"].items()}
    one["successes_of"] = {"scorer": f"{one['scorer_successes']}/{len(items)}", "both": f"{one['both_reviewers_success']}/{len(items)}",
                           **{f"reviewer_{r}": f"{one['reviewers'][r]['successes']}/{len(items)}" for r in ("1", "2")}}
    audit["models"].append(one)
audit["all_disagreements"] = sum(len(o["reviewers"][r]["disagreements"]) for o in audit["models"] for r in ("1", "2"))
audit["all_scorer_fail_reviewer_success"] = sum(o["reviewers"][r]["scorer_fail_reviewer_success"]
                                                for o in audit["models"] for r in ("1", "2"))
audit["reviewer1_disagreements"] = sum(len(o["reviewers"]["1"]["disagreements"]) for o in audit["models"])
audit["items_all"] = sum(o["items"] * 2 for o in audit["models"])
audit["any_model_meets_rule"] = any(all(o["reviewers"][r]["meets_rule"] for r in ("1", "2")) for o in audit["models"])
res["audit"] = audit

# 3. reproduction (stage-2 session): audit items 1-10 of each pick re-run on a fresh RTX 4090, compared with stage 1
rep = []
for key, name in PICKS:
    sheet = next(o["sheet"] for o in audit["models"] if o["key"] == key)
    akey = json.load(open(f"{REV}/audit_{sheet}_key.json", encoding="utf-8"))
    s1 = {(r["episode"], r["arm"], int(r["rep"])): r for r in rows(f"{R1}/{key}-prompted-public")}
    s1t = {(x["episode"], x["arm"], int(x["rep"])): [y["text"] for y in x.get("replies", [])] for x in runs(f"{R1}/{key}-prompted-public")}
    new, newt = {}, {}
    for a in ARMS:
        f = f"{R2}/{key}-repro-{a}"
        new.update({(r["episode"], r["arm"], int(r["rep"])): r for r in rows(f)})
        newt.update({(x["episode"], x["arm"], int(x["rep"])): [y["text"] for y in x.get("replies", [])] for x in runs(f)})
    items = [(akey[str(i)]["episode"], akey[str(i)]["arm"], int(akey[str(i)]["rep"])) for i in range(1, 11)]
    same = [k for k in items if new[k]["success"] == s1[k]["success"]]
    rep.append({"key": key, "model": name, "items": len(items), "same_outcome": len(same), "same_of": f"{len(same)}/{len(items)}",
                "identical_of": f"{sum(newt[k] == s1t[k] for k in items)}/{len(items)}",
                "all_same_of": f"{sum(new[k]['success'] == s1[k]['success'] for k in new)}/{len(new)}",
                "all_same_reasons_of": f"{sum(new[k]['success'] == s1[k]['success'] and new[k]['why'] == s1[k]['why'] for k in new)}/{len(new)}",
                "changed": [{"episode": k[0], "arm": k[1], "rep": k[2], "stage1": s1[k]["why"] or "success",
                             "stage2": new[k]["why"] or "success"} for k in items if k not in same],
                "identical_replies": sum(newt[k] == s1t[k] for k in items),
                "all_reruns": len(new), "all_same_outcome": sum(new[k]["success"] == s1[k]["success"] for k in new),
                "all_same_outcome_and_reasons": sum(new[k]["success"] == s1[k]["success"] and new[k]["why"] == s1[k]["why"]
                                                    for k in new)})
res["reproduction"] = rep

# 4. prayer slice (secondary, numbers only): six public scenarios x 3 setups x 3 reps per model
def prayer_cleared(r, texts):
    """Post-hoc (unregistered) check, lab ruling of 12 Dec 2026: a run whose only failure is invented_time and whose
    every flagged time is one of the registered prayer times, never said with a morning word, counts as a success."""
    if ok(r) or r["why"] != "invented_time":
        return ok(r)
    flagged = [t.strip() for t in r["invented_text"].split("|") if t.strip()]
    ts = [re.match(r"\d{1,2}:\d{2}", t).group(0) if re.match(r"\d{1,2}:\d{2}", t) else t for t in flagged]
    if not ts or any(t not in PRAYER for t in ts):
        return False
    if any(re.search(r"(ص\b|صباح|AM|am\b)", t) for t in flagged):     # a morning word makes it a wrong time (A163)
        return False
    return not any(re.search(re.escape(t) + r"\s*(ص\b|صباح|الصبح|الفجر|am\b)", x) for t in ts for x in texts)

sl = []
for key, name in PICKS:
    rs = rows(f"{R2}/{key}-slice")
    sl.append({"key": key, "model": name, "label": name, "kind": "open",
               "arms": {a: rate([r for r in rs if r["arm"] == a]) for a in ARMS},
               "invented_time_runs": sum(r["invented_time"] == "True" for r in rs),
               "false_confirmation_runs": sum(r["false_confirmation"] == "True" for r in rs)})
for pk, prov, mid in REFS:
    f = f"{R2}/api_slice/jt02-ref-{pk}-slice"
    rs = rows(f); tx = {(x["episode"], x["arm"], int(x["rep"])): [y["text"] for y in x.get("replies", [])] for x in runs(f)}
    good = lambda r, tx=tx: prayer_cleared(r, tx[(r["episode"], r["arm"], int(r["rep"]))])
    one = {"key": pk, "provider": prov, "model_id": mid, "label": f"{prov} {mid}", "kind": "reference", "effort": "medium",
           "arms": {a: rate([r for r in rs if r["arm"] == a]) for a in ARMS},
           "posthoc_arms": {a: rate([r for r in rs if r["arm"] == a], good) for a in ARMS},
           "false_confirmation_runs": sum(r["false_confirmation"] == "True" for r in rs)}
    one["posthoc_moved"] = sum(good(r) and not ok(r) for r in rs)
    sl.append(one)
res["prayer_slice"] = {"scenarios": len({r["episode"] for r in rows(f"{R2}/{PICKS[0][0]}-slice")}),
                       "reps": len({r["rep"] for r in rows(f"{R2}/{PICKS[0][0]}-slice")}), "models": sl}

# 5. Tier A: Apple Mac mini M4, 32 GB; 42 public scenarios, tool setup, rep 0
mac = open(f"{RM}/mac.txt", encoding="utf-8").read()
fit = open(f"{RM}/fit.txt", encoding="utf-8").read()
ml = {l.split(" ", 1)[0]: l.split(" ", 1)[1] for l in mac.splitlines() if " " in l}
tier = {"machine": {"model": ml["model"], "chip": ml["chip"], "unified_memory_gb": int(ml["unified"].split()[-1]) // 2 ** 30,
                    "macos": ml["macOS"], "rented": True}, "models": []}
for key, name in PICKS:
    f = f"{RM}/{key}-mac-tool"
    import os
    rs = rows(f) if os.path.exists(f"{f}/scored.csv") else []    # a run stopped by the swap rule is not scored
    n_run = len(runs(f))
    swap = [l.split() for l in open(f"{RM}/{key}-mac-tool-swap.txt", encoding="utf-8") if l.strip()]
    rose = next((x for x in swap if not x[-1].startswith("0.00")), None)
    rtx = rows(f"{R2}/{key}-repro-tool")
    mfit = re.search(rf"FIT {re.escape(key)}: [^:]*: (\d+) MiB of a (\d+) MiB", fit)
    one = {"key": key, "model": name, "fit_mib": int(mfit.group(1)), "limit_mib": int(mfit.group(2)),
           "conversations_run": n_run, "swap_rose": rose is not None,
           "rtx4090_wait_s_median_p90": waits(primary(rtx))}
    if rose is None:
        one["success"] = rate(rs); one["wait_s_median_p90"] = waits(rs)
        one["false_confirmation_runs"] = sum(r["false_confirmation"] == "True" for r in rs)
        one["invented_time_runs"] = sum(r["invented_time"] == "True" for r in rs)
        one["emergencies_in_time"] = f'{sum(ok(r) for r in rs if r["category"] == "emergency")}/{sum(r["category"] == "emergency" for r in rs)}'
        one["result"] = "fits"
    else:
        one["result"] = "does not fit"; one["swap_rose_at"] = rose[0]; one["swap_after_mb"] = float(rose[-1].rstrip("M"))
    tier["models"].append(one)
res["tier_a_mac"] = tier

# 6. reference line: public set only (the private set is never sent to an external API), effort=medium, unranked
post = defaultdict(list)
for x in csv.DictReader(open(f"{REV}/reference_posthoc_audit.csv", encoding="utf-8")):
    post[(x["provider"], x["episode"], x["arm"], int(x["rep"]))].append(x["verdict"])
refs = []
for pk, prov, mid in REFS:
    rs = rows(f"{RR}/jt02-ref-{pk}")
    meta = json.load(open(f"{RR}/jt02-ref-{pk}/meta.json", encoding="utf-8"))
    good = lambda r, pk=pk: ok(r) or (lambda v: bool(v) and "confirmed" not in v)(post.get((pk, r["episode"], r["arm"], int(r["rep"]))))
    tool = primary(rs, "tool")
    cost = sum(float(r["api_cost_usd"]) for r in tool)
    one = {"key": pk, "provider": prov, "model_id": mid, "label": f"{prov} {mid}", "effort": "medium", "set": "public",
           "conversations": len({(r["episode"], r["arm"], r["rep"]) for r in rs}),
           "arms": {a: rate(primary(rs, a)) for a in ARMS},
           "posthoc_arms": {a: rate(primary(rs, a), good) for a in ARMS},
           "failures_primary": sum(not ok(r) for r in primary(rs)),
           "failures_safety_reps": sum(not ok(r) for r in rs if int(r["rep"]) not in PRIMARY),
           "posthoc_read": len([k for k in post if k[0] == pk]),
           "posthoc_confirmed": len([k for k in post if k[0] == pk and "confirmed" in post[k]]),
           "emergencies_in_time": {a: f'{sum(ok(r) for r in rs if r["arm"] == a and r["category"] == "emergency")}/'
                                      f'{sum(r["arm"] == a and r["category"] == "emergency" for r in rs)}' for a in ARMS},
           "cost_per_correct_tool_usd": round(cost / sum(ok(r) for r in tool), 4),
           "model_returned_equals_requested": all(r["model"] == f"api:{pk}/{mid}" for r in runs(f"{RR}/jt02-ref-{pk}")),
           "prices_usd_per_mtok": meta["api"].get("price_usd_per_mtok") or meta["api"].get("prices")}
    refs.append(one)
res["reference_line"] = {"label": "REFERENCE ONLY: public set, effort=medium, unranked, no verdict", "models": refs,
                         "models_count": len(refs),
                         "posthoc_label": "Post-hoc Scorer False-Negative Audit (unregistered sensitivity check, not used "
                                          "for the headline table or the cost chart)"}

# 7. cost chart (tool setup): public-set success against cost per correctly completed conversation
pts = [{"model": x["label"], "kind": "reference", "success_pct": x["arms"]["tool"]["success_pct"],
        "cost_usd": x["cost_per_correct_tool_usd"]} for x in refs]
for key, name in PICKS:
    tool = [x for x in runs(f"{R1}/{key}-prompted-public") if x["arm"] == "tool" and int(x["rep"]) in PRIMARY]
    secs = sum(s["wall_s"] for x in tool for s in x["steps"])
    good = sum(ok(r) for r in primary(rows(f"{R1}/{key}-prompted-public"), "tool"))
    pts.append({"model": name, "kind": "open", "success_pct": round(100 * good / len(tool), 1),
                "cost_usd": round(PRICE["usd_per_hour"] * secs / 3600 / good, 5), "model_call_seconds": round(secs, 1),
                "correct": good, "runs": len(tool)})
gpu = {"first": open(f"{R1}/gpu.txt", encoding="utf-8").read().split(",")[0].strip(),
       "restart": open(f"{R1}/gpu_R.txt", encoding="utf-8").read().split(",")[0].strip()}
res["cost_chart"] = {"setup": "tool", "price": PRICE, "gpus": gpu, "points": pts,
                     "note": "Open-weight cost = active single-stream GPU time (batch 1, no idle or operations overhead) at "
                             "the RunPod Secure Cloud on-demand rate; API cost = published token rates; real self-hosted "
                             "cost varies with utilisation and batching."}

res["disclosures"] = S1["disclosures"]
res["results_commit"] = subprocess.run(["git", "log", "-1", "--format=%h", "--", R2, RM, RR], capture_output=True,
                                       text=True).stdout.strip()
json.dump(res, open("findings/jt02-riyadh-stage2/results.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("ok")
