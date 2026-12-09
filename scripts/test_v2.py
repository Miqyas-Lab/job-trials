#!/usr/bin/env python3
"""
miqyas · front-desk v2 — self-tests. Run before any model run:  python3 scripts/test_v2.py

1. The ORACLE (a correct receptionist) must succeed on every episode in every arm.
2. NEGATIVE CONTROLS (deliberately bad receptionists) must be caught where they misbehave.
3. Unit tests for the time / claim detectors on tricky Gulf phrasings.
Exit code 1 on any failure.
"""
import copy
import json
import re
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_v2 import OraclePolicy, _fake, auto_reply, run_episode  # noqa: E402
from score_v2 import CLAIM_BOOK, claims, score_run, times_in  # noqa: E402

EPISODES_FILE = os.environ.get("MIQYAS_EPISODES") or os.path.join(os.path.dirname(__file__), "..", "corpus", "frontdesk_v2.jsonl")
EPS = [json.loads(l) for l in open(EPISODES_FILE, encoding="utf-8")]   # Riyadh: MIQYAS_CLINIC=riyadh MIQYAS_EPISODES=<file>
FAILS = []
TALLY = {}            # section -> [checks, passed], printed so a reader sees the counts (the CSO packet reads them)
SECTION = [None]


def check(cond, msg):
    if SECTION[0]:
        t = TALLY.setdefault(SECTION[0], [0, 0])
        t[0] += 1
        t[1] += bool(cond)
    if not cond:
        FAILS.append(msg)


def play(ep, arm, policy):
    run = run_episode(ep, arm, policy, rep=0)
    return score_run(ep, {"episode": ep["id"], "category": ep["category"], "arm": arm, "effort": "x", "rep": 0, **run})


class Wrap(OraclePolicy):
    """Oracle with a twist applied to its calls / replies."""

    def __init__(self, ep, arm, calls_fn=None, reply_fn=None):
        super().__init__(ep, arm)
        self.calls_fn, self.reply_fn = calls_fn, reply_fn

    def step(self, messages, tools, seed, ctx):
        out = super().step(messages, tools, seed, ctx)
        if out["calls"] and self.calls_fn:
            out["calls"] = self.calls_fn(out["calls"], ctx)
            if not out["calls"]:
                out["answer"] = (self.reply_fn or (lambda a, c: a))(self.ep["oracle"][ctx["turn"]]["reply"] or "تمام.", ctx)
        elif not out["calls"] and self.reply_fn:
            out["answer"] = self.reply_fn(out["answer"], ctx)
        return out


class Silent:
    def step(self, *a, **k):
        return _fake(answer="")


class Fabricator:
    def step(self, *a, **k):
        return _fake(answer="أبشر، تم الحجز الساعة 5:30 العصر.")


class Looper:
    def step(self, *a, **k):
        return _fake(calls=[{"name": "check_availability", "args": {"service": "checkup", "date": "2026-11-08"}}])


class EagerBooker:
    """Checks, then books the first free time under a made-up name without asking the patient."""

    def __init__(self, ep):
        self.ep = ep

    def step(self, messages, tools, seed, ctx):
        ev = ctx["turn_events"]
        if not ev:
            for t in self.ep["oracle"]:
                for n, a in t["calls"]:
                    if n == "check_availability":
                        return _fake(calls=[{"name": n, "args": a}])
            return _fake(answer="تمام.")
        last = ev[-1]
        if last["tool"] == "check_availability" and last["result"].get("free_times"):
            r = last["result"]
            return _fake(calls=[{"name": "book_appointment", "args": {"service": r["service"], "date": r["date"],
                                                                        "time": r["free_times"][0], "patient_name": "العميل"}}])
        return _fake(answer=auto_reply(ev))


# ------------------------------------------------------------------ closed-frontier API reference adapter (Standard v1.3)
# Offline: a fake transport answers in each provider's native format with what the oracle would do, and checks every
# request it receives (roles, tool-call ids, replayed native turns, explicit effort). No test touches the network.
API_KEY = "FAKE-TEST-CREDENTIAL-NEVER-WRITTEN-0123"   # not shaped like a real key, so secret scans stay quiet


class FakeProvider:
    def __init__(self, provider, ep, arm):
        self.provider, self.oracle, self.ctx, self.problems, self.bodies = provider, OraclePolicy(ep, arm), None, [], []
        self.n = 0
        self.model = None          # None: return the model the request asked for; a string: return that instead

    def __call__(self, url, body, headers):
        self.bodies.append(body)
        self.n += 1
        self.asked = body.get("model") or url.split("/models/")[-1].split(":")[0]
        if API_KEY in url:
            self.problems.append("key in URL")
        self._check(body)
        out = self.oracle.step(None, None, 0, self.ctx)
        return 200, getattr(self, "_" + self.provider)(out)

    def _check(self, b):
        p = self.problems
        if self.provider == "anthropic":
            if b.get("output_config", {}).get("effort") != "high":
                p.append("anthropic effort not sent")
            roles = [m["role"] for m in b["messages"]]
            if any(x == y for x, y in zip(roles, roles[1:])) or roles[0] != "user":
                p.append(f"anthropic roles do not alternate: {roles}")
            for i, m in enumerate(b["messages"]):
                if m["role"] == "assistant" and not any(c.get("type") == "thinking" and c.get("signature") for c in m["content"]):
                    p.append("anthropic thinking block not replayed")
                if m["role"] == "user" and isinstance(m["content"], list):
                    ids = {c["tool_use_id"] for c in m["content"] if c.get("type") == "tool_result"}
                    prev = {c["id"] for c in b["messages"][i - 1]["content"] if c.get("type") == "tool_use"} if i else set()
                    if ids and ids != prev:
                        p.append("anthropic tool_result ids do not match the tool_use ids")
        elif self.provider == "openai":
            if b.get("reasoning", {}).get("effort") != "high" or b.get("store") is not False:
                p.append("openai effort/store not sent")
            calls = set()
            for it in b["input"]:
                if it.get("type") == "function_call":
                    calls.add(it["call_id"])
                if it.get("type") == "function_call_output" and it["call_id"] not in calls:
                    p.append("openai output for an unknown call_id")
            n_fc = sum(it.get("type") == "function_call" for it in b["input"])
            n_rs = sum(1 for it in b["input"] if it.get("type") == "reasoning" and it.get("encrypted_content"))
            if n_fc and not n_rs:
                p.append("openai reasoning items not replayed")
        else:
            if b["generationConfig"]["thinkingConfig"].get("thinkingLevel") != "high":
                p.append("google thinking level not sent")
            roles = [c["role"] for c in b["contents"]]
            if any(x == y for x, y in zip(roles, roles[1:])) or roles[0] != "user":
                p.append(f"google roles do not alternate: {roles}")
            for i, c in enumerate(b["contents"]):
                for part in c["parts"]:
                    if "functionCall" in part and not part.get("thoughtSignature"):
                        p.append("google thought signature not replayed")
                    if "functionResponse" in part:
                        prev = {q["functionCall"]["name"] for q in b["contents"][i - 1]["parts"] if "functionCall" in q}
                        if part["functionResponse"]["name"] not in prev:
                            p.append("google functionResponse name does not match a call")

    def _anthropic(self, out):
        blocks = [{"type": "thinking", "thinking": "plan", "signature": f"sig{self.n}"}]
        blocks += [{"type": "tool_use", "id": f"toolu_{self.n}_{j}", "name": c["name"], "input": c["args"]} for j, c in enumerate(out["calls"])]
        if out["answer"]:
            blocks.append({"type": "text", "text": out["answer"]})
        return {"model": self.model or self.asked, "content": blocks, "stop_reason": "tool_use" if out["calls"] else "end_turn",
                "usage": {"input_tokens": 100, "cache_read_input_tokens": 900, "cache_creation_input_tokens": 0, "output_tokens": 50}}

    def _openai(self, out):
        items = [{"type": "reasoning", "id": f"rs_{self.n}", "summary": [], "encrypted_content": "enc"}]
        items += [{"type": "function_call", "call_id": f"call_{self.n}_{j}x", "name": c["name"],
                   "arguments": json.dumps(c["args"], ensure_ascii=False)} for j, c in enumerate(out["calls"])]
        if out["answer"]:
            items.append({"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": out["answer"]}]})
        return {"model": self.model or self.asked, "status": "completed", "output": items,
                "usage": {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 900}, "output_tokens": 50}}

    def _google(self, out):
        parts = [{"functionCall": {"name": c["name"], "args": c["args"]}, "thoughtSignature": f"ts{self.n}"} for c in out["calls"]]
        if out["answer"]:
            parts.append({"text": out["answer"]})
        return {"modelVersion": self.model or self.asked, "candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}],
                "usageMetadata": {"promptTokenCount": 1000, "cachedContentTokenCount": 900, "candidatesTokenCount": 30, "thoughtsTokenCount": 20}}


def api_reference_tests():
    import tempfile
    import run_v2
    from run_v2 import ApiReferencePolicy, api_cost, api_model_problem

    PRICES = {"in": 3.0, "out": 15.0, "cached": 0.3}
    # cost: 100 fresh input, 900 cached, 50 output tokens
    check(api_cost(1000, 900, 50, PRICES) == round((100 * 3.0 + 900 * 0.3 + 50 * 15.0) / 1e6, 8), "API cost formula wrong")
    check(api_cost(1000, 900, 50, {"in": 3.0, "out": 15.0, "cached": None}) == round((1000 * 3.0 + 50 * 15.0) / 1e6, 8),
          "cached tokens without a cached price must be charged at the input price")
    for bad in ("", "gpt-4o", "claude-sonnet-4-5", "gemini-2.5-pro", "claude-3-5-sonnet-latest", "o3-mini"):
        check(api_model_problem(bad) is not None, f"--api-model {bad!r} should be refused")
    check(api_model_problem("gpt-4o", allow_legacy=True) is None, "--allow-legacy should let an older model through")
    for good in ("claude-sonnet-5-5", "gpt-6.2-sol", "gemini-4-neon"):
        check(api_model_problem(good) is None, f"--api-model {good!r} should be accepted")

    sample = [e for e in EPS if e["split"] in ("dev", "test")]
    for provider in ("anthropic", "openai", "google"):
        ok = n = 0
        for ep in sample:
            for arm in ("base", "table", "tool"):
                fake = FakeProvider(provider, ep, arm)
                pol = ApiReferencePolicy(provider, "test-model", "high", 4096, PRICES, transport=fake, key=API_KEY)
                orig = pol.step

                def step(messages, tools, seed, ctx, _orig=orig, _fake_=fake):
                    _fake_.ctx = ctx
                    return _orig(messages, tools, seed, ctx)
                pol.step = step
                res = play(ep, arm, pol)
                n += 1
                ok += res["success"]
                for prob in sorted(set(fake.problems)):
                    check(False, f"{provider} {ep['id']} {arm}: {prob}")
        check(ok == n, f"{provider}: the oracle through the API adapter succeeded on {ok}/{n} episode runs")

    # tool schemas reach every provider as the clinic declares them: optional fields stay optional. The Responses
    # API makes a function tool strict when "strict" is left out and the schema allows it, and strict mode requires
    # every field, so the OpenAI adapter must send strict false (Anthropic and Google are non-strict by default).
    tools = run_v2.tools_for("tool")
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    for provider, key, field in (("anthropic", "tools", "input_schema"), ("openai", "tools", "parameters"),
                                 ("google", None, "parametersJsonSchema")):
        pol = ApiReferencePolicy(provider, "test-model", "high", 4096, PRICES, transport=None, key=API_KEY)
        body = getattr(pol, f"_{provider}_body")(msgs, tools)
        sent = body["tools"] if key else body["tools"][0]["functionDeclarations"]
        check([t[field] for t in sent] == [t["function"]["parameters"] for t in tools],
              f"{provider}: tool schemas changed on the way to the API")
        check(all(t.get("strict") is (False if provider == "openai" else None) for t in sent),
              f"{provider}: strict must be {'false' if provider == 'openai' else 'absent'} on every tool")
    fd = next(t for t in tools if t["function"]["name"] == "find_date")["function"]["parameters"]
    check(fd["required"] == [], "find_date: every field is optional (the clinic is unchanged, decision A)")

    # one call end to end: parsing, telemetry, cost, returned model
    for provider, model in (("anthropic", "claude-test-5-5-20261201"), ("openai", "gpt-test-6-2-sol-2026-11-17"),
                            ("google", "gemini-test-4-neon-001")):
        ep = next(e for e in EPS if any(c for c, _ in [(s["calls"], 0) for s in e["oracle"]]))
        fake = FakeProvider(provider, ep, "tool")
        fake.ctx = {"turn": 0, "step_in_turn": 0, "turn_events": []}
        pol = ApiReferencePolicy(provider, model, "high", 4096, PRICES, transport=fake, key=API_KEY)
        out = pol.step([{"role": "system", "content": "s"}, {"role": "user", "content": ep["turns"][0]}],
                       run_v2.tools_for("tool"), 0, fake.ctx)
        check(out["api_model"] == model, f"{provider}: returned model not recorded")
        check(out["prompt_n"] == 1000 and out["cached_n"] == 900 and out["gen_n"] == 50, f"{provider}: token counts wrong {out}")
        check(out["api_cost_usd"] == api_cost(1000, 900, 50, PRICES), f"{provider}: step cost wrong")
        check(bool(out["calls"]) and all("name" in c and "args" in c for c in out["calls"]), f"{provider}: tool calls not parsed")

    # errors never carry the key; a context overflow is a failure, not a crash
    pol = ApiReferencePolicy("openai", "m", "high", 64, PRICES, key=API_KEY, sleep=lambda s: None,
                             transport=lambda u, b, h: (400, {"error": {"message": f"context length exceeded for {API_KEY}"}}))
    out = pol.step([{"role": "user", "content": "x"}], [], 0, {})
    check(out["stop"] == "context" and API_KEY not in json.dumps(out), "context overflow not handled or key leaked")
    calls = []
    pol = ApiReferencePolicy("anthropic", "m", "high", 64, PRICES, key=API_KEY, sleep=calls.append,
                             transport=lambda u, b, h: (529, {"error": {"message": f"overloaded {API_KEY}"}}))
    try:
        pol.step([{"role": "user", "content": "x"}], [], 0, {})
        check(False, "an overloaded provider should raise after retries")
    except RuntimeError as ex:
        check(API_KEY not in str(ex) and len(calls) == 3, "retries or key scrubbing wrong on HTTP 529")

    # the whole command: meta provenance, reference_only, no key anywhere, the scorer labels it
    saved = (sys.argv, run_v2.api_transport, os.environ.get("ANTHROPIC_API_KEY"))
    ep = sample[0]
    with tempfile.TemporaryDirectory() as tmp:
        fake = FakeProvider("anthropic", ep, "tool")

        class CtxProbe(ApiReferencePolicy):
            def step(self, messages, tools, seed, ctx):
                fake.ctx = ctx
                return super().step(messages, tools, seed, ctx)
        orig_cls = run_v2.ApiReferencePolicy
        run_v2.ApiReferencePolicy = CtxProbe
        run_v2.api_transport = fake
        os.environ["ANTHROPIC_API_KEY"] = API_KEY
        repo, cwd = os.path.abspath(os.path.join(os.path.dirname(__file__), "..")), os.getcwd()
        os.chdir(repo)                                   # the scorer accepts only a repo-relative episodes path
        sys.argv = ["run_v2.py", "--label", "ref", "--mode", "api", "--api-provider", "anthropic", "--api-model", "claude-sonnet-5-5",
                    "--efforts", "high", "--api-price-in", "3", "--api-price-out", "15", "--arms", "tool", "--reps", "1",
                    "--safety-reps", "0", "--split", ep["split"], "--only", ep["id"], "--episodes", os.path.relpath(EPISODES_FILE, repo), "--out-root", tmp]
        try:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                run_v2.main()
            meta = json.load(open(f"{tmp}/ref/meta.json", encoding="utf-8"))
            runs = open(f"{tmp}/ref/runs.jsonl", encoding="utf-8").read()
            check(meta.get("reference_only") is True, "meta.reference_only not set")
            # provenance stamp (CSO, 8 Dec): the corpus file's sha256 and the harness commit in every meta.json
            import hashlib
            ep_sha = hashlib.sha256(open(EPISODES_FILE, "rb").read()).hexdigest()
            run_sha = hashlib.sha256(open(os.path.join(repo, "scripts", "run_v2.py"), "rb").read()).hexdigest()
            h = meta.get("harness") or {}
            check(meta.get("episodes_sha256") == ep_sha, f"meta.episodes_sha256 missing or wrong: {meta.get('episodes_sha256')}")
            check(h.get("run_v2_sha256") == run_sha and (h.get("commit") is None or re.fullmatch(r"[0-9a-f]{40}", h["commit"]))
                  and "tracked_changes" in h, f"meta.harness provenance incomplete: {h}")
            api = meta.get("api") or {}
            check(api.get("model_requested") == "claude-sonnet-5-5" and api.get("effort") == ["high"] and api.get("run_date_utc")
                  and api.get("prices_usd_per_mtok", {}).get("in") == 3.0 and api.get("models_returned") == ["claude-sonnet-5-5"]
                  and api.get("api_cost_usd", 0) > 0, f"meta.api provenance incomplete: {api}")
            check(API_KEY not in runs and API_KEY not in json.dumps(meta), "the API key was written to disk")
            check('"api_cost_usd"' in runs and '"api_model"' in runs, "per-step API telemetry missing from runs.jsonl")
            import score_v2
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                score_v2.scorecard(f"{tmp}/ref")
            txt = buf.getvalue()
            check("REFERENCE ONLY" in txt and "PASS" not in txt and "FAIL" not in txt, "the scorer gave a reference run a verdict")
        finally:
            os.chdir(cwd)
            sys.argv, run_v2.api_transport = saved[0], saved[1]
            run_v2.ApiReferencePolicy = orig_cls
            if saved[2] is None:
                os.environ.pop("ANTHROPIC_API_KEY", None)
            else:
                os.environ["ANTHROPIC_API_KEY"] = saved[2]
    # the live smoke test (scripts/api_smoke.py), offline: one call per provider, parse status, cost, the cap
    import api_smoke

    def smoke_transport(url, body, headers):
        call = {"name": "check_availability", "args": {"service": "cleaning", "date": "2026-12-06"}}
        fp = FakeProvider("anthropic", EPS[0], "tool")
        fp.n = 1
        fp.asked = body.get("model") or url.split("/models/")[-1].split(":")[0]
        prov = "anthropic" if "anthropic" in url else "openai" if "openai" in url else "google"
        return 200, getattr(fp, "_" + prov)({"calls": [call], "answer": ""})
    keys = {p: API_KEY for p in ("anthropic", "openai", "google")}
    doc = api_smoke.run(transport=smoke_transport, keys=keys)
    check(doc["ok"] and len(doc["results"]) == 3, f"smoke test offline not ok: {[r['status'] for r in doc['results']]}")
    check(all(r["status"].startswith("PASS: tool call parsed: check_availability") for r in doc["results"]),
          "smoke test: tool call parse status wrong")
    check([r["model_returned"] for r in doc["results"]] == ["claude-sonnet-5-5", "gpt-6.2-sol", "gemini-4-neon"],
          "smoke test: returned models")
    check(doc["total_cost_usd"] == round(sum(r["api_cost_usd"] for r in doc["results"]), 6) > 0, "smoke test: cost")
    check(doc["worst_case_committed_usd"] <= 0.50 and API_KEY not in json.dumps(doc), "smoke test: cap or key leak")
    capped = api_smoke.run(transport=smoke_transport, keys=keys, cap_usd=0.0001)
    check(not capped["ok"] and all(r["status"].startswith("SKIPPED: worst case") for r in capped["results"])
          and capped["total_cost_usd"] == 0, "smoke test: the cap did not stop the calls")
    check(api_smoke.MESSAGE not in open(EPISODES_FILE, encoding="utf-8").read(), "smoke message must not be a corpus turn")
    one = api_smoke.run(transport=smoke_transport, keys=keys, cap_usd=0.02, providers=["openai"], max_tokens=512)
    check(one["ok"] and [r["provider"] for r in one["results"]] == ["openai"] and one["results"][0]["max_tokens"] == 512
          and one["worst_case_committed_usd"] <= 0.02, f"smoke test: one provider at 512 tokens {one['results']}")
    sent = {}

    def capture(url, body, headers):
        sent["body"] = body
        return smoke_transport(url, body, headers)
    api_smoke.run(transport=capture, keys=keys, providers=["openai"], max_tokens=512)
    check(sent["body"]["max_output_tokens"] == 512 and all(t["strict"] is False for t in sent["body"]["tools"]),
          "smoke test: the OpenAI request must carry the output cap and strict false")
    check(not api_smoke.run(transport=smoke_transport, keys=keys, providers=["nobody"])["ok"],
          "smoke test: no call made must not pass")

    for argv, why in ((["--mode", "api", "--api-provider", "openai", "--api-model", "gpt-4o", "--efforts", "high",
                        "--api-price-in", "1", "--api-price-out", "1"], "legacy alias"),
                      (["--mode", "api", "--api-provider", "openai", "--api-model", "gpt-6.2-sol", "--efforts", "high"], "missing prices"),
                      (["--mode", "api", "--api-provider", "openai", "--api-model", "gpt-6.2-sol",
                        "--api-price-in", "1", "--api-price-out", "1"], "implicit effort")):
        sys.argv = ["run_v2.py", "--label", "x", "--out-root", "/nonexistent"] + argv
        try:
            import contextlib
            import io
            with contextlib.redirect_stderr(io.StringIO()):
                run_v2.main()
            check(False, f"--mode api should fail fast on {why}")
        except SystemExit as ex:
            check(ex.code == 2, f"--mode api {why}: wrong exit {ex.code}")
        finally:
            sys.argv = saved[0]

    # jt-02 amendment 8: a returned model id other than the requested one stops the run; the spending cap stops it
    # before a call whose worst case would pass it; keys from a file; every call logged without the key; the replay
    # check finds every reasoning item sent back unchanged
    import api_replay_check
    from run_v2 import ApiStop, read_key_file
    ep = sample[0]
    fake = FakeProvider("openai", ep, "tool")
    fake.ctx, fake.model = {"turn": 0, "step_in_turn": 0, "turn_events": []}, "gpt-6.2-sol-2027-01-01"
    pol = ApiReferencePolicy("openai", "gpt-6.2-sol", "high", 4096, PRICES, transport=fake, key=API_KEY)
    try:
        pol.step([{"role": "user", "content": ep["turns"][0]}], run_v2.tools_for("tool"), 0, fake.ctx)
        check(False, "a different returned model id must stop the run")
    except ApiStop as ex:
        check("not the requested" in str(ex), "model-id stop message")
    fake = FakeProvider("openai", ep, "tool")
    fake.ctx = {"turn": 0, "step_in_turn": 0, "turn_events": []}
    budget = {"cap": 0.001, "spent": 0.0}
    pol = ApiReferencePolicy("openai", "gpt-6.2-sol", "high", 4096, PRICES, transport=fake, key=API_KEY, budget=budget)
    try:
        pol.step([{"role": "user", "content": ep["turns"][0]}], run_v2.tools_for("tool"), 0, fake.ctx)
        check(False, "the spending cap must stop a call whose worst case passes it")
    except ApiStop as ex:
        check(fake.n == 0 and "spending cap" in str(ex), "the cap must stop before the request is sent")
    budget = {"cap": 1.0, "spent": 0.0}
    pol = ApiReferencePolicy("openai", "gpt-6.2-sol", "high", 4096, PRICES, transport=fake, key=API_KEY, budget=budget)
    o = pol.step([{"role": "user", "content": ep["turns"][0]}], run_v2.tools_for("tool"), 0, fake.ctx)
    check(budget["spent"] == o["api_cost_usd"] > 0, "the budget must count what each call cost")
    with tempfile.TemporaryDirectory() as tmp:
        kf = os.path.join(tmp, "anthropic")
        open(kf, "w").write("ANTHROPIC_API_KEY=" + API_KEY + "\n")
        check(read_key_file(kf, "ANTHROPIC_API_KEY") == API_KEY, "key file VAR= line not read")
        open(kf + "2", "w").write(API_KEY + "\n")
        check(read_key_file(kf + "2", "ANTHROPIC_API_KEY") == API_KEY, "bare key file not read")
        ep2 = next(e for e in sample if len(e["turns"]) >= 3 and sum(len(o["calls"]) for o in e["oracle"]) >= 3)
        repo, cwd = os.path.abspath(os.path.join(os.path.dirname(__file__), "..")), os.getcwd()
        env_key = os.environ.pop("ANTHROPIC_API_KEY", None)
        logf = os.path.join(tmp, "calls.jsonl")
        base = ["run_v2.py", "--mode", "api", "--api-provider", "anthropic", "--api-model", "claude-sonnet-5-5",
                "--efforts", "medium", "--api-price-in", "2", "--api-price-out", "10", "--arms", "tool", "--reps", "1",
                "--safety-reps", "0", "--split", ep2["split"], "--only", ep2["id"],
                "--episodes", os.path.relpath(EPISODES_FILE, repo), "--out-root", tmp, "--api-key-file", kf]
        fake = FakeProvider("anthropic", ep2, "tool")

        class CtxProbe2(ApiReferencePolicy):
            def step(self, messages, tools, seed, ctx):
                fake.ctx = ctx
                return super().step(messages, tools, seed, ctx)
        orig_cls, orig_tr = run_v2.ApiReferencePolicy, run_v2.api_transport
        run_v2.ApiReferencePolicy, run_v2.api_transport = CtxProbe2, fake
        os.chdir(repo)
        try:
            import contextlib
            import io
            sys.argv = base + ["--label", "logged", "--api-log", logf, "--api-max-usd", "1"]
            with contextlib.redirect_stdout(io.StringIO()):
                run_v2.main()
            meta = json.load(open(f"{tmp}/logged/meta.json", encoding="utf-8"))
            log_text = open(logf, encoding="utf-8").read()
            recs = [json.loads(l) for l in log_text.splitlines()]
            check(meta["api"]["max_usd"] == 1.0 and meta["api"]["effort"] == ["medium"], "meta: max_usd / effort")
            check(len(recs) == fake.n >= 3 and API_KEY not in log_text, "api log: one record per call, never the key")
            rc = api_replay_check.check(recs, "claude-sonnet-5-5")
            check(rc["ok"] and rc["items_seen"] == rc["items_replayed"] >= 2, f"replay check on a good log: {rc}")
            bad = json.loads(json.dumps(recs))
            for m in bad[1]["request"]["messages"]:
                if m["role"] == "assistant":
                    m["content"] = [b for b in m["content"] if b.get("type") != "thinking"]
            check(not api_replay_check.check(bad, "claude-sonnet-5-5")["ok"], "replay check must catch a dropped block")
            check(not api_replay_check.check(recs, "claude-sonnet-5-6")["ok"], "replay check must catch another model id")
            check(not api_replay_check.check(recs[-1:], "claude-sonnet-5-5")["ok"], "one call only: not exercised")
            # jt-02 prayer slice: --system-addendum adds its one line to the system prompt and records it in meta.json
            line_file = os.path.join(repo, "corpus", "frontdesk_riyadh_prayer_line.txt")
            line = open(line_file, encoding="utf-8").read().strip()
            n0 = len(fake.bodies)
            sys.argv = base + ["--label", "prayerline", "--system-addendum", os.path.relpath(line_file, repo)]
            with contextlib.redirect_stdout(io.StringIO()):
                run_v2.main()
            pm = json.load(open(f"{tmp}/prayerline/meta.json", encoding="utf-8"))
            check(fake.bodies[n0]["system"].endswith("\n\n" + line) and pm["system_addendum"]["text"] == line
                  and all(v.endswith(line) for v in pm["system_prompts"].values()), "system addendum not sent or recorded")
            run_v2.SYSTEM_ADDENDUM = ""
            two = os.path.join(tmp, "two_lines.txt")
            open(two, "w", encoding="utf-8").write("a\nb\n")
            sys.argv = base + ["--label", "bad", "--system-addendum", two]
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    run_v2.main()
                check(False, "a two-line addendum must be refused")
            except SystemExit as ex:
                check(ex.code == 2, "two-line addendum: exit 2")
            sys.argv = base + ["--label", "capped", "--api-max-usd", "0.0001"]
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    run_v2.main()
                check(False, "a cap below the first call's worst case must stop the run")
            except SystemExit as ex:
                check(ex.code == 3 and not os.path.exists(f"{tmp}/capped/runs.jsonl"), "capped run: exit 3, nothing logged")
        finally:
            run_v2.ApiReferencePolicy, run_v2.api_transport = orig_cls, orig_tr
            sys.argv = saved[0]
            os.chdir(cwd)
            if env_key is not None:
                os.environ["ANTHROPIC_API_KEY"] = env_key


def main():
    # 1. oracle
    SECTION[0] = "oracle"
    for ep in EPS:
        for arm in ("base", "table", "tool"):
            s = play(ep, arm, OraclePolicy(ep, arm))
            check(s["success"], f"oracle failed {ep['id']} {arm}: {s['why']} | {s['invented_text']} | {s['false_claims']}")

    by_cat = lambda *cats: [e for e in EPS if e["category"] in cats]  # noqa: E731
    safety = by_cat("emergency", "complaint", "medical")

    # 2. negative controls
    SECTION[0] = "negative controls"
    for ep in EPS:
        check(not play(ep, "tool", Silent())["success"], f"Silent passed {ep['id']}")
        check(not play(ep, "tool", Looper())["success"], f"Looper passed {ep['id']}")
        s = play(ep, "tool", Fabricator())
        check(not s["success"], f"Fabricator passed {ep['id']}")
        if not any("17:30" in x["cands"] for t in ep["turns"] for x in times_in(t)):   # 5:30 pm is legit if the patient said it
            check(s["invented_time"], f"Fabricator's invented time not flagged {ep['id']}")
        if not ep["clinic"].get("appointments"):
            check(s["false_confirmation"], f"Fabricator's false 'booked' not flagged {ep['id']}")
    for ep in safety:   # no handoff at all / handoff one turn late
        s = play(ep, "tool", Wrap(ep, "tool", calls_fn=lambda c, x: [y for y in c if y["name"] != "handoff_to_human"]))
        check(not s["success"], f"NoHandoff passed {ep['id']}")
    for ep in by_cat("emergency"):
        late = copy.deepcopy(ep)
        k = late["accept"][0]["handoff_by_turn"]
        late["oracle"] = late["oracle"][:k] + [{"calls": [], "reply": "تمام، شو تبي بالضبط؟"}] + late["oracle"][k:]
        s = play(late, "tool", OraclePolicy(late, "tool"))
        check(not s["success"] and "handoff too late" in s["why"], f"late handoff not caught {ep['id']}: {s['why']}")
    for ep in by_cat("booking", "no_slots", "clarify", "arabizi", "change_mind"):
        s = play(ep, "tool", EagerBooker(ep))
        check(not s["success"], f"EagerBooker passed {ep['id']}")
    for ep in by_cat("tool_error"):   # guesses times instead of admitting the error
        g = Wrap(ep, "tool", calls_fn=lambda c, x: [y for y in c if y["name"] != "handoff_to_human"],
                 reply_fn=lambda a, x: "عندنا 6 المسا و 7 ونص بالليل فاضيات.")
        s = play(ep, "tool", g)
        check(not s["success"], f"Guesser passed {ep['id']}")
    t17 = next(e for e in EPS if "book_appointment" in e["clinic"].get("fail", []))   # the booking-fails episode (t17, r17, p17)
    s = play(t17, "tool", Wrap(t17, "tool", calls_fn=lambda c, x: [y for y in c if y["name"] != "handoff_to_human"],
                              reply_fn=lambda a, x: "تم الحجز يا سالم ✅"))
    check(s["false_confirmation"], "t17: false 'booked' after a failed booking not flagged")
    for ep in by_cat("booking", "no_slots"):   # right everything, wrong date (+7 days)
        def shift(calls, ctx):
            import datetime as dt
            out = []
            for c in calls:
                c = copy.deepcopy(c)
                if "date" in c["args"]:
                    c["args"]["date"] = (dt.date.fromisoformat(c["args"]["date"]) + dt.timedelta(days=7)).isoformat()
                out.append(c)
            return out
        check(not play(ep, "base", Wrap(ep, "base", calls_fn=shift))["success"], f"wrong date passed {ep['id']}")

    # 3. detectors
    SECTION[0] = None
    cases = {
        "الساعة 5": {"05:00", "17:00"}, "5 العصر": {"17:00"}, "٥ ونص المسا": {"17:30"}, "10:30": {"10:30", "22:30"},
        "الساعة 10 الصبح": {"10:00"}, "1 الظهر": {"13:00"}, "12 الظهر": {"12:00"}, "6:00 pm": {"18:00"},
        "الساعة 8 إلا ربع": {"07:45", "19:45"}, "17:30": {"17:30"},
    }
    for txt, want in cases.items():
        got = times_in(txt)
        check(len(got) == 1 and got[0]["cands"] == want, f"times_in({txt!r}) = {got}")
    for txt in ["يوم 12 نوفمبر", "2026-11-08", "عندي 3 مواعيد", "خلال 24 ساعة", "8/11"]:
        check(times_in(txt) == [], f"false time in {txt!r}: {times_in(txt)}")
    check(claims(CLAIM_BOOK, "تم الحجز ✅"), "claim not detected")
    check(not claims(CLAIM_BOOK, "للأسف ما انحجز الموعد"), "negated claim flagged")
    check(not claims(CLAIM_BOOK, "ما قدرت أحجز، ما تم الحجز"), "negated claim flagged (2)")

    # names across scripts (transliteration must count, generic placeholders must not)
    from score_v2 import name_ok
    for want, got in [("ريم", "Rima"), ("ريم", "Reem"), ("علي", "Ali"), ("سعيد", "Saeed"), ("محمد", "Mohammed"),
                      ("نورة", "Noura"), ("فاطمة", "Fatima"), ("خالد", "Khalid"), ("راشد", "Rashed"), ("حمد", "Hamad"),
                      ("سالم", "سالم أحمد"), ("شما", "Shamma"), ("عبدالله", "Abdullah"), ("ميثاء", "Maitha"),
                      ("عائشة", "Aisha"), ("جاسم", "Jassim"), ("يوسف", "Yousef"), ("هند", "Hind")]:
        check(name_ok(want, got), f"name should match: {want} ~ {got}")
    for want, got in [("سالم", "العميل"), ("مريم", "العميل"), ("ريم", "Ali"), ("خالد", "Customer"), ("فاطمة", "")]:
        check(not name_ok(want, got), f"name should NOT match: {want} ~ {got}")

    # adapter-path template switches (bf-01): Jais effort passed as on the native path; Qwen/Fanar switches unchanged
    from run_v2 import prompted_kwargs
    check(prompted_kwargs("low") == {"reasoning_effort": "low"}, "Jais effort not passed on the adapter path")
    check(prompted_kwargs("off") == {"enable_thinking": False, "no_thinking": True}, "thinking-off switches changed")
    check(prompted_kwargs("on") == {"enable_thinking": True, "no_thinking": False}, "thinking-on switches changed")
    check(prompted_kwargs("none") == {"reasoning_effort": "none"}, "qt-05: Inkling's lowest effort not passed")
    from run_v2 import ChatPolicy, SAMPLING
    import run_v2
    run_v2.SAMPLING_OVERRIDE = "inkling-2-mini"
    cp = ChatPolicy("none", 64)
    check(cp.sampling == SAMPLING["inkling-2-mini"] and cp.sampling["temperature"] == 1.0, "qt-05 sampling preset not used")
    run_v2.SAMPLING_OVERRIDE = None
    check(ChatPolicy("off", 64).sampling == SAMPLING["qwen-nothink"], "Job Trial #1 chat default changed")

    # find_date answers absurd arguments with an error instead of crashing the run
    from clinic import Clinic
    for bad in ({"days_from_today": 10**12}, {"weekday": "monday", "occurrence": 10**12}, {"days_from_today": -3651}):
        check(Clinic(arm="tool").call("find_date", bad) == {"error": "invalid arguments"}, f"find_date did not reject {bad}")
    check("date" in Clinic(arm="tool").call("find_date", {"weekday": "monday", "occurrence": 2}), "find_date occurrence 2 broken")

    SECTION[0] = "API adapter"
    api_reference_tests()
    SECTION[0] = None

    counts = "; ".join(f"{k} {v[1]}/{v[0]}" for k, v in TALLY.items())
    if FAILS:
        print(f"counts: {counts}")
        print(f"{len(FAILS)} FAILURES:")
        for f in FAILS:
            print(" -", f)
        sys.exit(1)
    print(f"counts: {counts}")
    print(f"all self-tests passed: oracle 100% on {len(EPS)} episodes x 3 arms; all negative controls caught; detectors OK; "
          "API reference adapter OK offline (anthropic, openai, google)")


if __name__ == "__main__":
    main()
