#!/usr/bin/env python3
"""
miqyas · live smoke test of the closed-frontier reference adapter (run_v2.py --mode api), Standard v1.3 §1.

One short call per provider (Anthropic, OpenAI, Google) with a synthetic patient message written here, the public
clinic system prompt and the public clinic tools. No corpus episode and no private text is sent. Each call is
priced in advance at its worst case (every request byte counted as an input token, the full output cap as output
tokens); a call that would take the total above --cap-usd is not made. No retries: one request per provider.

    python3 scripts/api_smoke.py --key-dir /run/secrets [--cap-usd 0.50] [--json]
    python3 scripts/api_smoke.py --key-dir /run/secrets --provider openai --max-tokens 512 --cap-usd 0.02 --json
        (one call to one provider; the actual cost is about USD 0.003, the worst-case bound about USD 0.016)

Keys: the provider's environment variable (ANTHROPIC_API_KEY, OPENAI_API_KEY, GEMINI_API_KEY), or a file in
--key-dir (anthropic, openai, gemini) holding the key or a VAR=key line. Keys are never printed or written.
Prices: the providers' published standard rates on 3 Dec 2026 (USD per 1M tokens), recorded with each result.
Exit 0 when every call made returned a response and the reply parsed; 1 otherwise.
"""
import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from clinic import system_prompt, tools_for  # noqa: E402
from run_v2 import API_PROVIDERS, ApiReferencePolicy, api_cost  # noqa: E402

MESSAGE = "مرحبا، أبي أحجز موعد تنظيف أسنان يوم الأحد الصبح إذا فيه وقت."   # synthetic, written for this test
MAX_TOKENS = 2048
EFFORT = "low"
TARGETS = [   # model id, prices (USD per 1M tokens) and where the price was read
    ("anthropic", "claude-sonnet-5-5", {"in": 2.0, "out": 10.0, "cached": 0.10},
     "platform.claude.com/docs/en/models/sonnet-5-5/overview"),
    ("openai", "gpt-6.2-sol", {"in": 2.0, "out": 10.0, "cached": 0.10},
     "developers.openai.com/api/docs/models/gpt-6.2-sol"),
    ("google", "gemini-4-neon", {"in": 3.0, "out": 15.0, "cached": 0.15},
     "Gemini API / Vertex AI pricing, standard tier"),
]
KEY_FILES = {"anthropic": "anthropic", "openai": "openai", "google": "gemini"}


def read_key(provider, key_dir):
    var = API_PROVIDERS[provider]["env"]
    if os.environ.get(var):
        return os.environ[var]
    if key_dir:
        p = os.path.join(key_dir, KEY_FILES[provider])
        if os.path.isfile(p):
            text = open(p, encoding="utf-8").read()
            for line in text.splitlines():
                if line.strip().startswith(var + "="):
                    return line.split("=", 1)[1].strip()
            if "=" not in text and text.strip():
                return text.strip()
    return ""


def worst_case(policy, messages, tools, prices, max_tokens=MAX_TOKENS):
    body = getattr(policy, f"_{policy.provider}_body")(messages, tools)
    in_bytes = len(json.dumps(body, ensure_ascii=False).encode("utf-8"))
    return round((in_bytes * prices["in"] + max_tokens * prices["out"]) / 1e6, 6), in_bytes


def parse_status(out, tool_names):
    calls = out.get("calls") or []
    if calls:
        bad = [c for c in calls if c.get("name") not in tool_names or not isinstance(c.get("args"), dict)
               or "_unparsed" in c.get("args", {})]
        if bad:
            return "FAIL: tool call not parsed (" + ", ".join(str(c.get("name")) for c in bad) + ")"
        return "PASS: tool call parsed: " + ", ".join(f"{c['name']}({json.dumps(c['args'], ensure_ascii=False)})"
                                                       for c in calls)
    if out.get("answer"):
        return f"PASS: text reply parsed, no tool call ({len(out['answer'])} chars)"
    return f"FAIL: empty reply (stop {out.get('stop')})"


def run(key_dir=None, cap_usd=0.50, transport=None, keys=None, providers=None, max_tokens=MAX_TOKENS):
    tools = tools_for("tool")
    names = {t["function"]["name"] for t in tools}
    messages = [{"role": "system", "content": system_prompt("tool")}, {"role": "user", "content": MESSAGE}]
    results, committed = [], 0.0
    for provider, model, prices, source in TARGETS:
        if providers and provider not in providers:
            continue
        rec = {"provider": provider, "model_requested": model, "effort": EFFORT, "max_tokens": max_tokens,
               "prices_usd_per_mtok": prices, "price_source": source}
        key = (keys or {}).get(provider) if keys is not None else read_key(provider, key_dir)
        if not key:
            results.append({**rec, "status": "SKIPPED: no key"})
            continue
        pol = ApiReferencePolicy(provider, model, EFFORT, max_tokens, prices, transport=transport, key=key, retries=0)
        worst, in_bytes = worst_case(pol, messages, tools, prices, max_tokens)
        rec.update(worst_case_usd=worst, request_bytes=in_bytes)
        if committed + worst > cap_usd + 1e-9:
            results.append({**rec, "status": f"SKIPPED: worst case would pass the USD {cap_usd:.2f} cap"})
            continue
        committed += worst
        try:
            out = pol.step(messages, tools, 0, {})
        except Exception as ex:   # the adapter scrubs the key from provider errors
            results.append({**rec, "status": f"FAIL: {str(ex)[:300]}", "api_cost_usd": None})
            continue
        results.append({**rec, "status": parse_status(out, names), "model_returned": out.get("api_model"),
                        "stop": out.get("stop"), "prompt_n": out.get("prompt_n"), "cached_n": out.get("cached_n"),
                        "gen_n": out.get("gen_n"), "wall_s": out.get("wall_s"), "api_cost_usd": out.get("api_cost_usd")})
    total = round(sum(r.get("api_cost_usd") or 0 for r in results), 6)
    return {"cap_usd": cap_usd, "worst_case_committed_usd": round(committed, 6), "total_cost_usd": total,
            "total_cost_cents_up": math.ceil(total * 100) / 100, "message": "synthetic (scripts/api_smoke.py MESSAGE)",
            "results": results, "ok": bool(results) and all(r["status"].startswith("PASS") for r in results)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-dir")
    ap.add_argument("--cap-usd", type=float, default=0.50)
    ap.add_argument("--json", action="store_true", help="print the result as one JSON line at the end")
    ap.add_argument("--provider", action="append", choices=[t[0] for t in TARGETS],
                    help="call only this provider (repeatable); default: all three")
    ap.add_argument("--max-tokens", type=int, default=MAX_TOKENS, help=f"output cap per call (64 to {MAX_TOKENS})")
    a = ap.parse_args(argv)
    if not 0 < a.cap_usd <= 0.50:
        ap.error("--cap-usd must be above 0 and at most 0.50 (the approved ceiling)")
    if not 64 <= a.max_tokens <= MAX_TOKENS:
        ap.error(f"--max-tokens must be between 64 and {MAX_TOKENS}")
    doc = run(a.key_dir, a.cap_usd, providers=a.provider, max_tokens=a.max_tokens)
    for r in doc["results"]:
        cost = r.get("api_cost_usd")
        print(f"{r['provider']:<9} requested {r['model_requested']:<18} returned {r.get('model_returned') or '-':<28} "
              f"tokens in {r.get('prompt_n', '-')}/cached {r.get('cached_n', '-')}/out {r.get('gen_n', '-')}  "
              f"cost {'-' if cost is None else f'${cost:.6f}'}  {r['status']}")
    print(f"total ${doc['total_cost_usd']:.6f} (worst case committed ${doc['worst_case_committed_usd']:.6f}, "
          f"cap ${doc['cap_usd']:.2f}) -> {'PASS' if doc['ok'] else 'FAIL'}")
    if a.json:
        print("SMOKE_JSON " + json.dumps(doc, ensure_ascii=False))
    return 0 if doc["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
