#!/usr/bin/env python3
"""
miqyas · replay check for a closed-frontier reference run (run_v2.py --mode api --api-log <file>).

Reads the request/response log of one run and checks, call by call, that every reasoning item a response carried was
sent back unchanged in the next request of the same conversation, as the providers require for tool use:
  anthropic  thinking / redacted_thinking blocks (with their signatures) inside the replayed assistant message
  openai     reasoning items (with encrypted_content) in the next request's input
  google     parts that carry a thoughtSignature, in the replayed model turn
Also: every call after a conversation's first returned HTTP 200, and every response named the requested model.

    python3 scripts/api_replay_check.py <log.jsonl> --model <requested id> [--json]

Exit 0 = PASS. A log with no reasoning item to replay is a FAIL ("not exercised"): the check could not be made.
"""
import argparse
import json
import sys


def reasoning_items(provider, response):
    if provider == "anthropic":
        return [b for b in response.get("content") or [] if b.get("type") in ("thinking", "redacted_thinking")]
    if provider == "openai":
        return [it for it in response.get("output") or [] if it.get("type") == "reasoning"]
    cands = response.get("candidates") or [{}]
    return [p for p in (cands[0].get("content") or {}).get("parts") or [] if p.get("thoughtSignature")]


def replayed(provider, request):
    """Everything the request sends back as the model's own earlier turns."""
    if provider == "anthropic":
        return [b for m in request.get("messages") or [] if m.get("role") == "assistant" for b in m.get("content") or []]
    if provider == "openai":
        return list(request.get("input") or [])
    return [p for c in request.get("contents") or [] if c.get("role") == "model" for p in c.get("parts") or []]


def returned_model(provider, response):
    return response.get("modelVersion") if provider == "google" else response.get("model")


def check(records, model):
    convs = {}
    for r in records:
        convs.setdefault((r["provider"], r["episode"], r["arm"], r.get("effort"), r["rep"]), []).append(r)
    out = {"conversations": len(convs), "calls": len(records), "items_seen": 0, "items_replayed": 0, "problems": []}
    for key, calls in convs.items():
        provider = key[0]
        for i, c in enumerate(calls):
            if c["status"] != 200:
                if i > 0:
                    out["problems"].append(f"{key[1]} call {i + 1}: HTTP {c['status']} after the first call")
                continue
            got = returned_model(provider, c["response"])
            if got != model:
                out["problems"].append(f"{key[1]} call {i + 1}: returned model {got!r}, requested {model!r}")
            if i + 1 >= len(calls):
                continue                           # the conversation's last call: nothing after it to replay into
            items = reasoning_items(provider, c["response"])
            later = replayed(provider, calls[i + 1]["request"])
            out["items_seen"] += len(items)
            for it in items:
                if it in later:
                    out["items_replayed"] += 1
                else:
                    out["problems"].append(f"{key[1]} call {i + 1}: a {provider} reasoning item was not sent back "
                                           f"unchanged in call {i + 2}")
    if out["items_seen"] == 0:
        out["problems"].append("not exercised: no response carried a reasoning item before another call")
    out["ok"] = not out["problems"]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--model", required=True, help="the model id the run requested")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    records = [json.loads(l) for l in open(a.log, encoding="utf-8") if l.strip()]
    doc = check(records, a.model)
    print(f"{a.log}: {doc['conversations']} conversation(s), {doc['calls']} calls; reasoning items replayed "
          f"{doc['items_replayed']}/{doc['items_seen']} -> {'PASS' if doc['ok'] else 'FAIL'}")
    for p in doc["problems"]:
        print("  " + p)
    if a.json:
        print("REPLAY_JSON " + json.dumps(doc, ensure_ascii=False))
    return 0 if doc["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
