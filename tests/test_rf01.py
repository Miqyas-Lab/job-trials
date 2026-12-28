"""rf-01 registration: the trial file's pins match the files, the re-score list matches the results on disk, and the
fresh reps of part 2 use seeds no earlier jt-02 run used, while every earlier run's plan is unchanged."""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
TRIAL = ROOT / "trials/rf-01-reliability-floor.yaml"
os.environ.setdefault("MIQYAS_CLINIC", "riyadh")
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("run_v2", ROOT / "scripts/run_v2.py")
RUN = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RUN)


def sha(p):
    return hashlib.sha256((ROOT / p).read_bytes()).hexdigest()


def public_test_episodes():
    eps = [json.loads(line) for line in (ROOT / "corpus/frontdesk_riyadh.jsonl").open(encoding="utf-8")]
    return [e for e in eps if e["split"] == "test"]


def test_default_plan_is_unchanged():
    eps, arms, efforts = public_test_episodes(), ["base", "table", "tool"], ["low"]
    old = [(e, arm, eff, r) for r in range(3 + 2) for e in eps for arm in arms for eff in efforts
           if (r < 3 or e["category"] in RUN.SAFETY)]                     # the formula every jt-02 run used
    assert RUN.plan_runs(eps, arms, efforts, 3, 2) == old
    assert len(old) == 432                                                 # 42 x 3 x 3 + 9 safety scenarios x 3 x 2


def test_fresh_reps_are_5_to_8_and_504_per_model():
    eps = public_test_episodes()
    plan = RUN.plan_runs(eps, ["base", "table", "tool"], ["low"], 4, 0, rep_start=5)
    assert len(plan) == 504 and {r for *_, r in plan} == {5, 6, 7, 8}
    assert len(RUN.plan_runs(eps, ["tool"], ["medium"], 4, 0, rep_start=5)) == 168       # the reference line


def test_fresh_seeds_never_repeat_an_earlier_run():
    # seed = 1000 + 100 x rep + step; a conversation has at most MAX_STEPS steps per patient turn
    eps = [json.loads(line) for line in (ROOT / "corpus/frontdesk_riyadh.jsonl").open(encoding="utf-8")]
    eps += [json.loads(line) for line in (ROOT / "corpus/frontdesk_riyadh_prayer.jsonl").open(encoding="utf-8")]
    most = RUN.MAX_STEPS * max(len(e["turns"]) for e in eps)
    assert most < 100
    on_disk = max(len(json.loads(line).get("steps") or [])
                  for p in (ROOT / "results").rglob("runs.jsonl") if str(p.relative_to(ROOT)).startswith("results/jt02")
                  for line in p.open(encoding="utf-8"))
    assert on_disk <= most
    used = {1000 + 100 * rep + g for rep in range(5) for g in range(most)}
    fresh = {1000 + 100 * rep + g for rep in range(5, 9) for g in range(most)}
    assert not used & fresh and min(fresh) == 1500 and max(fresh) < 1900


def test_rescore_list_matches_the_results():
    r = subprocess.run([sys.executable, "scripts/rf01_manifest.py", "--check"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout
    rows = list(__import__("csv").DictReader((ROOT / "trials/rf-01/rescore_runs.csv").open(encoding="utf-8")))
    assert len(rows) == 30
    assert sum(int(x["conversations"]) for x in rows) == 7715 and sum(int(x["file_lines"]) for x in rows) == 7723


def test_trial_file_pins():
    d = yaml.safe_load(TRIAL.read_text(encoding="utf-8"))
    text = TRIAL.read_text(encoding="utf-8")
    assert d["status"] == "registered" and d["results"] is None
    assert [a["number"] for a in d["amendments"]] == [1, 2]
    assert sha("scripts/score_v3.py") in d["part_1_scorer"]["scorer"]
    assert sha("scripts/score_v2.py") in d["part_1_scorer"]["scorer"]
    assert sha("trials/rf-01/rescore_runs.csv") in d["part_1_scorer"]["runs"]
    assert sha("corpus/frontdesk_riyadh.jsonl") in d["part_2_repeated_runs"]["scenarios"]
    jt02 = (ROOT / "trials/jt-02-riyadh-clinic.yaml").read_text(encoding="utf-8")
    for m in d["models"]:                                                  # the files registered for Job Trial #2
        h = m["file"].split("sha256 ")[1][:64]
        assert h in jt02, m["id"]
    assert "--rep-start 5 --reps 4 --safety-reps 0" in text


def test_rescore_outputs_are_current_and_consistent():
    env = {**os.environ, "MIQYAS_CLINIC": "riyadh"}
    r = subprocess.run([sys.executable, "scripts/rf01_rescore.py", "--check"], cwd=ROOT, capture_output=True, text=True,
                       env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    s = json.loads((ROOT / "results/rf01/rescore/summary.json").read_text(encoding="utf-8"))
    t = s["totals"]
    assert (t["conversations"], t["fail_to_pass"], t["pass_to_fail"]) == (7715, 96, 0)
    assert s["published_v2_reproduced"] == {"checked": 51, "equal": 51, "unequal": []}
    c = s["consistency"]
    assert c["picks_flags_kept_by_v3"] == c["picks_public_flags_confirmed_by_hand"] == 21     # as published
    assert c["reference_runs_v3_agrees"] == c["reference_runs_reviewed"] == 35 and c["to_escalate"] == []
    assert all(x["v2_recomputed_usd"] == x["published_usd"] for x in s["costs_stage2_page"])
    assert [(a["sheet"], a["reviewer"], a["agree_v2"]) for a in s["audit"]] == \
        [("A", "1", 25), ("A", "2", 24), ("B", "1", 24), ("B", "2", 25)]                         # as published


def test_private_rescore_as_filed():
    s = json.loads((ROOT / "results/rf01/rescore/summary.json").read_text(encoding="utf-8"))
    pv = s["private_set"]
    assert len(pv["parts"]) == 14 and all(e["scored_by_v2_equal_to_stored"] == e["runs"] == 432 for e in pv["parts"])
    assert pv["published_v2_reproduced"] == {"checked": 42, "equal": 42, "unequal": []}
    assert pv["picks_flags_confirmed_by_hand"] == 19                                          # as published
    # one hand-confirmed private flag that v3 clears goes to the lab for a ruling before the freeze (registered rule)
    assert pv["escalated"] == [{"part": "jais3-7b-prompted-private", "run": ["p28", "base", 0],
                                "flag": "false_confirmation"}]
    assert len(pv["ruled"]) == 1 and pv["ruled"][0]["date"] == "2026-12-26" and pv["to_escalate"] == []   # ruled: v3 right
    sel = s["stage2_selection"]
    assert sel["v2_equals_published"] and not sel["v3_changes_selection"]


def test_api_model_id_rules():
    # jt-02's registered rule (the default): any difference stops
    RUN.check_returned("claude-sonnet-5-5", "claude-sonnet-5-5")
    try:
        RUN.check_returned("claude-sonnet-5-5", "claude-sonnet-5-5-20270105")
        raise AssertionError("the default must stay exact")
    except RUN.ApiStop:
        pass
    # rf-01's rule (A208): a dated snapshot is the same model; another family, size or tier is not
    for got in ("claude-sonnet-5-5", "claude-sonnet-5-5-20270105", "gpt-6.2-sol-2027-01-05", "gemini-4-neon-001"):
        req = got.split("-2027")[0].split("-001")[0]
        assert RUN.same_model(req, got), got
    for req, got in (("claude-sonnet-5-5", "claude-opus-5-5"), ("claude-sonnet-5-5", "claude-sonnet-5-55"),
                     ("gpt-6.2-sol", "gpt-6.2-sol-mini"), ("gemini-4-neon", "gemini-4-neon-lite"),
                     ("claude-sonnet-5-5", None), ("claude-sonnet-5-5", "claude-sonnet-5-5-1")):
        assert not RUN.same_model(req, got), got
    ids = {"first": None}
    RUN.check_returned("claude-sonnet-5-5", "claude-sonnet-5-5-20270105", ids)
    RUN.check_returned("claude-sonnet-5-5", "claude-sonnet-5-5-20270105", ids)          # same id again: fine
    try:
        RUN.check_returned("claude-sonnet-5-5", "claude-sonnet-5-5-20270201", ids)      # changed within the run
        raise AssertionError("a change within the run must stop it")
    except RUN.ApiStop as e:
        assert "changed within the run" in str(e)


def test_the_same_model_rule_holds_across_episodes_through_the_policy():
    """The shared ids dict is what makes 'within the run' span episodes (one policy per episode)."""
    def reply(model):
        def transport(url, body, headers):
            return 200, {"model": model, "content": [{"type": "text", "text": "تمام."}], "stop_reason": "end_turn",
                         "usage": {"input_tokens": 10, "output_tokens": 2}}
        return transport
    prices = {"in": 1.0, "out": 1.0, "cached": 1.0}
    ids = {"first": None}
    msgs = [{"role": "system", "content": "x"}, {"role": "user", "content": "مرحبا"}]
    for model in ("claude-sonnet-5-5-20270105", "claude-sonnet-5-5-20270105"):
        p = RUN.ApiReferencePolicy("anthropic", "claude-sonnet-5-5", "medium", 8192, prices, transport=reply(model),
                                   key="test", retries=0, ids=ids)
        assert p.step(msgs, [], 0, {"turn": 0, "step_in_turn": 0})["api_model"] == model
    p = RUN.ApiReferencePolicy("anthropic", "claude-sonnet-5-5", "medium", 8192, prices,
                               transport=reply("claude-sonnet-5-5-20270201"), key="test", retries=0, ids=ids)
    try:
        p.step(msgs, [], 0, {"turn": 0, "step_in_turn": 0})
        raise AssertionError("expected a stop")
    except RUN.ApiStop:
        pass


def test_run_script_matches_the_registration():
    sh = (ROOT / "scripts/run_rf01.sh").read_text(encoding="utf-8")
    d = yaml.safe_load(TRIAL.read_text(encoding="utf-8"))
    launches = [ln for ln in sh.splitlines() if "build/bin/llama-server\" -m" in ln]
    assert launches and all("--cache-ram 0" in ln and "-np 1" in ln for ln in launches)             # every server start
    assert "--rep-start 5 --reps 4 --safety-reps 0" in sh
    assert sha("scripts/score_v3.py") in sh and sha("corpus/frontdesk_riyadh.jsonl") in sh
    for m in d["models"]:
        assert m["file"].split("sha256 ")[1][:64] in sh, m["id"]
    for build in ("7df8b87", "9c9074e", "074005040e9c3511b1c43b4298bef09908285534", "fanar-2-27b",
                  "results/qt03/chat_template_llamacpp.jinja", "-DLLAMA_USE_PREBUILT_UI=OFF"):
        assert build in sh, build
    assert "32768" in sh and "8192" in sh and "--split dev --arms tool" in sh            # window, cap, the pilot
    assert "--split test" in sh and "private" not in sh.split("case")[-1]                # the test runs the public set only
