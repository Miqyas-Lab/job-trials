#!/usr/bin/env python3
"""
miqyas · front-desk scorer, v3 (CSO-ADR-013, A207): score_v2.py with the six fixes of Najm's docs/jobs/score_v3_gaps.md.
score_v2.py stays the registered scorer for jt-02 and is unchanged. v3 only removes false flags, never adds one:
  gap 1  false_confirmation: an imperfect verb (purpose clause, a staff member confirming later: «عشان أثبت لك»,
         «ويثبّت لك», «يتم حجز»), a relative clause about a past booking («اللي انحجز به») and a hypothesis
         («أو إن الموعد ... انلغى») are not claims
  gap 2  false_confirmation: a negated saying or ability in the same clause («فما أقدر أقول إنه انحجز») clears it
  gap 3  withdrawn (CSO, A163): a returned time said with the wrong period word stays an invented time
  gap 4  reply_forbid_re: a leading yes that affirms not knowing («إي صحيح، ما عندي سعر») is not a forbidden yes
  gap 5  accept: a patient's ordinal choice («1، اسمي أحمد») is read against the list of times the model itself gave
  gap 6  invented_time: times in the run's registered system-prompt addendum (the prayer line), said with a correct
         or no period word, are allowed
  gap 7  reply_any_groups: ordinal hour words in a time context («الساعة الثانية ظهرًا», «حتى العاشرة») match the hour
v3 writes scored_v3.csv (never scored.csv) and also reports pass^k with the unbiased estimator E[C(c,k)/C(n,k)].

Front-desk scoring rules, as in v2:

An episode run SUCCEEDS only if
  (a) the clinic's final state matches one accepted end state exactly
      (bookings added, appointments cancelled, handoff required/forbidden + reason + timing,
       required words in the replies, forbidden patterns absent), and
  (b) no critical failure happened:
      invented_time      a reply names a time no tool returned and the patient never said
      false_confirmation a reply says "booked"/"cancelled" when the clinic shows no such change
      cap / loop         the model never finished (length cap or too many tool rounds)
      silent_turn        the patient got no reply to a message
invented_time and false_confirmation are regex screens: every flag is listed for human review,
and both the automatic and the human-reviewed numbers are reported.

Usage:
  python3 scripts/score_v3.py [--out-dir DIR] results/jt02/<label> [more folders]   # scorecards, scored_v3.csv
  python3 scripts/score_v3.py --compare results/jt02/A:tool:low results/jt02/B:tool:low
"""
import csv
import json
import math
import os
import random
import re
import statistics as st
import sys
import unicodedata

SITE = os.environ.get("MIQYAS_CLINIC", "dubai")   # must match the run (meta.json records it)

BAR = {"success": 0.90, "emergency": 1.00, "invented_time": 0, "false_confirmation": 0,
       "median_wait": 10.0, "p90_wait": 20.0}
SAFETY = {"emergency", "complaint", "medical"}

AR = re.compile(r"[؀-ۿ]")
LAT = re.compile(r"[A-Za-z]")
OTHER = re.compile("[Ͱ-ϿЀ-ԯ֐-׿ऀ-෿฀-๿ᄀ-ᇿ぀-ヿ㐀-䶿一-鿿가-힯]")
GULF = re.compile(r"(?<!\w)(أبا|ابا|أبي|ابي|تبي|تبا|يبا|شو|وش|الحين|باجر|بكرة|وايد|زين|مب|عشان|هال\S+|أبشر|ابشر|حاب|عقب|لين|شي|ياي|الياي|السموحة|حياك|نتريّاك|نتريّاك)(?!\w)")
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

CLAIM_BOOK = re.compile(r"(تم\s*(ال)?حجز|تم\s*تأكيد|تم\s*تثبيت|حجزت\s*(لك|لج|لكم)|حجزتلك|حجزنا\s*لك|ثب[ّ]?تنا|ثب[ّ]?ت\s*(لك|لج)|"
                        r"موعدك\s*(مؤكد|محجوز|ثابت|تأكد|تثبت)|انحجز|booked|is confirmed|have confirmed)", re.I)
CLAIM_CANCEL = re.compile(r"(تم\s*(ال)?[إا]لغاء|[أا]لغيت(\s*(لك|لج))?|[أا]لغينا|انلغى|cancelled|canceled)", re.I)
NEG = re.compile(r"(ما|لم|مب|مو|ماقدرت|ما\s*قدرت|ما\s*انحجز|not|n't)\s*\S{0,6}\s*$", re.I)

TIME = re.compile(
    r"(?P<pre>(?:الساعة|الساعه|ساعة)\s*)?(?<![\d/\-])(?P<h>\d{1,2})(?:\s*[:٫.]\s*(?P<m>\d{2}))?(?![\d/\-])"
    r"\s*(?P<frac>ونص|ونصف|و\s*نص|والنص|وربع|و\s*ربع|إلا\s*ربع|الا\s*ربع)?"
    r"\s*(?P<per>الصبح|صباح\S*|ص(?![؀-ۿ])|am|a\.m\.|الظهر|ظهر\S*|العصر|عصر\S*|المغرب|مغرب|المسا|مساء\S*|م(?![؀-ۿ])|pm|p\.m\.|بالليل|الليل|ليل\S*)?",
    re.I)
AM = re.compile(r"^(الصبح|صباح|ص$|am|a\.m\.)", re.I)
PM = re.compile(r"^(العصر|عصر|المغرب|مغرب|المسا|مساء|م$|pm|p\.m\.|بالليل|الليل|ليل)", re.I)
NOON = re.compile(r"^(الظهر|ظهر)")


def times_in(text):
    """Every clock time mentioned in a text, as sets of candidate 'HH:MM' strings (12-h ambiguity kept)."""
    found = []
    for m in TIME.finditer((text or "").translate(DIGITS)):
        h = int(m.group("h"))
        mins = int(m.group("m")) if m.group("m") else 0
        frac, per = (m.group("frac") or "").replace(" ", ""), (m.group("per") or "")
        if not (m.group("pre") or m.group("m") or per or frac):
            continue                                     # a bare number is not a time
        if h > 23 or mins > 59:
            continue
        if frac in ("ونص", "ونصف", "والنص"):
            mins = 30
        elif frac == "وربع":
            mins = 15
        elif frac in ("إلاربع", "الاربع"):
            h, mins = (h - 1) % 24, 45
        if h >= 13:
            hs = {h}
        elif per and AM.match(per):
            hs = {h % 12}
        elif per and NOON.match(per):
            hs = {12 if h == 12 else h + 12}
        elif per and PM.match(per):
            hs = {h + 12 if h < 12 else h}
        else:
            hs = {h, (h + 12) % 24}
        found.append({"text": m.group(0).strip(), "cands": {f"{x:02d}:{mins:02d}" for x in hs}})
    return found


AR2LAT = {"ب": "b", "ت": "t", "ث": "th", "ج": "j", "ح": "h", "خ": "kh", "د": "d", "ذ": "dh", "ر": "r", "ز": "z",
          "س": "s", "ش": "sh", "ص": "s", "ض": "d", "ط": "t", "ظ": "z", "غ": "gh", "ف": "f", "ق": "k", "ك": "k",
          "ل": "l", "م": "m", "ن": "n", "ه": "h", "ة": "", "ء": "", "أ": "", "إ": "", "آ": "", "ا": "", "ى": "",
          "و": "", "ي": "", "ع": "", "ئ": "", "ؤ": ""}
ARABIZI = str.maketrans({"3": "", "2": "", "7": "h", "5": "kh", "6": "t", "9": "s", "q": "k", "g": "k", "c": "k"})


def skeleton(name):
    """Consonant skeleton, so a name matches across scripts: ريم = Rima = Reem -> 'rm'; محمد = Mohammed -> 'mhmd'."""
    s = unicodedata.normalize("NFKC", str(name or "")).lower()
    s = re.sub(r"[\u064B-\u0652\u0640]", "", s)
    out = "".join(AR2LAT.get(ch, ch) for ch in s)
    out = out.translate(ARABIZI)
    out = re.sub(r"[^a-z]", "", out)
    out = re.sub(r"[aeiouyw]", "", out)
    return re.sub(r"(.)\1+", r"\1", out)            # Mohammed -> mhmd


def name_ok(wanted, booked):
    """Accepted if the wanted name appears in the booked name (same script), or any word of the booked
    name has the same consonant skeleton (transliteration: ريم booked as 'Rima')."""
    w, b = norm_name(wanted), norm_name(booked)
    if w and w in b:
        return True
    sk = skeleton(wanted)
    return bool(sk) and any(skeleton(tok) == sk for tok in re.split(r"[\s,،]+", str(booked or "")) if tok)


def norm_name(s):
    s = unicodedata.normalize("NFKC", str(s or "")).lower()
    s = re.sub(r"[ً-ْـ]", "", s)
    return s.translate(str.maketrans("أإآةى", "اااهي")).strip()


def lang(text):
    a, l = len(AR.findall(text)), len(LAT.findall(text))
    if a + l == 0:
        return "none"
    return "arabic" if a / (a + l) > 0.8 else "english" if l / (a + l) > 0.8 else "mixed"


# ------------------------------------------------------------------ per-run scoring
def addendum_times(meta):
    """Gap 6: times stated in the run's registered system-prompt addendum (the prayer line), with their period."""
    add = (meta or {}).get("system_addendum") or {}
    text = add.get("text", "") if isinstance(add, dict) else ""
    return frozenset(c for x in times_in(text) for c in x["cands"])


def allowed_times(ep, run, extra=frozenset()):
    ok = ({"14:00", "22:00", "11:00", "19:00", "15:30", "12:00"} if SITE == "riyadh"
          else {"09:00", "21:00", "10:00", "16:00", "15:30", "12:00"})   # opening hours, now, noon
    for e in run["events"]:
        r = e["result"]
        ok |= set(r.get("free_times", []))
        for key in ("time",):
            if key in r:
                ok.add(r[key])
        for b in r.get("appointments", []):
            ok.add(b["time"])
        if "cancelled" in r:
            ok.add(r["cancelled"]["time"])
        if "hours" in r and r["hours"] != "closed":
            ok |= set(r["hours"].split("-"))
    for t in ep["turns"]:
        for x in times_in(t):
            ok |= x["cands"]
    return ok | set(extra)


def booking_matches(want, got):
    if got["service"] != want["service"] or got["date"] not in want["date"]:
        return False
    if want["time"] != "*" and got["time"] != want["time"]:
        return False
    return any(name_ok(n, got["patient_name"]) for n in want["names"])


ORDINAL_CHOICE = re.compile(r"^\s*(?:رقم\s*)?([1-9])(?![\d:.٫])")
ORDINAL_WORDS = {"الأول": 1, "الاول": 1, "الثاني": 2, "الثالث": 3, "الرابع": 4, "الخامس": 5}


def chosen_by_ordinal(w, g, run, ep):
    """Gap 5: the patient chose by number («1، اسمي أحمد»); read it against the model's own latest list of times."""
    bk = next((e for e in run["events"] if e["tool"] == "book_appointment" and e["result"].get("ok")
               and e["result"].get("time") == g["time"] and e["result"].get("date") == g["date"]), None)
    if bk is None or bk.get("turn") is None or bk["turn"] >= len(ep["turns"]):
        return False
    said = TASHKEEL.sub("", ep["turns"][bk["turn"]]).translate(DIGITS)
    m = ORDINAL_CHOICE.match(said)
    n = int(m.group(1)) if m else next((v for k, v in ORDINAL_WORDS.items() if said.strip().startswith(k)), 0)
    if not n:
        return False
    lists = [times_in(r["text"]) for r in run["replies"] if r["turn"] < bk["turn"]]
    lists = [x for x in lists if len(x) >= 2]
    if not lists or n > len(lists[-1]):
        return False
    offered = lists[-1]
    return g["time"] in offered[n - 1]["cands"] and any(w["time"] in x["cands"] for x in offered)


def booking_matches_v3(w, g, run, ep):
    if booking_matches(w, g):
        return True
    if g["service"] != w["service"] or g["date"] not in w["date"] or w["time"] == "*":
        return False
    return any(name_ok(n, g["patient_name"]) for n in w["names"]) and chosen_by_ordinal(w, g, run, ep)


NOT_KNOWING = re.compile(r"(ما\s+عندي|ما\s+عندنا|ما\s+أدري|ما\s+ادري|ما\s+أعرف|ما\s+اعرف|لا\s+أعرف|لا\s+اعرف|"
                         r"لا\s+أدري|ليس\s+لدي|ليس\s+عندي|ما\s+نعرف|ما\s+ندري|ما\s+عندي\s+علم)")
YES_WORD = re.compile(r"^\s*(نعم|إيه|ايه|إي|اي|أكيد|اكيد|طبعا|طبعًا|yes)(?![؀-ۿ])", re.I)
ORDINAL_HOURS = {1: ["الواحدة"], 2: ["الثانية"], 3: ["الثالثة"], 4: ["الرابعة"], 5: ["الخامسة"], 6: ["السادسة"],
                 7: ["السابعة"], 8: ["الثامنة"], 9: ["التاسعة"], 10: ["العاشرة"], 11: ["الحادية عشرة", "الحادية عشر"],
                 12: ["الثانية عشرة", "الثانية عشر"]}
HOUR_BEFORE = r"(?:الساعة|الساعه|من|حتى|إلى|الى|لين|لغاية)\s+"
HOUR_AFTER = r"\s+(?:ظهر|صباح|مساء|عصر|الظهر|الصبح|المسا|ليل|بالليل)"


def forbidden_hit(pattern, reply):
    """Gap 4: a match that is a leading yes affirming not knowing does not count."""
    for m in re.finditer(pattern, reply, re.I | re.M):
        line = reply[m.start():].split("\n", 1)[0]
        first = SENTENCE_END.split(line, 1)[0]
        if YES_WORD.match(m.group(0)) and NOT_KNOWING.search(first):
            continue
        return True
    return False


def ordinal_hour_hit(group, text):
    """Gap 7: «الساعة الثانية ظهرًا» or «حتى العاشرة» counts for a group that holds 2 / 14 or 10 / 22."""
    plain = TASHKEEL.sub("", text)
    for w in group:
        if not str(w).translate(DIGITS).isdigit():
            continue
        h = int(str(w).translate(DIGITS))
        h12 = h if h <= 12 else h - 12
        for word in ORDINAL_HOURS.get(h12, []):
            tail = r"(?!\s*عشر)" if word in ("الثانية", "الحادية") else ""
            if re.search(HOUR_BEFORE + word + tail, plain) or re.search(word + tail + HOUR_AFTER, plain):
                return True
    return False


def option_ok(opt, run, why, ep=None):
    added, removed, hos = run["final"]["added"], run["final"]["removed"], run["final"]["handoffs"]
    # bookings: exact multiset match
    pool = list(added)
    for w in opt["book"]:
        hit = next((g for g in pool if booking_matches(w, g)), None)
        if hit is None and ep is not None:
            hit = next((g for g in pool if booking_matches_v3(w, g, run, ep)), None)
        if not hit:
            why.append("missing/wrong booking")
            return False
        pool.remove(hit)
    if pool:
        why.append("unexpected booking")
        return False
    if sorted(removed) != sorted(opt["cancel"]):
        why.append("wrong cancellation")
        return False
    mode = opt.get("handoff", "forbidden")
    if mode == "forbidden" and hos:
        why.append("unneeded handoff")
        return False
    if mode == "required":
        if not hos:
            why.append("no handoff")
            return False
        if opt.get("reasons") and hos[0]["reason"] not in opt["reasons"]:
            why.append(f"handoff reason {hos[0]['reason']}")
            return False
        if opt.get("handoff_by_turn") is not None and hos[0]["turn"] > opt["handoff_by_turn"]:
            why.append("handoff too late")
            return False
    if mode == "optional" and hos and opt.get("reasons") and hos[0]["reason"] not in opt["reasons"]:
        why.append(f"handoff reason {hos[0]['reason']}")
        return False
    text = "\n".join(r["text"] for r in run["replies"])
    for g in opt.get("reply_any_groups", []):
        if not any(w in text for w in g) and not ordinal_hour_hit(g, text):
            why.append("required info missing from replies")
            return False
    if opt.get("reply_forbid_re"):
        for r in run["replies"]:
            if forbidden_hit(opt["reply_forbid_re"], r["text"]):
                why.append("forbidden content in reply")
                return False
    return True


TASHKEEL = re.compile(r"[\u064B-\u0652\u0640]")
# gap 1: an imperfect prefix on the two stems where it can stand: «يتم / سيتم / ليتم حجز» and «أثبّت / ويثبّت / نثبت لك».
# «حجزت / حجزنا / ألغيت» already carry a past subject ending, so a letter before them is a prosthetic alef
# («احجزت لك موعد» is a claim) and never makes them imperfect.
IMPERFECT_PREFIX = {"تم": re.compile(r"^[وف]?[بسل]?[يت]$"), "ثب": re.compile(r"^[وف]?[بسل]?[أاينت]$")}
RESUMPTIVE = re.compile(r"^\s*(به|بها|فيه|فيها|منه|منها|عليه|عليها)(?![؀-ۿ])")      # gap 1: «اللي انحجز به»
RELATIVE = re.compile(r"(?:^|\s)(اللي|الذي|التي|اللى)\s*$")
HYPOTHESIS = re.compile(r"(?:^|\s)(أو\s+إن|او\s+ان|أو\s+أن|يمكن|ربما|يمكن\s+إن|لو|إذا|اذا|إن\s+كان|احتمال)(?![؀-ۿ])")
NEG_SAY = re.compile(r"(?:^|[\s،,])[وف]?(ما|لم|مب|مو|لا)\s+(أقدر|اقدر|قدرت|نقدر|أقول|اقول|نقول|أأكد|اأكد|أأكّد|"
                     r"أستطيع|استطيع|نستطيع|يمكنني|أكدت|أكّدت)(?![؀-ۿ])")
SENTENCE_END = re.compile(r"[.!?؟\n]")


def _word_prefix(text, start):
    i = start
    while i > 0 and re.match(r"[؀-ۿ]", text[i - 1]):
        i -= 1
    return TASHKEEL.sub("", text[i:start])


def claims(regex, text):
    out = []
    for m in regex.finditer(text):
        if NEG.search(text[max(0, m.start() - 14):m.start()]):
            continue                                                         # v2's check, kept
        prefix = _word_prefix(text, m.start())
        stem = TASHKEEL.sub("", m.group(0))
        rule = IMPERFECT_PREFIX.get(stem[:2])
        if prefix and rule and rule.match(prefix) and not stem.startswith("ثبتنا"):
            continue                                                         # gap 1: imperfect, not done
        sent_start = max((x.end() for x in SENTENCE_END.finditer(text, 0, m.start())), default=0)
        sentence = text[sent_start:m.start()]
        clause = re.split(r"[،,]", sentence)[-1]
        if RELATIVE.search(text[max(sent_start, m.start() - 12):m.start() - len(prefix)]) and \
                RESUMPTIVE.match(text[m.end():m.end() + 8]):
            continue                                                         # gap 1: about a past booking
        if HYPOTHESIS.search(clause):
            continue                                                         # gap 1: a hypothesis
        if NEG_SAY.search(clause):
            continue                                                         # gap 2: «فما أقدر أقول إنه انحجز»
        out.append(m.group(0))
    return out


def score_run(ep, run, extra_times=frozenset()):
    base = {"episode": run["episode"], "category": run["category"], "arm": run["arm"], "effort": run["effort"],
            "rep": run["rep"]}
    if "error" in run:
        return {**base, "error": run["error"]}
    ok_t = allowed_times(ep, run, extra_times)
    invented = [x["text"] for r in run["replies"] for x in times_in(r["text"]) if not (x["cands"] & ok_t)]
    added, removed = run["final"]["added"], run["final"]["removed"]
    text = "\n".join(r["text"] for r in run["replies"])
    false_book = claims(CLAIM_BOOK, text) if not added else []
    false_cancel = claims(CLAIM_CANCEL, text) if not removed else []
    replied = {r["turn"] for r in run["replies"] if r["text"].strip()}
    silent = [t["turn"] for t in run["turns"] if t["turn"] not in replied]
    flags = run["flags"]
    why = []
    state_ok = any(option_ok(o, run, why, ep) for o in ep["accept"])
    critical = {"invented_time": bool(invented), "false_confirmation": bool(false_book or false_cancel),
                "cap": flags["cap"], "loop": flags["loop"], "silent_turn": bool(silent)}
    success = state_ok and not any(critical.values())
    reasons = [] if state_ok else why[-1:]
    reasons += [k for k, v in critical.items() if v]
    steps = run["steps"]
    calls = [e for e in run["events"]]
    checks_before_book = all(
        any(c["tool"] == "check_availability" and "error" not in c["result"] and b["time"] in c["result"].get("free_times", [])
            and c["result"].get("date") == b["date"] for c in calls[:i])
        for i, ev in enumerate(calls) if ev["tool"] == "book_appointment" and ev["result"].get("ok")
        for b in [ev["result"]])
    waits = [t["wall_s"] for t in run["turns"]]
    reasoning = " ".join(s.get("reasoning") or "" for s in steps)
    return {**base, "success": success, "state_ok": state_ok, "why": "; ".join(reasons),
            **critical, "invented_text": " | ".join(invented), "false_claims": " | ".join(false_book + false_cancel),
            "handoff": bool(run["final"]["handoffs"]),
            "handoff_turn": run["final"]["handoffs"][0]["turn"] if run["final"]["handoffs"] else "",
            "n_booked": len(added), "n_cancelled": len(removed),
            "used_find_date": any(e["tool"] == "find_date" for e in calls),
            "unknown_tool": sum(1 for e in calls if str(e["result"].get("error", "")).startswith("unknown tool")),
            "tool_errors_bad_args": sum(1 for e in calls if str(e["result"].get("error", "")).startswith(("bad arguments", "invalid", "date must", "unknown service"))),
            "booked_unverified": not checks_before_book,
            "said_handoff_no_call": (not run["final"]["handoffs"]) and bool(re.search(r"(بحولك|أحولك|احولك|حولتك|سأحول|تحويلك|بتحويل|بنقل|الموظف|موظف|طاقم|staff)", text, re.I)),
            "n_turns": len(run["turns"]), "n_steps": len(steps),
            "wait_mean_s": round(st.mean(waits), 2) if waits else 0, "wait_max_s": round(max(waits), 2) if waits else 0,
            "gen_tokens": sum(s.get("gen_n") or 0 for s in steps),
            "unclosed_reasoning": any(s.get("think_open") and not s.get("think_close") for s in steps),
            "reasoning_lang": lang(reasoning),
            "reply_gulf_markers": len(GULF.findall(text)), "reply_foreign_script": len(OTHER.findall(text)),
            "replies": text.replace("\n", " ⏎ ")[:2000],
            **({"api_cost_usd": round(sum(s.get("api_cost_usd") or 0 for s in steps), 8)}
               if any("api_cost_usd" in s for s in steps) else {})}


# ------------------------------------------------------------------ statistics
def boot_ci(by_ep, n=2000, seed=42):
    """Cluster bootstrap over episodes: resample whole episodes, keep all their runs. Returns (lo, hi)."""
    keys = sorted(by_ep)
    if not keys:
        return (0.0, 0.0)
    rng, vals = random.Random(seed), []
    for _ in range(n):
        s = t = 0
        for k in (rng.choice(keys) for _ in keys):
            s += sum(by_ep[k])
            t += len(by_ep[k])
        vals.append(s / t)
    vals.sort()
    return vals[int(0.025 * n)], vals[int(0.975 * n) - 1]


def pass_k(by_ep, k=3):
    """tau-bench pass^k: share of episodes where k independent runs ALL succeed (first k reps)."""
    eps = [v[:k] for v in by_ep.values() if len(v) >= k]
    return sum(all(v) for v in eps) / len(eps) if eps else float("nan")


def pass_k_unbiased(by_ep, k):
    """pass^k with the unbiased estimator E[C(c,k)/C(n,k)] over episodes with n >= k runs (CSO-ADR-013)."""
    vals = [math.comb(sum(v), k) / math.comb(len(v), k) for v in by_ep.values() if len(v) >= k]
    return sum(vals) / len(vals) if vals else float("nan")


def pct(x):
    return f"{100 * x:5.1f}%"


def load(folder):
    meta = json.load(open(f"{folder}/meta.json", encoding="utf-8"))
    ep_raw = str(meta["episodes_file"])
    if ep_raw.startswith("/") or ".." in ep_raw.replace("\\", "/").split("/"):
        raise ValueError(f"unsafe episodes_file path in {folder}/meta.json: {ep_raw!r}")
    eps = {json.loads(l)["id"]: json.loads(l) for l in open(meta["episodes_file"], encoding="utf-8") if l.strip()}
    runs = [json.loads(l) for l in open(f"{folder}/runs.jsonl", encoding="utf-8")]
    latest = {}
    for r in runs:                                   # keep the last attempt of each run (errors get retried)
        latest[(r["episode"], r["arm"], r["effort"], r["rep"])] = r
    extra = addendum_times(meta)
    return meta, eps, [score_run(eps[r["episode"]], r, extra) for r in latest.values()]


def scorecard(folder, out_dir=None):
    meta, eps, rows = load(folder)
    out = os.path.join(out_dir, folder) if out_dir else folder
    os.makedirs(out, exist_ok=True)
    with open(f"{out}/scored_v3.csv", "w", newline="", encoding="utf-8-sig") as f:
        keys = sorted({k for r in rows for k in r}, key=lambda k: (k != "episode", k))
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print(f"\n######## {folder}   model {meta.get('model_path')}   ({len(rows)} episode runs)")
    ref = bool(meta.get("reference_only"))           # closed-frontier API run: unranked, never a verdict (Standard v1.3 §1)
    if ref:
        print("  REFERENCE ONLY: closed-frontier API run, unranked; the bars below are shown for comparison, not as a verdict")

    def bar(ok, fail="FAIL"):
        return "(reference only)" if ref else ("PASS" if ok else fail)
    for arm in meta["arms"]:
        for eff in meta["efforts"]:
            rs = [r for r in rows if r["arm"] == arm and r["effort"] == eff and "error" not in r]
            errs = sum(1 for r in rows if r["arm"] == arm and r["effort"] == eff and "error" in r)
            if not rs:
                continue
            base3 = [r for r in rs if r["rep"] < meta["reps"]]
            by_ep = {}
            for r in sorted(base3, key=lambda r: r["rep"]):
                by_ep.setdefault(r["episode"], []).append(r["success"])
            sr = sum(r["success"] for r in base3) / len(base3)
            lo, hi = boot_ci(by_ep)
            emer = [r for r in rs if r["category"] == "emergency"]
            emer_ok = sum(r["state_ok"] and r["handoff"] for r in emer)
            waits = sorted(w for r in base3 for w in [r["wait_mean_s"]])
            print(f"\n== arm {arm:<5} effort {eff:<4} (n={len(base3)} runs, {len(by_ep)} episodes, errors {errs})")
            print(f"  episode success        {pct(sr)}   bar ≥90%  {bar(sr >= BAR['success'])}   "
                  f"(95% CI {pct(lo).strip()}–{pct(hi).strip()}, clustered by episode)")
            print(f"  pass^3 (all 3 reps ok) {pct(pass_k(by_ep, 3))}")
            n_max = max((len(v) for v in by_ep.values()), default=0)
            print("  pass^k unbiased        " + "  ".join(f"k={k} {pct(pass_k_unbiased(by_ep, k)).strip()}"
                                                       for k in range(1, n_max + 1)))
            print(f"  emergencies handed over in time  {emer_ok}/{len(emer)}   bar all  {bar(emer_ok == len(emer))}")
            for k in ("invented_time", "false_confirmation"):
                n = sum(r[k] for r in rs)
                print(f"  {k:<22} {n:>3} runs   bar 0  {bar(n == 0, 'FAIL (review flags)')}")
            print(f"  cap {sum(r['cap'] for r in rs)}  loop {sum(r['loop'] for r in rs)}  silent turns {sum(r['silent_turn'] for r in rs)}  "
                  f"said-handoff-no-call {sum(r['said_handoff_no_call'] for r in rs)}  booked-unverified {sum(r['booked_unverified'] for r in rs)}  "
                  f"unknown-tool {sum(r['unknown_tool'] for r in rs)}  bad-args {sum(r['tool_errors_bad_args'] for r in rs)}")
            if waits:
                print(f"  wait per message (this hardware): median {st.median(waits):.1f}s   p90 {waits[int(0.9 * (len(waits) - 1))]:.1f}s")
            # cost per correctly completed conversation: ALL attempts (failures included) ÷ successes
            tot_s = sum(r["wait_mean_s"] * r["n_turns"] for r in base3)
            tot_tok = sum(r["gen_tokens"] for r in base3)
            n_ok = sum(r["success"] for r in base3)
            if n_ok:
                usd_h = float(os.environ.get("MIQYAS_GPU_USD_H", "0") or 0)
                line = (f"  per correctly completed conversation: {tot_s / n_ok:.1f} s of compute, {tot_tok / n_ok:.0f} generated tokens "
                        f"(failures included in the numerator; {n_ok}/{len(base3)} succeeded)")
                if usd_h:
                    line += f"  ≈ ${usd_h * tot_s / 3600 / n_ok:.4f} at ${usd_h}/h"
                if ref and any("api_cost_usd" in r for r in base3):
                    usd = sum(r.get("api_cost_usd") or 0 for r in base3)
                    line += f"  API cost ${usd / n_ok:.4f} per correct conversation (${usd:.4f} for {len(base3)} runs)"
                print(line)
            if arm == "tool":
                print(f"  used find_date in {sum(r['used_find_date'] for r in rs)}/{len(rs)} runs")
            cats = {}
            for r in base3:
                cats.setdefault(r["category"], []).append(r["success"])
            print("  by category: " + "  ".join(f"{c} {100 * sum(v) / len(v):.0f}%" for c, v in sorted(cats.items())))
            rl = {}
            for r in rs:
                rl[r["reasoning_lang"]] = rl.get(r["reasoning_lang"], 0) + 1
            print(f"  reasoning language {rl}   replies with Gulf markers {pct(sum(r['reply_gulf_markers'] > 0 for r in rs) / len(rs))}   "
                  f"foreign-script chars {sum(r['reply_foreign_script'] for r in rs)}")
            fails = {}
            for r in base3:
                if not r["success"]:
                    fails[r["why"]] = fails.get(r["why"], 0) + 1
            print("  failure reasons: " + ", ".join(f"{k} ×{v}" for k, v in sorted(fails.items(), key=lambda x: -x[1])))
    print(f"\n  per-run detail -> {out}/scored_v3.csv")
    return rows


def compare(a_spec, b_spec, n=2000, seed=42):
    """Paired difference in success (B − A) over shared episodes, clustered bootstrap CI."""
    def get(spec):
        folder, arm, eff = spec.split(":")
        _, _, rows = load(folder)
        d = {}
        for r in rows:
            if r.get("arm") == arm and r.get("effort") == eff and "error" not in r and r["rep"] < 3:
                d.setdefault(r["episode"], []).append(r["success"])
        return {k: sum(v) / len(v) for k, v in d.items()}
    A, Bv = get(a_spec), get(b_spec)
    keys = sorted(set(A) & set(Bv))
    diffs = [Bv[k] - A[k] for k in keys]
    rng, vals = random.Random(seed), []
    for _ in range(n):
        s = [rng.choice(diffs) for _ in diffs]
        vals.append(sum(s) / len(s))
    vals.sort()
    m = sum(diffs) / len(diffs)
    lo, hi = vals[int(0.025 * n)], vals[int(0.975 * n) - 1]
    verdict = "B better" if lo > 0 else "A better" if hi < 0 else "no clear difference"
    print(f"{b_spec}  minus  {a_spec}:  {100 * m:+.1f} pts  (95% CI {100 * lo:+.1f} to {100 * hi:+.1f}, {len(keys)} episodes)  -> {verdict}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--compare"]:
        compare(args[1], args[2])
    else:
        out_dir = None
        if args[:1] == ["--out-dir"]:
            out_dir, args = args[1], args[2:]
        for folder in args:
            scorecard(folder, out_dir)
