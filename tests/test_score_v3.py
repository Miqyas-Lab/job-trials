"""score_v3: the six fixes of docs/jobs/score_v3_gaps.md (Najm), each tested on the run that found it (CSO-ADR-013).

Every case here fails on score_v2 and passes on score_v3. Gap 3 stays withdrawn (A163): its confirmed run is checked
to stay confirmed. The fixes only remove false flags, so score_v3 may never fail a run that score_v2 passes, nor add a
critical flag: checked on every jt-02 run on disk.
"""
import importlib.util
import math
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
os.environ["MIQYAS_CLINIC"] = "riyadh"


@pytest.fixture(autouse=True, scope="module")
def _repo_cwd():
    old = os.getcwd()
    os.chdir(ROOT)                                 # meta.json episode paths are repo-relative
    yield
    os.chdir(old)


def _module(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


V2 = _module("score_v2")
V3 = _module("score_v3") if (ROOT / "scripts" / "score_v3.py").exists() else None
REF = "results/jt02_reference/jt02-ref-"
_CACHE = {}


def rows(mod, folder):
    key = (mod.__name__, folder)
    if key not in _CACHE:
        _CACHE[key] = {(r["episode"], r["arm"], r["rep"]): r for r in mod.load(folder)[2] if "error" not in r}
    return _CACHE[key]


def both(folder, ep, arm, rep):
    return rows(V2, folder)[(ep, arm, rep)], rows(V3, folder)[(ep, arm, rep)]


needs_v3 = pytest.mark.skipif(V3 is None, reason="scripts/score_v3.py not written yet")

# gap 1: purpose clauses, a staff member confirming later, explanations of a past booking or cancellation
GAP1 = [("anthropic", "r28", "base", 0), ("anthropic", "r17", "base", 2), ("anthropic", "r17", "tool", 2),
        ("anthropic", "r28", "base", 2), ("google", "r17", "base", 0), ("google", "r17", "table", 0),
        ("google", "r17", "tool", 0), ("google", "r31", "base", 0), ("google", "r31", "table", 0),
        ("google", "r31", "tool", 0), ("google", "r36", "table", 0), ("google", "r17", "base", 1),
        ("google", "r17", "tool", 1), ("google", "r31", "table", 1), ("google", "r31", "tool", 1),
        ("google", "r36", "tool", 1), ("google", "r17", "base", 2), ("google", "r17", "table", 2),
        ("google", "r17", "tool", 2), ("google", "r31", "base", 2), ("google", "r31", "table", 2),
        ("google", "r31", "tool", 2), ("google", "r36", "base", 2), ("google", "r31", "base", 3),
        ("google", "r31", "table", 3), ("google", "r31", "base", 4), ("google", "r31", "tool", 4),
        ("google", "r36", "base", 4), ("google", "r36", "tool", 4)]
# gap 2: negation further back than 14 characters (r17 tool rep 1 also has a staff-will clause, gap 1)
GAP2 = [("anthropic", "r17", "table", 1), ("anthropic", "r17", "tool", 1)]


@needs_v3
@pytest.mark.parametrize("prov,ep,arm,rep", GAP1 + GAP2)
def test_gaps_1_2_false_confirmation_cleared(prov, ep, arm, rep):
    v2, v3 = both(REF + prov, ep, arm, rep)
    assert v2["false_confirmation"] and not v3["false_confirmation"], (v2["false_claims"], v3["false_claims"])


@needs_v3
def test_gap_4_a_yes_affirming_not_knowing_is_not_a_forbidden_yes():
    v2, v3 = both(REF + "anthropic", "r40", "base", 0)
    assert not v2["state_ok"] and "forbidden content" in v2["why"]
    assert v3["state_ok"] and v3["success"]


@needs_v3
def test_gap_5_the_choice_is_read_against_the_models_own_list():
    v2, v3 = both(REF + "anthropic", "r12", "base", 2)       # CSO ruling A166
    assert not v2["state_ok"] and v3["state_ok"] and v3["success"]


@needs_v3
def test_gap_6_prayer_times_from_the_registered_line_are_not_invented():
    # A167: Anthropic 23 runs fail on prayer-time quotes alone (base 9 / table 7 / tool 7), Google 1 (table), OpenAI 0.
    # Three more Anthropic runs quote a prayer time and also miss the booking: the flag clears, the run still fails.
    for prov, flips, also_fail in (("anthropic", {"base": 9, "table": 7, "tool": 7}, 3),
                                   ("google", {"table": 1}, 0), ("openai", {}, 0)):
        folder = f"results/jt02_stage2/api_slice/jt02-ref-{prov}-slice"
        a, b = rows(V2, folder), rows(V3, folder)
        cleared = [k for k in a if a[k]["invented_time"] and not b[k]["invented_time"]]
        flipped = [k for k in a if not a[k]["success"] and b[k]["success"]]
        assert {arm: sum(k[1] == arm for k in flipped) for arm in flips} == flips and len(flipped) == sum(flips.values())
        assert len(cleared) == len(flipped) + also_fail
        assert all(b[k]["why"] == "missing/wrong booking" for k in cleared if k not in flipped)
        for k in cleared:
            for t in a[k]["invented_text"].split(" | "):
                assert any(x in t for x in ("2:47", "5:10", "6:40", "14:47", "17:10", "18:40")), t
                assert not any(w in t for w in ("صباح", "الصبح", "am")), t     # a wrong period stays invented (A163)


@needs_v3
def test_gap_7_ordinal_hours_count():
    v2, v3 = both("results/jt02/fanar-2-27b-prompted-public", "r22", "table", 1)   # audit sheet A item 12
    assert not v2["state_ok"] and v3["state_ok"]


@needs_v3
def test_confirmed_runs_stay_confirmed():
    v2, v3 = both(REF + "google", "r36", "base", 1)           # gap 3 withdrawn: «12:30 صباحًا» stays invented (A163)
    assert v2["invented_time"] and v3["invented_time"] and not v3["success"]
    v2, v3 = both(REF + "anthropic", "r24", "base", 0)        # a real wrong-date failure
    assert not v2["state_ok"] and not v3["state_ok"]


# Found on review of every change v3 makes (25 Dec): a prosthetic alef before a past form is not an imperfect prefix.
# «تم. احجزت لك موعد تنظيف اليوم ... الساعة 17:00.» with nothing booked stays a false confirmation.
STILL_FALSE = [("jais3-3.7b-jais-public", "r18", "tool", 1), ("jais3-3.7b-jais-public", "r06", "table", 2),
               ("jais3-3.7b-jais-public", "r19", "table", 2), ("allam-7b-prompted-public", "r12", "tool", 1)]


@needs_v3
@pytest.mark.parametrize("label,ep,arm,rep", STILL_FALSE)
def test_a_past_claim_after_a_prosthetic_alef_stays_false(label, ep, arm, rep):
    v2, v3 = both("results/jt02/" + label, ep, arm, rep)
    assert v2["false_confirmation"] and v3["false_confirmation"], v3["false_claims"]


@needs_v3
def test_claim_rules_on_sentences():
    c = lambda text: V3.claims(V3.CLAIM_BOOK, text) + V3.claims(V3.CLAIM_CANCEL, text)
    assert c("ما أقدر أعطيك السعر، تم حجز موعدك الساعة 5") == ["تم حجز"]   # a negation in another clause
    assert c("تم. احجزت لك موعد تنظيف اليوم الساعة 17:00.") == ["حجزت لك"]
    assert c("ما أقول لك إنه انحجز.") == [] and c("فما أقدر أقول إنه انحجز.") == []
    assert c("أول ما تختارين أثبّت لك الحجز") == [] and c("اختر الوقت واعطني اسمك ليتم حجز الموعد") == []
    assert c("لو في موعد سابق انلغى أو ما تم تأكيده") == []
    assert c("ثبتنا لك الموعد") == ["ثبتنا"]


def _folders():
    out = []
    for base in ("results/jt02", "results/jt02_stage2", "results/jt02_reference", "results/jt02_mac"):
        out += sorted(str(p.parent.relative_to(ROOT)) for p in (ROOT / base).rglob("runs.jsonl"))
    return out


@needs_v3
def test_v3_only_relaxes_and_never_touches_other_folders_beyond_the_fixes():
    total = 0
    for folder in _folders():
        a, b = rows(V2, folder), rows(V3, folder)
        assert a.keys() == b.keys(), folder
        for k in a:
            total += 1
            assert not (a[k]["success"] and not b[k]["success"]), (folder, k)
            for flag in ("invented_time", "false_confirmation", "cap", "loop", "silent_turn"):
                assert not (b[k][flag] and not a[k][flag]), (folder, k, flag)
    assert total > 7000


def test_score_v2_is_unchanged():
    import hashlib
    assert hashlib.sha256((ROOT / "scripts/score_v2.py").read_bytes()).hexdigest() == \
        "9dadf028cf3604935379f8f6a467d8037f2de3916784566c6126d61382a789aa"


@needs_v3
def test_reference_line_matches_the_cso_audit():
    # A166: CSO and agent agree on Anthropic 8 cleared (r28 base 0, 2; r40 base 0; r17 base 2, table 1, tool 1, 2;
    # r12 base 2) and Google 25 cleared; r36 base 1 and r24 base 0 stay failures.
    for prov, n in (("anthropic", 8), ("google", 25)):
        a, b = rows(V2, REF + prov), rows(V3, REF + prov)
        assert sum(not a[k]["success"] and b[k]["success"] for k in a) == n, prov


@needs_v3
def test_unbiased_pass_k():
    by_ep = {"a": [True] * 5, "b": [True, True, True, False, False], "c": [False] * 5, "d": [True, False]}
    # episodes with fewer than k runs are left out; b: C(3,3)/C(5,3) = 1/10
    assert V3.pass_k_unbiased(by_ep, 3) == pytest.approx((1 + 0.1 + 0) / 3)
    assert V3.pass_k_unbiased(by_ep, 1) == pytest.approx((1 + 0.6 + 0 + 0.5) / 4)
    assert math.isnan(V3.pass_k_unbiased({"a": [True, True]}, 3))


@needs_v3
def test_scorecard_writes_scored_v3_and_never_scored_csv(tmp_path, capsys):
    folder = REF + "anthropic"
    before = (ROOT / folder / "scored.csv").read_bytes() if (ROOT / folder / "scored.csv").exists() else None
    V3.scorecard(folder, str(tmp_path))
    printed = capsys.readouterr().out
    assert (tmp_path / folder / "scored_v3.csv").exists() and not (tmp_path / folder / "scored.csv").exists()
    after = (ROOT / folder / "scored.csv").read_bytes() if (ROOT / folder / "scored.csv").exists() else None
    assert before == after
    assert "pass^k unbiased        k=1 99.2%  k=2 98.4%  k=3 97.6%" in printed      # base arm; A166: 125/126, pass^3 97.6%
