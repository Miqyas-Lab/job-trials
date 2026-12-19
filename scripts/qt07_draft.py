#!/usr/bin/env python3
"""Quick Trial qt-07: the typing draft of each page, by one AI model, for the proofreader to correct (CSO-ADR-004 D3).

  python3 -I -u scripts/qt07_draft.py --provider anthropic|google --model <exact id> --images <dir> --pages <ids|pilot|pages>
      --out <dir> --key-file <file> --price-in <USD/M> --price-out <USD/M> --max-usd <cap> --log <calls.jsonl>
      [--effort low] [--max-tokens 16000] [--input-token-bound 6000]

What it does, page by page:
  1. reads <images>/<page_id>.png (made by scripts/qt07_images.py) and refuses the whole run if any image's sha256 is
     not the one in <images>/draft_inputs.csv;
  2. sends the image and the fixed instructions below (the page's book is never named, so the model cannot type from
     memory of the text) in one request, with no tools;
  3. writes <out>/<page_id>.txt (the draft) and <out>/<page_id>.json (model, usage, cost, stop reason, time).
A page whose answer stopped at the output cap is written as <page_id>.partial.txt and counts as not done. A second
run skips every page already done, so a stopped run resumes.

Effects besides the files above: money. Before each call the worst case (input-token bound x input price + the
output cap x output price) is checked against what --max-usd leaves; the run stops before a call that could pass it,
and also stops if a call used more input tokens than the bound (the bound was wrong). It sends no message, changes no
setting and schedules nothing. At the end it prints the spend and the command that books it as outside spending.
Every request goes to the call log with the image replaced by its sha256 and size; responses are kept whole.
Exit 0 all pages done; 2 refused before any call; 3 a page not done; 4 stopped (the cap, the bound, a wrong
model, or a request the provider rejects outright).
"""
from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_v2 import API_PROVIDERS, API_RETRIES, _scrub, api_cost, api_model_problem, api_transport, read_key_file  # noqa: E402

PILOT = ("b03_p546", "b02_p105", "b08_p40")     # dictionary 1967, prose and verse 1960, prose 2001 (trial file: pilot)
TRIAL = Path(__file__).resolve().parent.parent / "trials" / "qt-07"
PROVIDERS = ("anthropic", "google")
KEY_VARS = {"anthropic": "ANTHROPIC_API_KEY", "google": "GEMINI_API_KEY"}

INSTRUCTIONS = """You are typing a first draft of one printed Arabic book page from its photograph. A human proofreader will correct your draft against the page, so type what is printed, not what you expect.

1. Type exactly what is printed. Keep every diacritic (fatha, damma, kasra, sukun, shadda, tanwin and their combinations) where it is printed, and add none that is not printed. Keep the printed spelling: do not correct, modernise or normalise hamza forms, ى and ي, ة and ه, letters, words or punctuation.
2. Keep the printed reading order: right to left, top to bottom. On a page printed in two columns, type the whole right column, then the whole left column. Main text first, then the footnotes in their printed order.
3. Type one printed line per line. A line of verse printed in two halves goes on one line: the right half, a tab, then the left half.
4. Leave out the running header at the top of the page, the page number, and a printer's mark at the foot of a page (a short title followed by a number in brackets). Keep headings, section titles and footnote markers as printed.
5. Type digits as printed, Arabic-Indic or Western. Type any text in Latin script as printed.
6. Where a character cannot be read, type ⟦?⟧ in its place. Never fill a gap from what the sentence seems to mean.
7. Output only the page text: no title, no comment, no quotation marks, no code fences."""

USER_TEXT = "Type this page."


class Stop(Exception):
    """Ends the run: the cap would be passed, the bound was wrong, or the provider returned another model."""


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def read_inputs(images: Path) -> dict:
    with (images / "draft_inputs.csv").open(encoding="utf-8", newline="") as f:
        return {r["page_id"]: r for r in csv.DictReader(f)}


def page_ids(spec: str) -> list[str]:
    if spec == "pilot":
        return list(PILOT)
    if spec == "pages":
        with (TRIAL / "pages.csv").open(encoding="utf-8", newline="") as f:
            return [r["page_id"] for r in csv.DictReader(f)]
    return [p.strip() for p in spec.split(",") if p.strip()]


def body_for(provider: str, model: str, png: bytes, max_tokens: int, effort: str) -> dict:
    data = base64.b64encode(png).decode("ascii")
    if provider == "anthropic":
        return {"model": model, "max_tokens": max_tokens, "system": INSTRUCTIONS,
                "messages": [{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}},
                    {"type": "text", "text": USER_TEXT}]}],
                "output_config": {"effort": effort}}
    return {"systemInstruction": {"parts": [{"text": INSTRUCTIONS}]},
            "contents": [{"role": "user", "parts": [
                {"inline_data": {"mime_type": "image/png", "data": data},
                 "media_resolution": {"level": "MEDIA_RESOLUTION_HIGH"}},
                {"text": USER_TEXT}]}],
            "generationConfig": {"maxOutputTokens": max_tokens, "thinkingConfig": {"thinkingLevel": effort}}}


def parse(provider: str, r: dict) -> dict:
    if provider == "anthropic":
        blocks = r.get("content") or []
        u = r.get("usage") or {}
        cached = u.get("cache_read_input_tokens") or 0
        return {"text": "".join(b.get("text") or "" for b in blocks if b.get("type") == "text"),
                "stop": {"max_tokens": "limit", "end_turn": "eos"}.get(r.get("stop_reason"), r.get("stop_reason")),
                "prompt_n": (u.get("input_tokens") or 0) + cached + (u.get("cache_creation_input_tokens") or 0),
                "cached_n": cached, "gen_n": u.get("output_tokens") or 0, "api_model": r.get("model")}
    cand = (r.get("candidates") or [{}])[0]
    parts = (cand.get("content") or {}).get("parts") or []
    u = r.get("usageMetadata") or {}
    fin = cand.get("finishReason")
    return {"text": "".join(p.get("text") or "" for p in parts if "text" in p and not p.get("thought")),
            "stop": "limit" if fin == "MAX_TOKENS" else ("eos" if fin == "STOP" else fin),
            "prompt_n": u.get("promptTokenCount") or 0, "cached_n": u.get("cachedContentTokenCount") or 0,
            "gen_n": (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0),
            "api_model": r.get("modelVersion")}


def loggable(body: dict, png: bytes) -> dict:
    """The request as sent, with the base64 image replaced by its sha256 and size."""
    s = json.dumps(body, ensure_ascii=False)
    s = s.replace(base64.b64encode(png).decode("ascii"), f"<png sha256={sha256_bytes(png)} bytes={len(png)}>")
    return json.loads(s)


def request(provider, model, key, body, transport, sleep, retries=3):
    url = API_PROVIDERS[provider]["url"].format(model=model)
    headers = ({"x-api-key": key, "anthropic-version": "2023-06-01"} if provider == "anthropic"
               else {"x-goog-api-key": key})
    for attempt in range(retries + 1):
        status, r = transport(url, body, headers)
        if status in API_RETRIES and attempt < retries:
            sleep(2 ** attempt * 5)
            continue
        return status, r
    return status, r


def done(out: Path, pid: str) -> bool:
    meta = out / f"{pid}.json"
    if not (out / f"{pid}.txt").is_file() or not meta.is_file():
        return False
    try:
        return json.loads(meta.read_text(encoding="utf-8")).get("stop") == "eos"
    except ValueError:
        return False


def run(a, transport=api_transport, sleep=time.sleep, key=None) -> int:
    problem = api_model_problem(a.model)
    if a.provider not in PROVIDERS:
        problem = f"provider {a.provider!r}: the draft model is Claude Sonnet 5.5 or Gemini 4 (CSO-ADR-004 D3)"
    if problem:
        print("refused: " + problem, file=sys.stderr)
        return 2
    inputs = read_inputs(a.images)
    ids = page_ids(a.pages)
    bad = []
    pngs = {}
    for pid in ids:
        p = a.images / f"{pid}.png"
        if pid not in inputs or not p.is_file():
            bad.append(f"{pid}: no image or no row in draft_inputs.csv")
            continue
        b = p.read_bytes()
        if sha256_bytes(b) != inputs[pid]["png_sha256"]:
            bad.append(f"{pid}: image sha256 is not the one in draft_inputs.csv")
        pngs[pid] = b
    if bad:
        print("refused, nothing sent:\n" + "\n".join(bad), file=sys.stderr)
        return 2
    key = key if key is not None else read_key_file(a.key_file, KEY_VARS[a.provider])
    if not key:
        print(f"refused: no key in {a.key_file}", file=sys.stderr)
        return 2
    a.out.mkdir(parents=True, exist_ok=True)
    prices = {"in": a.price_in, "out": a.price_out}
    worst = (a.input_token_bound * a.price_in + a.max_tokens * a.price_out) / 1e6
    spent, n_done, n_skip, not_done, code = 0.0, 0, 0, [], 0
    log = a.log.open("a", encoding="utf-8") if a.log else None
    try:
        for pid in ids:
            if done(a.out, pid):
                n_skip += 1
                continue
            if spent + worst > a.max_usd + 1e-9:
                raise Stop(f"spending cap: USD {spent:.4f} spent; the next call's worst case {worst:.4f} would pass "
                           f"USD {a.max_usd:.2f}")
            body = body_for(a.provider, a.model, pngs[pid], a.max_tokens, a.effort)
            t0 = time.time()
            status, r = request(a.provider, a.model, key, body, transport, sleep)
            wall = round(time.time() - t0, 2)
            if log:
                log.write(json.dumps({"page_id": pid, "status": status, "request": loggable(body, pngs[pid]),
                                      "response": r}, ensure_ascii=False) + "\n")
                log.flush()
            if status != 200:
                print(f"{pid}: HTTP {status}: {_scrub(json.dumps(r, ensure_ascii=False)[:300], key)}", file=sys.stderr)
                not_done.append(pid)
                if status in (400, 401, 403, 404):
                    raise Stop(f"HTTP {status} is not a passing fault; every page would fail the same way")
                continue
            out = parse(a.provider, r)
            cost = api_cost(out["prompt_n"], out["cached_n"], out["gen_n"], prices)
            spent = round(spent + cost, 8)
            meta = {"page_id": pid, "provider": a.provider, "model": a.model, "api_model": out["api_model"],
                    "effort": a.effort, "max_tokens": a.max_tokens, "png_sha256": inputs[pid]["png_sha256"],
                    "prompt_n": out["prompt_n"], "cached_n": out["cached_n"], "gen_n": out["gen_n"],
                    "cost_usd": cost, "stop": out["stop"], "wall_s": wall,
                    "instructions_sha256": sha256_bytes(INSTRUCTIONS.encode("utf-8"))}
            text = out["text"].strip() + "\n"
            name = f"{pid}.txt" if out["stop"] == "eos" else f"{pid}.partial.txt"
            (a.out / name).write_text(text, encoding="utf-8")
            (a.out / f"{pid}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"{pid}: {out['stop']}, {out['prompt_n']} in, {out['gen_n']} out, USD {cost:.4f}, {wall} s")
            if out["stop"] == "eos":
                n_done += 1
            else:
                not_done.append(pid)
            if out["api_model"] != a.model:
                raise Stop(f"the provider returned model {out['api_model']!r}, not the requested {a.model!r}")
            if out["prompt_n"] > a.input_token_bound:
                raise Stop(f"{pid} used {out['prompt_n']} input tokens, more than the bound {a.input_token_bound}; "
                           "the cap check is not safe, so the run stops")
    except Stop as ex:
        print("stopped: " + str(ex), file=sys.stderr)
        code = 4
    finally:
        if log:
            log.close()
    if not_done and not code:
        code = 3
    print(f"\n{n_done} drafted, {n_skip} already done, {len(not_done)} not done {not_done if not_done else ''}".rstrip())
    print(f"spent this run: USD {spent:.4f} (cap USD {a.max_usd:.2f})")
    if spent > 0:
        print("book it as outside spending (as radar on the server):\n"
              f"sudo -iu najm /home/najm/najm/cli/najm cfo log-external --category api --usd {spent:.4f} "
              f"--note \"qt-07 typing draft, {a.provider} {a.model}, pages drafted: {n_done}\"")
    return code


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--provider", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--images", type=Path, required=True)
    ap.add_argument("--pages", required=True, help="comma-separated page ids, 'pilot' or 'pages' (all 30)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--price-in", type=float, required=True)
    ap.add_argument("--price-out", type=float, required=True)
    ap.add_argument("--max-usd", type=float, required=True)
    ap.add_argument("--log", type=Path)
    ap.add_argument("--effort", default="low")
    ap.add_argument("--max-tokens", type=int, default=16000)
    ap.add_argument("--input-token-bound", type=int, default=6000)
    return run(ap.parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
