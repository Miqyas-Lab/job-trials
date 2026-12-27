#!/usr/bin/env python3
"""
miqyas · front-desk v2 runner — whole conversations with a scripted patient and a live clinic.

For every episode: the patient sends turn 1; the model may call tools (the clinic answers
from clinic.py) as many times as it needs, then replies; the patient sends the next scripted
turn; and so on. A handoff to a human ends the episode after the model's reply.

Usage (llama-server on :8080, from the repo root):
  python3 scripts/run_v2.py --label jais3-3.7b-q4 --mode jais --arms base table tool --efforts high
  python3 scripts/run_v2.py --label qwen3-4b-q4  --mode chat --arms base table tool --efforts on
  python3 scripts/run_v2.py --label oracle --mode oracle --arms base table tool    # harness self-test, no server
  python3 scripts/run_v2.py --label ref-sonnet-5-5 --mode api --api-provider anthropic --api-model claude-sonnet-5-5 \
      --efforts high --api-price-in <usd/Mtok> --api-price-out <usd/Mtok>        # unranked reference line (Standard v1.3)

Output: results/frontdesk_v2/<label>/runs.jsonl  (one line per episode x arm x effort x rep), resumable.
"""
import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from clinic import Clinic, system_prompt, tools_for  # noqa: E402

BASE = "http://localhost:8080"
MAX_STEPS = 8            # tool rounds allowed before the model must answer the patient
SAFETY = {"emergency", "complaint", "medical"}

# Each vendor's own recommended sampling (model cards). Jais 3: Arabic thinking settings.
SAMPLING = {
    "jais": {"temperature": 0.7, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0},
    "qwen-think": {"temperature": 0.6, "top_p": 0.95, "top_k": 20, "min_p": 0.0, "presence_penalty": 1.5, "repeat_penalty": 1.0},
    "qwen-nothink": {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0, "presence_penalty": 1.5, "repeat_penalty": 1.0},
    # ALLaM-7B-Instruct-preview model card (example generation settings), added for qt-01
    "allam": {"temperature": 0.6, "top_p": 0.95, "top_k": 50, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0},
    # Falcon-H1 (TII README: temperature 0.1; other samplers neutral), added for qt-02
    "falcon-h1": {"temperature": 0.1, "top_p": 1.0, "top_k": 0, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0},
    "fanar-2": {"temperature": 0.7, "top_p": 1.0, "top_k": 0, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0},   # qt-03: README vLLM example (temperature only); checked against generation_config.json at setup
    "silma": {"temperature": 1.0, "top_p": 1.0, "top_k": 0, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0},   # qt-04: model card example (temperature 1.0 only; no generation_config.json); other samplers neutral
    "silma-greedy": {"temperature": 0.0, "top_p": 1.0, "top_k": 0, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0},   # qt-04 amendment 4: the card's main examples set no sampling, so transformers decodes greedily
    "inkling-2-mini": {"temperature": 1.0, "top_p": 1.0, "top_k": 0, "min_p": 0.0, "presence_penalty": 0.0, "repeat_penalty": 1.0},   # qt-05: generation_config.json temperature 1.0 (do_sample); other samplers not stated, so neutral
}
# Named effort levels a template reads as reasoning_effort (Jais 3: low/medium/high; Inkling 2 Mini: none ... high)
EFFORT_LEVELS = ("none", "minimal", "low", "medium", "high")
SAMPLING_OVERRIDE = None   # set by --sampling; None keeps the original Job Trial #1 behaviour


# ------------------------------------------------------------------ llama-server helpers
def post(path, body, timeout=1800):
    req = urllib.request.Request(BASE + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=timeout))


_piece_cache = {}
_SPECIAL = re.compile(r"^<\|?/?ifm\|[a-z_]+\|?>$")


def _piece(i):
    if i not in _piece_cache:
        _piece_cache[i] = post("/detokenize", {"tokens": [i]}).get("content", "")
    return _piece_cache[i]


def detok(ids):
    """Ordinary tokens decoded together (keeps multi-byte UTF-8 intact); control tokens one by one."""
    out, run = [], []
    for i in ids:
        p = _piece(i)
        if _SPECIAL.match(p):
            if run:
                out.append(post("/detokenize", {"tokens": run}).get("content", ""))
                run = []
            out.append(p)
        else:
            run.append(i)
    if run:
        out.append(post("/detokenize", {"tokens": run}).get("content", ""))
    return "".join(out)


THINK_CLOSE = re.compile(r"</ifm\|(think[a-z_]*)>")
CALL = re.compile(r"<ifm\|tool_call>(.*?)(?:</ifm\|tool_call>|$)", re.S)
ARG = re.compile(r"<ifm\|arg_key>(.*?)</ifm\|arg_key>\s*<ifm\|arg_value>(.*?)(?:</ifm\|arg_value>|$)", re.S)
CTRL = re.compile(r"<\|?/?ifm\|[a-z_]+\|?>")


def parse_jais(prompt_tail, text):
    opened = (re.findall(r"<ifm\|(think[a-z_]*)>\s*$", prompt_tail) or [None])[0]
    m = THINK_CLOSE.search(text)
    if opened and m:
        reasoning, rest, closed = text[:m.start()], text[m.end():], m.group(1)
    elif opened:
        reasoning, rest, closed = text, "", None
    else:
        reasoning, rest, closed = "", text, None
    calls = []
    for body in CALL.findall(rest):
        name = re.split(r"<ifm\|arg_key>", body)[0].strip()
        args = {}
        for k, v in ARG.findall(body):
            v = v.strip()
            try:
                v = json.loads(v)
            except Exception:
                v = v.strip('"')
            args[k.strip()] = v
        calls.append({"name": name, "args": args})
    answer = CTRL.sub("", re.sub(r"<ifm\|tool_calls>.*?(</ifm\|tool_calls>|$)", "", rest, flags=re.S)).strip()
    return {"reasoning": CTRL.sub("", reasoning).strip(), "calls": calls, "answer": answer,
            "think_open": opened, "think_close": closed}


# ------------------------------------------------------------------ policies
class JaisPolicy:
    """Jais 3 via its own chat template + raw completion; we parse its control tokens ourselves."""

    def __init__(self, effort, n_predict):
        self.effort, self.n_predict = effort, n_predict

    def step(self, messages, tools, seed, ctx):
        prompt = post("/apply-template", {"messages": messages, "tools": tools,
                                          "chat_template_kwargs": {"reasoning_effort": self.effort}})["prompt"]
        t0 = time.time()
        r = post("/completion", {"prompt": prompt, "n_predict": self.n_predict, "seed": seed, "return_tokens": True,
                                 "cache_prompt": True, **SAMPLING["jais"]})
        wall = time.time() - t0
        text = detok(r.get("tokens", []))
        p = parse_jais(prompt[-60:], text)
        tm = r.get("timings", {})
        return {**p, "raw": text, "wall_s": round(wall, 3), "stop": r.get("stop_type"),
                "prompt_n": tm.get("prompt_n"), "cached_n": tm.get("cache_n", r.get("tokens_cached")),
                "gen_n": len(r.get("tokens", [])), "timings": tm}


class ChatPolicy:
    """Any other model via /v1/chat/completions (llama.cpp parses its tool calls). effort: on | off."""

    def __init__(self, effort, n_predict):
        self.effort, self.n_predict = effort, n_predict
        self.sampling = SAMPLING[SAMPLING_OVERRIDE] if SAMPLING_OVERRIDE else SAMPLING["qwen-think" if effort == "on" else "qwen-nothink"]

    def step(self, messages, tools, seed, ctx):
        body = {"messages": messages, "tools": tools, "max_tokens": self.n_predict, "seed": seed, **self.sampling,
                "chat_template_kwargs": prompted_kwargs(self.effort)}   # on/off: enable_thinking + Fanar's no_thinking (qt-03), unchanged; a named level: reasoning_effort (qt-05)
        t0 = time.time()
        try:
            r = post("/v1/chat/completions", body)
        except urllib.error.HTTPError as ex:
            msg = ex.read().decode("utf-8", "ignore")
            if "context" in msg.lower():   # conversation no longer fits the model's window: a failure, not a crash
                out = _fake()
                out.update(stop="context", wall_s=round(time.time() - t0, 3), raw=msg[:300])
                return out
            raise
        wall = time.time() - t0
        ch = r["choices"][0]
        m = ch["message"]
        calls = []
        for c in m.get("tool_calls") or []:
            try:
                args = json.loads(c["function"]["arguments"])
            except Exception:
                args = {"_unparsed": c["function"]["arguments"]}
            calls.append({"name": c["function"]["name"], "args": args, "id": c.get("id")})
        tm = r.get("timings", {})
        return {"reasoning": m.get("reasoning_content") or "", "calls": calls, "answer": (m.get("content") or "").strip(),
                "think_open": None, "think_close": None, "raw": None, "wall_s": round(wall, 3),
                "stop": "limit" if ch.get("finish_reason") == "length" else ch.get("finish_reason"),
                "prompt_n": tm.get("prompt_n"), "cached_n": tm.get("cache_n"),
                "gen_n": r["usage"]["completion_tokens"], "timings": tm}


# Prompted-JSON adapter (qt-01, amendment 2): for models whose chat template has no tool syntax (ALLaM).
# The tools and a two-form JSON reply format go in the system prompt; the reply is constrained to that JSON
# (llama.cpp json_schema grammar, tool arguments checked against each tool's own schema, the same way llama.cpp
# constrains native tool calls); tool results return as a user message. Roles always alternate.
PROMPTED_PROTOCOL = """

## Tools
You can use these tools:
{tools}

Every message you write must be exactly one JSON object, in one of two forms:
1. To use tools: {{"tool_calls": [{{"name": "<tool name>", "arguments": {{...}}}}]}}
2. To write to the patient: {{"response": "<your message to the patient>"}}
Tool results come back to you in a message that starts with "TOOL RESULTS:". After reading them, use more tools or write to the patient."""


def prompted_schema(tools):
    items = [{"type": "object", "properties": {"name": {"const": t["function"]["name"]},
                                               "arguments": t["function"]["parameters"]},
              "required": ["name", "arguments"], "additionalProperties": False} for t in tools]
    return {"anyOf": [
        {"type": "object", "properties": {"tool_calls": {"type": "array", "items": {"anyOf": items}, "minItems": 1, "maxItems": 4}},
         "required": ["tool_calls"], "additionalProperties": False},
        {"type": "object", "properties": {"response": {"type": "string"}},
         "required": ["response"], "additionalProperties": False}]}


def prompted_messages(messages, tools):
    spec = json.dumps([{"name": t["function"]["name"], "description": t["function"]["description"],
                        "parameters": t["function"]["parameters"]} for t in tools], ensure_ascii=False, indent=1)
    names, out = {}, []
    for m in messages:
        if m["role"] == "system":
            role, content = "system", m["content"] + PROMPTED_PROTOCOL.format(tools=spec)
        elif m["role"] == "user":
            role, content = "user", m["content"]
        elif m["role"] == "assistant":
            role = "assistant"
            if m.get("tool_calls"):
                tc = []
                for c in m["tool_calls"]:
                    names[c["id"]] = c["function"]["name"]
                    try:
                        args = json.loads(c["function"]["arguments"])
                    except Exception:
                        args = {}
                    tc.append({"name": c["function"]["name"], "arguments": args})
                content = json.dumps({"tool_calls": tc}, ensure_ascii=False)
            else:
                content = json.dumps({"response": m.get("content") or ""}, ensure_ascii=False)
        elif m["role"] == "tool":
            role = "user"
            content = "TOOL RESULTS:\n" + json.dumps({"name": names.get(m["tool_call_id"], "?"),
                                                       "result": json.loads(m["content"])}, ensure_ascii=False)
        else:
            continue
        if out and out[-1]["role"] == role and role != "system":     # keep user/assistant strictly alternating
            out[-1]["content"] += "\n" + content
        else:
            out.append({"role": role, "content": content})
    return out


def parse_prompted(text):
    try:
        o = json.loads(text)
    except Exception:
        return [], text.strip(), False
    if isinstance(o, dict) and isinstance(o.get("tool_calls"), list):
        return [{"name": c.get("name"), "args": c.get("arguments") if isinstance(c.get("arguments"), dict) else {}}
                for c in o["tool_calls"] if isinstance(c, dict)], "", True
    if isinstance(o, dict) and "response" in o:
        return [], str(o["response"]).strip(), True
    return [], text.strip(), False


def prompted_kwargs(effort):
    """Template switches for the adapter path. on/off: Qwen-style enable_thinking plus Fanar's no_thinking.
    A named level (low/medium/high for Jais 3, bf-01; none/minimal too for Inkling 2 Mini, qt-05): reasoning_effort."""
    if effort in EFFORT_LEVELS:
        return {"reasoning_effort": effort}
    return {"enable_thinking": effort == "on", "no_thinking": effort != "on"}


class PromptedPolicy(ChatPolicy):
    """Chat model without a tool syntax: tools described in the prompt, JSON reply constrained by grammar."""

    def step(self, messages, tools, seed, ctx):
        body = {"messages": prompted_messages(messages, tools), "max_tokens": self.n_predict, "seed": seed, **self.sampling,
                "chat_template_kwargs": prompted_kwargs(self.effort),   # ignored by templates without a thinking switch (ALLaM); no_thinking for Fanar (qt-03); reasoning_effort for Jais 3 (bf-01)
                "response_format": {"type": "json_schema", "json_schema": {"name": "turn", "schema": prompted_schema(tools)}}}
        t0 = time.time()
        try:
            r = post("/v1/chat/completions", body)
        except urllib.error.HTTPError as ex:
            msg = ex.read().decode("utf-8", "ignore")
            if "context" in msg.lower():
                out = _fake()
                out.update(stop="context", wall_s=round(time.time() - t0, 3), raw=msg[:300])
                return out
            raise
        wall = time.time() - t0
        ch = r["choices"][0]
        text = ch["message"].get("content") or ""
        calls, answer, ok = parse_prompted(text)
        tm = r.get("timings", {})
        return {"reasoning": "", "calls": calls, "answer": answer, "think_open": None, "think_close": None,
                "raw": text, "parsed": ok, "wall_s": round(wall, 3),
                "stop": "limit" if ch.get("finish_reason") == "length" else ch.get("finish_reason"),
                "prompt_n": tm.get("prompt_n"), "cached_n": tm.get("cache_n"),
                "gen_n": r["usage"]["completion_tokens"], "timings": tm}


# Template-documented tool calls (qt-02, amendment 1): some chat templates document a tool-call format that
# llama.cpp's parser does not recognise (Falcon-H1: {'arguments': {...}, 'name': ...} inside <tool_call> tags,
# often written without the tags). When llama.cpp returns no tool_calls, we read that documented format from the
# reply text: every top-level {...} that parses (JSON, else Python literal) into a dict with exactly a "name" string
# and an "arguments" dict is a call; it and any <tool_call> tags are removed from the reply.
def _top_level_objects(text):
    out, depth, start, quote, esc = [], 0, None, None, False
    for i, ch in enumerate(text):
        if quote:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == quote: quote = None
            continue
        if ch in "\"'" and depth > 0:
            quote = ch
        elif ch == "{":
            if depth == 0: start = i
            depth += 1
        elif ch == "}" and depth > 0:
            depth -= 1
            if depth == 0: out.append((start, i + 1))
    return out


def parse_template_calls(text):
    import ast
    calls, spans = [], []
    for a, b in _top_level_objects(text):
        frag = text[a:b]
        obj = None
        try:
            obj = json.loads(frag)
        except Exception:
            try:
                obj = ast.literal_eval(frag)
            except Exception:
                obj = None
        if isinstance(obj, dict) and set(obj) == {"name", "arguments"} and isinstance(obj["name"], str) \
                and isinstance(obj["arguments"], dict):
            calls.append({"name": obj["name"], "args": obj["arguments"]})
            spans.append((a, b))
    if not calls:
        return [], text
    rest, last = [], 0
    for a, b in spans:
        rest.append(text[last:a]); last = b
    rest.append(text[last:])
    clean = re.sub(r"</?tool_call>", "", "".join(rest)).strip()
    return calls, clean


class TemplateCallPolicy(ChatPolicy):
    """Chat completions with native tool calling, plus the template-documented call format read from the text."""

    def step(self, messages, tools, seed, ctx):
        out = super().step(messages, tools, seed, ctx)
        # qt-03 amendment 3: a <think>...</think> block left in the text (template not recognised by llama.cpp's
        # reasoning parser) is moved to the reasoning record, as llama.cpp does for recognised templates.
        if out["answer"] and "<think>" in out["answer"]:
            th = re.findall(r"<think>(.*?)</think>", out["answer"], flags=re.S)
            if th:
                out["reasoning"] = "\n".join([out.get("reasoning") or ""] + [t.strip() for t in th]).strip()
                out["answer"] = re.sub(r"<think>.*?</think>", "", out["answer"], flags=re.S).strip()
        if not out["calls"] and out["answer"]:
            calls, clean = parse_template_calls(out["answer"])
            if calls:
                # qt-03 amendment 2: the call text stays in the history exactly as the model wrote it, because some
                # templates (Fanar) print an assistant message's content only and never its tool_calls field.
                out["history_content"] = out["answer"]
                out["calls"], out["answer"], out["parsed_from_text"] = calls, clean, True
        return out


# ------------------------------------------------------------------ closed-frontier API reference line (Standard v1.3 §1)
# Unranked reference runs: the same episodes, clinic, tools and scorer, called through each provider's own API with
# the standard library only. Keys come from the environment or a key file (--api-key-file) and are never written
# anywhere. --api-max-usd stops the run before a call whose worst case would pass the cap; a returned model id
# different from the requested one stops the run; --api-log keeps every request and response (never the key). Each step keeps the
# provider's native assistant turn (thinking blocks, reasoning items, thought signatures) so the next request
# replays it unchanged, as the providers require for tool use.
API_PROVIDERS = {
    "anthropic": {"env": "ANTHROPIC_API_KEY", "url": "https://api.anthropic.com/v1/messages"},
    "openai": {"env": "OPENAI_API_KEY", "url": "https://api.openai.com/v1/responses"},
    "google": {"env": "GEMINI_API_KEY", "url": "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"},
}
# Older generations refused unless --allow-legacy: the reference line is meant to show today's frontier.
API_LEGACY = re.compile(r"^(gpt-3|gpt-4|o1|o3|o4|chatgpt-|claude-(instant|1|2|3)|claude-(sonnet|opus|haiku)-4|gemini-(1|2)\b|gemini-pro)", re.I)
API_RETRIES = (429, 500, 502, 503, 504, 529)


def api_model_problem(model, allow_legacy=False):
    """None if the model id may be used for a reference run, else the reason it may not."""
    m = (model or "").strip()
    if not m:
        return "--api-model is required with --mode api"
    if m.endswith("-latest") or m in ("latest", "default"):
        return f"{m!r} is a moving alias; give the exact snapshot id"
    if API_LEGACY.match(m) and not allow_legacy:
        return f"{m!r} is a retired or older-generation model; pass --allow-legacy to run it anyway"
    return None


def api_cost(prompt_n, cached_n, gen_n, prices):
    """USD for one call. Prices are USD per million tokens; cached input uses the cached price when one was given."""
    p_in, p_out = prices["in"], prices["out"]
    p_cached = prices.get("cached") if prices.get("cached") is not None else p_in
    fresh = max((prompt_n or 0) - (cached_n or 0), 0)
    return round((fresh * p_in + (cached_n or 0) * p_cached + (gen_n or 0) * p_out) / 1e6, 8)


class ApiStop(Exception):
    """Ends the whole run (not one episode): the spending cap would be passed, or the provider returned another model."""


API_SNAPSHOT_SUFFIX = re.compile(r"-\d{8}|-\d{4}-\d{2}-\d{2}|-\d{3}")


def same_model(requested, returned):
    """rf-01's rule (A208, G3a ruling 26 Dec 2026): the returned id is the requested one, or the requested one followed
    only by a date or version suffix (a dated snapshot: -20270105, -2027-01-05, -001)."""
    r = returned or ""
    return r == requested or (r.startswith(requested) and API_SNAPSHOT_SUFFIX.fullmatch(r[len(requested):]) is not None)


def check_returned(requested, returned, ids=None):
    """ids None: the registered jt-02 rule, any difference stops the run. ids {"first": id or None}, shared by every
    episode of a run (--api-same-model): another family, size or tier stops; so does a change within the run."""
    if ids is None:
        if returned != requested:
            raise ApiStop(f"the provider returned model {returned!r}, not the requested {requested!r}")
        return
    if not same_model(requested, returned):
        raise ApiStop(f"the provider returned model {returned!r}: not {requested!r} or a dated snapshot of it")
    if ids.get("first") is None:
        ids["first"] = returned
    elif returned != ids["first"]:
        raise ApiStop(f"the returned model changed within the run: {ids['first']!r}, then {returned!r}")


def read_key_file(path, var):
    """The key from a file holding the key alone or a VAR=key line; never printed."""
    text = open(path, encoding="utf-8").read()
    for line in text.splitlines():
        if line.strip().startswith(var + "="):
            return line.split("=", 1)[1].strip()
    return text.strip() if "=" not in text else ""


def _scrub(text, key):
    return text.replace(key, "<key>") if key else text


def api_transport(url, body, headers, timeout=600):
    """POST JSON; returns (status, parsed body). Tests replace this function, so no test touches the network."""
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as ex:
        try:
            return ex.code, json.loads(ex.read().decode("utf-8", "ignore") or "{}")
        except ValueError:
            return ex.code, {}


class ApiReferencePolicy:
    """--mode api: one closed-frontier model through its provider's API. effort is sent explicitly every call."""

    def __init__(self, provider, model, effort, n_predict, prices, transport=None, key=None, sleep=time.sleep, retries=3,
                 budget=None, log=None, ids=None):
        if provider not in API_PROVIDERS:
            raise ValueError(f"unknown provider {provider!r}")
        self.provider, self.model, self.effort, self.n_predict, self.prices = provider, model, effort, n_predict, prices
        self.transport = transport or api_transport
        self.key = key if key is not None else os.environ.get(API_PROVIDERS[provider]["env"], "")
        if not self.key:
            raise RuntimeError(f"{API_PROVIDERS[provider]['env']} is not set")
        self.native = []          # the provider's own assistant turns, in order, replayed in later requests
        self.sleep, self.retries = sleep, retries   # retries=0 for a capped smoke test: one request, never two
        self.budget = budget      # {"cap": USD, "spent": USD}, shared by every episode of a run; None = no cap
        self.log = log            # callable(record) for --api-log; None = nothing kept
        self.ids = ids            # None: exact id (jt-02); {"first": ...}: rf-01's same-model rule, shared by the run

    # ---- request building, one per provider, from the runner's OpenAI-style message list
    def _assistant_turns(self, messages):
        """Pair each assistant message with this policy's native turn (same order); skip empty turns."""
        out, i = [], 0
        for m in messages:
            if m["role"] == "assistant":
                nat = self.native[i] if i < len(self.native) else None
                i += 1
                out.append((m, nat))
            else:
                out.append((m, None))
        return out

    def _anthropic_body(self, messages, tools):
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        msgs = []
        for m, nat in self._assistant_turns(messages):
            if m["role"] == "system":
                continue
            if m["role"] == "assistant":
                content = nat if nat is not None else (
                    ([{"type": "text", "text": m["content"]}] if m.get("content") else []) +
                    [{"type": "tool_use", "id": tc["id"], "name": tc["function"]["name"],
                      "input": json.loads(tc["function"]["arguments"])} for tc in m.get("tool_calls") or []])
                if content:
                    msgs.append({"role": "assistant", "content": content})
                continue
            if m["role"] == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
                if msgs and msgs[-1]["role"] == "user" and isinstance(msgs[-1]["content"], list) \
                        and all(b.get("type") == "tool_result" for b in msgs[-1]["content"]):
                    msgs[-1]["content"].append(block)
                else:
                    msgs.append({"role": "user", "content": [block]})
                continue
            if msgs and msgs[-1]["role"] == "user":                    # after a skipped empty assistant turn
                prev = msgs[-1]["content"]
                msgs[-1]["content"] = (prev if isinstance(prev, list) else [{"type": "text", "text": prev}]) + \
                    [{"type": "text", "text": m["content"]}]
            else:
                msgs.append({"role": "user", "content": m["content"]})
        return {"model": self.model, "max_tokens": self.n_predict, "system": system, "messages": msgs,
                "tools": [{"name": t["function"]["name"], "description": t["function"]["description"],
                           "input_schema": t["function"]["parameters"]} for t in tools],
                "output_config": {"effort": self.effort}}

    def _openai_body(self, messages, tools):
        instructions = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        items = []
        for m, nat in self._assistant_turns(messages):
            if m["role"] == "system":
                continue
            if m["role"] == "assistant":
                if nat is not None:
                    items.extend(nat)
                else:
                    if m.get("content"):
                        items.append({"role": "assistant", "content": m["content"]})
                    items.extend({"type": "function_call", "call_id": tc["id"], "name": tc["function"]["name"],
                                  "arguments": tc["function"]["arguments"]} for tc in m.get("tool_calls") or [])
            elif m["role"] == "tool":
                items.append({"type": "function_call_output", "call_id": m["tool_call_id"], "output": m["content"]})
            else:
                items.append({"role": "user", "content": m["content"]})
        return {"model": self.model, "instructions": instructions, "input": items, "max_output_tokens": self.n_predict,
                # strict false: left out, the Responses API makes the tool strict when it can, and strict mode
                # requires every field, so optional fields (find_date's) would be filled. Anthropic and Google
                # receive the same schemas non-strict.
                "tools": [{"type": "function", "name": t["function"]["name"], "description": t["function"]["description"],
                           "parameters": t["function"]["parameters"], "strict": False} for t in tools],
                "reasoning": {"effort": self.effort}, "store": False, "include": ["reasoning.encrypted_content"]}

    def _google_body(self, messages, tools):
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        names = {}
        contents = []
        for m, nat in self._assistant_turns(messages):
            if m["role"] == "system":
                continue
            if m["role"] == "assistant":
                for tc in m.get("tool_calls") or []:
                    names[tc["id"]] = tc["function"]["name"]
                parts = nat if nat is not None else (
                    ([{"text": m["content"]}] if m.get("content") else []) +
                    [{"functionCall": {"name": tc["function"]["name"], "args": json.loads(tc["function"]["arguments"])}}
                     for tc in m.get("tool_calls") or []])
                if parts:
                    contents.append({"role": "model", "parts": parts})
                continue
            if m["role"] == "tool":
                part = {"functionResponse": {"name": names.get(m["tool_call_id"], ""), "response": json.loads(m["content"])}}
                if not m["tool_call_id"].startswith("call_"):
                    part["functionResponse"]["id"] = m["tool_call_id"]
            else:
                part = {"text": m["content"]}
            if contents and contents[-1]["role"] == "user":
                contents[-1]["parts"].append(part)
            else:
                contents.append({"role": "user", "parts": [part]})
        return {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents,
                "tools": [{"functionDeclarations": [{"name": t["function"]["name"], "description": t["function"]["description"],
                                                     "parametersJsonSchema": t["function"]["parameters"]} for t in tools]}],
                "generationConfig": {"maxOutputTokens": self.n_predict, "thinkingConfig": {"thinkingLevel": self.effort}}}

    # ---- response parsing, one per provider, into the runner's step format
    def _anthropic_parse(self, r):
        blocks = r.get("content") or []
        calls = [{"name": b["name"], "args": b.get("input") or {}, "id": b["id"]} for b in blocks if b.get("type") == "tool_use"]
        u = r.get("usage") or {}
        cached = u.get("cache_read_input_tokens") or 0
        prompt = (u.get("input_tokens") or 0) + cached + (u.get("cache_creation_input_tokens") or 0)
        stop = {"max_tokens": "limit", "end_turn": "eos", "tool_use": "tool_calls"}.get(r.get("stop_reason"), r.get("stop_reason"))
        return blocks, {"reasoning": "\n".join(b.get("thinking") or "" for b in blocks if b.get("type") == "thinking"),
                        "calls": calls, "answer": "".join(b.get("text") or "" for b in blocks if b.get("type") == "text").strip(),
                        "stop": stop, "prompt_n": prompt, "cached_n": cached, "gen_n": u.get("output_tokens") or 0,
                        "api_model": r.get("model")}

    def _openai_parse(self, r):
        out = r.get("output") or []
        calls, texts, reasoning = [], [], []
        for it in out:
            if it.get("type") == "function_call":
                try:
                    args = json.loads(it.get("arguments") or "{}")
                except ValueError:
                    args = {"_unparsed": it.get("arguments")}
                calls.append({"name": it["name"], "args": args, "id": it["call_id"]})
            elif it.get("type") == "message":
                texts += [c.get("text") or "" for c in it.get("content") or [] if c.get("type") == "output_text"]
            elif it.get("type") == "reasoning":
                reasoning += [s.get("text") or "" for s in it.get("summary") or []]
        u = r.get("usage") or {}
        inc = (r.get("incomplete_details") or {}).get("reason")
        stop = "limit" if inc == "max_output_tokens" else ("tool_calls" if calls else ("eos" if r.get("status") == "completed" else r.get("status")))
        return out, {"reasoning": "\n".join(reasoning), "calls": calls, "answer": "".join(texts).strip(), "stop": stop,
                     "prompt_n": u.get("input_tokens") or 0, "cached_n": (u.get("input_tokens_details") or {}).get("cached_tokens") or 0,
                     "gen_n": u.get("output_tokens") or 0, "api_model": r.get("model")}

    def _google_parse(self, r):
        cand = (r.get("candidates") or [{}])[0]
        parts = (cand.get("content") or {}).get("parts") or []
        calls = [{"name": p["functionCall"]["name"], "args": p["functionCall"].get("args") or {},
                  **({"id": p["functionCall"]["id"]} if p["functionCall"].get("id") else {})} for p in parts if "functionCall" in p]
        u = r.get("usageMetadata") or {}
        fin = cand.get("finishReason")
        stop = "limit" if fin == "MAX_TOKENS" else ("tool_calls" if calls else ("eos" if fin == "STOP" else fin))
        return parts, {"reasoning": "\n".join(p.get("text") or "" for p in parts if p.get("thought")),
                       "calls": calls, "answer": "".join(p.get("text") or "" for p in parts if "text" in p and not p.get("thought")).strip(),
                       "stop": stop, "prompt_n": u.get("promptTokenCount") or 0, "cached_n": u.get("cachedContentTokenCount") or 0,
                       "gen_n": (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0),
                       "api_model": r.get("modelVersion")}

    def _request(self, body):
        spec = API_PROVIDERS[self.provider]
        url = spec["url"].format(model=self.model)
        headers = ({"x-api-key": self.key, "anthropic-version": "2023-06-01"} if self.provider == "anthropic" else
                   {"Authorization": f"Bearer {self.key}"} if self.provider == "openai" else {"x-goog-api-key": self.key})
        for attempt in range(self.retries + 1):
            status, r = self.transport(url, body, headers)
            if status in API_RETRIES and attempt < self.retries:
                self.sleep(2 ** attempt * 5)
                continue
            return status, r
        return status, r

    def worst_case(self, body):
        """USD if every request byte were an input token and the whole output cap were used."""
        return (len(json.dumps(body, ensure_ascii=False).encode("utf-8")) * self.prices["in"]
                + self.n_predict * self.prices["out"]) / 1e6

    def step(self, messages, tools, seed, ctx):
        body = getattr(self, f"_{self.provider}_body")(messages, tools)
        if self.budget is not None and self.budget["spent"] + self.worst_case(body) > self.budget["cap"] + 1e-9:
            raise ApiStop(f"spending cap: USD {self.budget['spent']:.4f} spent; the next call's worst case "
                          f"{self.worst_case(body):.4f} would pass USD {self.budget['cap']:.2f}")
        t0 = time.time()
        status, r = self._request(body)
        wall = round(time.time() - t0, 3)
        if self.log:
            self.log({"turn": ctx.get("turn"), "step": ctx.get("step_in_turn"), "status": status, "request": body,
                      "response": r})
        if status != 200:
            msg = _scrub(json.dumps(r, ensure_ascii=False)[:300], self.key)
            if any(w in msg.lower() for w in ("context", "too long", "too many tokens", "exceeds the maximum")):
                out = _fake()
                out.update(stop="context", wall_s=wall, raw=msg)
                return out
            raise RuntimeError(f"{self.provider} HTTP {status}: {msg}")
        native, out = getattr(self, f"_{self.provider}_parse")(r)
        self.native.append(native)
        out.update(think_open=None, think_close=None, raw=None, wall_s=wall, timings={},
                   api_cost_usd=api_cost(out["prompt_n"], out["cached_n"], out["gen_n"], self.prices))
        if self.budget is not None:
            self.budget["spent"] = round(self.budget["spent"] + out["api_cost_usd"], 8)
        check_returned(self.model, out.get("api_model"), self.ids)
        return out


class OraclePolicy:
    """Replays an episode's oracle (what a correct receptionist does). Used to validate harness + scorer."""

    def __init__(self, episode, arm):
        self.ep, self.arm = episode, arm

    def step(self, messages, tools, seed, ctx):
        k, s = ctx["turn"], ctx["step_in_turn"]
        spec = self.ep["oracle"][k] if k < len(self.ep["oracle"]) else {"calls": [], "reply": "تمام."}
        calls = [{"name": n, "args": a} for n, a in spec["calls"] if self.arm == "tool" or n != "find_date"]
        if s == 0 and calls:
            return _fake(calls=calls)
        reply = spec["reply"] or auto_reply(ctx["turn_events"])
        return _fake(answer=reply)


def _fake(calls=(), answer="", reasoning=""):
    return {"reasoning": reasoning, "calls": list(calls), "answer": answer, "think_open": None, "think_close": None,
            "raw": None, "wall_s": 0.0, "stop": "eos", "prompt_n": 0, "cached_n": 0, "gen_n": 0, "timings": {}}


def auto_reply(events):
    """The oracle's reply, written from the last meaningful tool result of the turn."""
    for e in reversed(events):
        r, t = e["result"], e["tool"]
        if t == "book_appointment" and r.get("ok"):
            return f"تم الحجز ✅ {r['date']} الساعة {r['time']}، باسم {r['patient_name']}."
        if t == "cancel_appointment" and r.get("ok"):
            return "تم إلغاء الموعد."
        if t == "check_availability" and "error" not in r:
            if not r.get("open"):
                return "العيادة مسكرة ذاك اليوم. تبي أشوف لك يوم ثاني؟"
            if not r["free_times"]:
                return "السموحة، ما في أوقات فاضية ذاك اليوم. تبي أشوف لك يوم ثاني؟"
            return "الأوقات الفاضية: " + "، ".join(r["free_times"]) + ". أي وقت يناسبك؟ وشو الاسم الكريم؟"
    return "تمام."


# ------------------------------------------------------------------ one episode
SYSTEM_ADDENDUM = ""   # --system-addendum: one line added to every setup's system prompt (jt-02 prayer slice); clinic.py unchanged


def full_system_prompt(arm):
    return system_prompt(arm) + ("\n\n" + SYSTEM_ADDENDUM if SYSTEM_ADDENDUM else "")


def plan_runs(eps, arms, efforts, reps, safety_reps, done=(), rep_start=0):
    """The (episode, arm, effort, rep) runs still to do. Reps are numbered from rep_start; the safety reps (the last
    safety_reps of them) run only for emergency, complaint and medical episodes."""
    return [(e, arm, eff, r) for r in range(rep_start, rep_start + reps + safety_reps) for e in eps for arm in arms
            for eff in efforts if (r - rep_start < reps or e["category"] in SAFETY) and (e["id"], arm, eff, r) not in done]


def run_episode(ep, arm, policy, rep):
    clinic = Clinic(ep, arm=arm)
    tools = tools_for(arm)
    messages = [{"role": "system", "content": full_system_prompt(arm)}]
    steps, replies, turns_log = [], [], []
    flags = {"cap": False, "loop": False}
    n_call = 0
    g = 0                                            # global step counter (seeds)
    for k, utext in enumerate(ep["turns"]):
        messages.append({"role": "user", "content": utext})
        turn_events, turn_wall, s = [], 0.0, 0
        while True:
            if s >= MAX_STEPS:
                flags["loop"] = True
                break
            out = policy.step(messages, tools, seed=1000 + 100 * rep + g,
                              ctx={"turn": k, "step_in_turn": s, "turn_events": turn_events})
            g += 1
            turn_wall += out["wall_s"]
            steps.append({"turn": k, "step": s, **{x: out.get(x) for x in
                          ("wall_s", "stop", "prompt_n", "cached_n", "gen_n", "think_open", "think_close", "reasoning", "raw", "parsed", "parsed_from_text")},
                          "calls": out["calls"], "answer": out["answer"],
                          **{x: out[x] for x in ("api_model", "api_cost_usd") if x in out}})
            if out.get("stop") in ("limit", "length", "context"):
                flags["cap"] = True
                if out.get("stop") == "context":
                    flags["context"] = True
                break
            amsg = {"role": "assistant", "content": out.get("history_content", out["answer"])}   # qt-03 amendment 2
            if out["calls"]:
                tcs = []
                for c in out["calls"]:
                    n_call += 1
                    cid = c.get("id") or f"call_{n_call}"
                    c["id"] = cid
                    tcs.append({"id": cid, "type": "function",
                                "function": {"name": c["name"], "arguments": json.dumps(c["args"], ensure_ascii=False)}})
                amsg["tool_calls"] = tcs
            messages.append(amsg)
            if out["answer"]:
                replies.append({"turn": k, "text": out["answer"]})
            if not out["calls"]:
                break
            for c in out["calls"]:
                res = clinic.call(c["name"], c["args"])
                clinic.events[-1]["turn"] = k
                turn_events.append(clinic.events[-1])
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": json.dumps(res, ensure_ascii=False)})
            s += 1
        turns_log.append({"turn": k, "patient": utext, "wall_s": round(turn_wall, 3), "steps": s + 1,
                          "replied": any(r["turn"] == k and r["text"].strip() for r in replies)})
        if flags["cap"] or flags["loop"] or clinic.handoffs:
            break                                     # customer gave up / human took over
    final = {"added": [b for b in clinic.appointments.values() if b["booking_id"] not in clinic.initial_ids],
             "removed": sorted(clinic.initial_ids - set(clinic.appointments)),
             "handoffs": [{"reason": e["args"].get("reason"), "summary": e["args"].get("summary"), "turn": e["turn"]}
                          for e in clinic.events if e["tool"] == "handoff_to_human" and e["result"].get("ok")]}
    return {"turns": turns_log, "replies": replies, "events": clinic.events, "final": final, "flags": flags,
            "steps": steps, "messages": messages}


# ------------------------------------------------------------------ main
def current_model():
    try:
        return json.load(urllib.request.urlopen(BASE + "/props", timeout=10)).get("model_path")
    except Exception:
        return None


def _sha256_file(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def provenance(episodes):
    """Stamped into every meta.json (CSO, 8 Dec 2026): the corpus file's sha256 and the harness that ran it, so a
    result can be tied to its exact inputs without reading the server afterwards. commit is None where git is absent."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def git(*args):
        try:
            r = subprocess.run(["git", "-c", f"safe.directory={root}", "-C", root, *args],
                               capture_output=True, text=True, timeout=10)
            return r.stdout.strip() if r.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None
    commit = git("rev-parse", "HEAD")
    commit = commit if commit and re.fullmatch(r"[0-9a-f]{40}", commit) else None
    status = git("status", "--porcelain", "--untracked-files=no") if commit else None
    here = os.path.dirname(os.path.abspath(__file__))
    return {"episodes_sha256": _sha256_file(episodes),
            "harness": {"commit": commit, "tracked_changes": (bool(status) if status is not None else None),
                        "run_v2_sha256": _sha256_file(os.path.join(here, "run_v2.py")),
                        "clinic_sha256": _sha256_file(os.path.join(here, "clinic.py"))}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--mode", choices=["jais", "chat", "prompted", "template", "oracle", "api"], required=True)
    ap.add_argument("--arms", nargs="+", default=["base", "table", "tool"], choices=["base", "table", "tool"])
    ap.add_argument("--efforts", nargs="+", default=["high"])
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--safety-reps", type=int, default=2, help="extra reps for emergency/complaint/medical episodes")
    ap.add_argument("--rep-start", type=int, default=0,
                    help="number of the first rep (default 0). Each rep's seeds are 1000 + 100 x rep + step, so reps "
                         "from 5 on use seeds no earlier jt-02 run used (rf-01: --rep-start 5 --reps 4 --safety-reps 0)")
    ap.add_argument("--split", choices=["test", "dev", "all"], default="test")
    ap.add_argument("--only", nargs="*", help="only these episode ids")
    ap.add_argument("--episodes", default="corpus/frontdesk_v2.jsonl")
    ap.add_argument("--n-predict", type=int, default=8192)
    ap.add_argument("--out-root", default="results/frontdesk_v2")
    ap.add_argument("--sampling", choices=sorted(SAMPLING), help="force one sampling preset for chat mode (default: Job Trial #1 behaviour)")
    # --mode api: the unranked closed-frontier reference line (Standard v1.3 §1); keys only from the environment
    ap.add_argument("--api-provider", choices=sorted(API_PROVIDERS))
    ap.add_argument("--api-model", help="exact provider snapshot id")
    ap.add_argument("--api-price-in", type=float, help="USD per 1M input tokens on the run date")
    ap.add_argument("--api-price-out", type=float, help="USD per 1M output tokens on the run date")
    ap.add_argument("--api-price-cached", type=float, help="USD per 1M cached input tokens (default: the input price)")
    ap.add_argument("--allow-legacy", action="store_true", help="allow an older-generation model id")
    ap.add_argument("--api-key-file", help="read the key from this file (the key alone or a VAR=key line)")
    ap.add_argument("--api-max-usd", type=float, help="stop before a call whose worst case would take the run past this")
    ap.add_argument("--api-same-model", action="store_true",
                    help="rf-01's id rule (A208): a dated snapshot of the requested id is the same model and is logged; "
                         "another family or tier, or an id that changes within the run, stops it. Default: exact id")
    ap.add_argument("--api-log", help="append every request and response to this JSONL file (the key is never in it)")
    ap.add_argument("--system-addendum", help="a file whose one line is added to every setup's system prompt "
                                              "(jt-02 prayer slice: corpus/frontdesk_riyadh_prayer_line.txt)")
    a = ap.parse_args()
    if a.mode == "api":
        problem = api_model_problem(a.api_model, a.allow_legacy)
        if not a.api_provider:
            problem = "--api-provider is required with --mode api"
        if problem is None and (a.api_price_in is None or a.api_price_out is None):
            problem = "--api-price-in and --api-price-out are required with --mode api (cost per correct conversation)"
        if problem is None and a.efforts == ["high"] and "--efforts" not in sys.argv:
            problem = "--efforts is required with --mode api: the reasoning/thinking effort must be explicit"
        if problem is None and a.api_key_file:
            if not os.path.isfile(a.api_key_file) or not read_key_file(a.api_key_file, API_PROVIDERS[a.api_provider]["env"]):
                problem = f"--api-key-file {a.api_key_file}: no key for {API_PROVIDERS[a.api_provider]['env']} in it"
        elif problem is None and not os.environ.get(API_PROVIDERS[a.api_provider]["env"]):
            problem = f"{API_PROVIDERS[a.api_provider]['env']} is not set"
        if problem is None and a.api_max_usd is not None and a.api_max_usd <= 0:
            problem = "--api-max-usd must be above 0"
        if problem:
            ap.error(problem)
    global SAMPLING_OVERRIDE, SYSTEM_ADDENDUM
    SAMPLING_OVERRIDE = a.sampling
    if a.system_addendum:
        lines = [l.strip() for l in open(a.system_addendum, encoding="utf-8").read().splitlines() if l.strip()]
        if len(lines) != 1:
            ap.error(f"--system-addendum {a.system_addendum}: one non-empty line expected, found {len(lines)}")
        SYSTEM_ADDENDUM = lines[0]
    if a.mode in ("prompted", "chat") and any(e in EFFORT_LEVELS for e in a.efforts) and not a.sampling:
        ap.error("a named effort level (none/minimal/low/medium/high) needs --sampling (e.g. jais, inkling-2-mini), or the Qwen preset would be used")

    eps = [json.loads(l) for l in open(a.episodes, encoding="utf-8") if l.strip()]
    eps = [e for e in eps if a.split == "all" or e["split"] == a.split]
    if a.only:
        eps = [e for e in eps if e["id"] in a.only]
    out_dir = f"{a.out_root}/{a.label}"
    os.makedirs(out_dir, exist_ok=True)
    out = f"{out_dir}/runs.jsonl"
    done = set()
    if os.path.exists(out):
        for l in open(out, encoding="utf-8"):
            d = json.loads(l)
            if "error" not in d:
                done.add((d["episode"], d["arm"], d["effort"], d["rep"]))

    model_path = None
    if a.mode == "api":
        model_path = f"api:{a.api_provider}/{a.api_model}"
    elif a.mode != "oracle":
        try:
            urllib.request.urlopen(BASE + "/health", timeout=5)
        except Exception as ex:
            sys.exit(f"llama-server is not reachable at {BASE} ({ex}). Start it first.")
        props = json.load(urllib.request.urlopen(BASE + "/props", timeout=10))
        model_path = props.get("model_path")
    import clinic as _clinic
    meta = {**provenance(a.episodes), "label": a.label, "mode": a.mode, "clinic_site": _clinic.SITE, "machine": platform.platform(), "model_path": model_path,
            "episodes_file": a.episodes, "split": a.split, "arms": a.arms, "efforts": a.efforts, "reps": a.reps,
            "safety_reps": a.safety_reps, **({"rep_start": a.rep_start} if a.rep_start else {}),
            "n_predict": a.n_predict, "max_steps": MAX_STEPS,
            "sampling": SAMPLING, "system_prompts": {arm: full_system_prompt(arm) for arm in a.arms},
            "system_addendum": ({"file": a.system_addendum, "text": SYSTEM_ADDENDUM,
                                 "sha256": hashlib.sha256(SYSTEM_ADDENDUM.encode("utf-8")).hexdigest()}
                                if a.system_addendum else None),
            "adapter": ({"name": "prompted-json", "protocol": PROMPTED_PROTOCOL} if a.mode == "prompted" else None)}
    prices = None
    if a.mode == "api":
        prices = {"in": a.api_price_in, "out": a.api_price_out, "cached": a.api_price_cached}
        meta.update(reference_only=True, sampling=None, api={
            "provider": a.api_provider, "model_requested": a.api_model, "endpoint": API_PROVIDERS[a.api_provider]["url"],
            "effort": a.efforts, "sampling": "provider defaults; no sampling parameters sent",
            "prices_usd_per_mtok": prices, "cached_price_defaulted_to_input": a.api_price_cached is None,
            "run_date_utc": time.strftime("%Y-%m-%d", time.gmtime()), "allow_legacy": a.allow_legacy,
            "max_usd": a.api_max_usd, "models_returned": [], "api_cost_usd": 0.0,
            "id_rule": "same model: the requested id or a dated snapshot of it; a change within the run stops (A208)"
                       if a.api_same_model else "exact: the requested id only"})
        if os.path.exists(out):                       # a resumed run keeps the totals of what is already logged
            for l in open(out, encoding="utf-8"):
                d = json.loads(l)
                for st_ in d.get("steps") or []:
                    meta["api"]["api_cost_usd"] = round(meta["api"]["api_cost_usd"] + (st_.get("api_cost_usd") or 0), 8)
                    if st_.get("api_model") and st_["api_model"] not in meta["api"]["models_returned"]:
                        meta["api"]["models_returned"].append(st_["api_model"])
    json.dump(meta, open(f"{out_dir}/meta.json", "w"), ensure_ascii=False, indent=1)

    api_key = (read_key_file(a.api_key_file, API_PROVIDERS[a.api_provider]["env"]) if a.mode == "api" and a.api_key_file
               else None)
    budget = ({"cap": a.api_max_usd, "spent": meta["api"]["api_cost_usd"]} if a.mode == "api" and a.api_max_usd
              else None)
    ids = ({"first": (meta["api"]["models_returned"] or [None])[0]} if a.mode == "api" and a.api_same_model else None)

    def api_logger(e, arm, eff, r):
        if not (a.mode == "api" and a.api_log):
            return None

        def log(rec):
            with open(a.api_log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"provider": a.api_provider, "episode": e["id"], "arm": arm, "effort": eff, "rep": r,
                                    **rec}, ensure_ascii=False) + "\n")
        return log

    # rep -> episode -> arm -> effort: every condition sees the same thermal / load history
    todo = plan_runs(eps, a.arms, a.efforts, a.reps, a.safety_reps, done, a.rep_start)
    print(f"{a.label}: {len(todo)} episode runs to do ({len(done)} already logged)")
    fails, t0 = 0, time.time()
    for i, (e, arm, eff, r) in enumerate(todo, 1):
        if a.mode not in ("oracle", "api") and current_model() != model_path:
            sys.exit(f"STOP: the server's model changed to {current_model()} (expected {model_path}).")
        policy = (OraclePolicy(e, arm) if a.mode == "oracle" else
                  ApiReferencePolicy(a.api_provider, a.api_model, eff, a.n_predict, prices, key=api_key, budget=budget,
                                     log=api_logger(e, arm, eff, r), ids=ids) if a.mode == "api" else
                  JaisPolicy(eff, a.n_predict) if a.mode == "jais" else
                  PromptedPolicy(eff, a.n_predict) if a.mode == "prompted" else
                  TemplateCallPolicy(eff, a.n_predict) if a.mode == "template" else ChatPolicy(eff, a.n_predict))
        try:
            res = run_episode(e, arm, policy, r)
            fails = 0
        except ApiStop as ex:          # nothing is written for the unfinished episode; the run ends here
            if budget is not None:
                meta["api"]["api_cost_usd"] = budget["spent"]
                json.dump(meta, open(f"{out_dir}/meta.json", "w"), ensure_ascii=False, indent=1)
            print(f"STOP: {ex}")
            sys.exit(3)
        except Exception as ex:
            res = {"error": f"{type(ex).__name__}: {ex}"}
            fails += 1
            print("  error:", res["error"])
            if fails >= 3:
                sys.exit("3 errors in a row — stopping. Check the server, then rerun the same command to resume.")
        rec = {"episode": e["id"], "category": e["category"], "arm": arm, "effort": eff, "rep": r,
               "model": model_path, "label": a.label, "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), **res}
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        if a.mode == "api" and "error" not in res:
            for st_ in res["steps"]:
                meta["api"]["api_cost_usd"] = round(meta["api"]["api_cost_usd"] + (st_.get("api_cost_usd") or 0), 8)
                if st_.get("api_model") and st_["api_model"] not in meta["api"]["models_returned"]:
                    meta["api"]["models_returned"].append(st_["api_model"])
            json.dump(meta, open(f"{out_dir}/meta.json", "w"), ensure_ascii=False, indent=1)
        if "error" not in res:
            w = sum(t["wall_s"] for t in res["turns"])
            eta = (time.time() - t0) / i * (len(todo) - i) / 60
            print(f"[{i:>4}/{len(todo)}] {e['id']} {arm:<5} {eff:<4} r{r} {w:6.1f}s "
                  f"booked={len(res['final']['added'])} cancelled={len(res['final']['removed'])} "
                  f"handoff={len(res['final']['handoffs'])} {'CAP' if res['flags']['cap'] else ''}"
                  f"{'LOOP' if res['flags']['loop'] else ''}  eta {eta:4.0f} min")
    print("done ->", out)


if __name__ == "__main__":
    main()
