#!/usr/bin/env python3
"""Job Trial #2 (Riyadh clinic), Stage 2 prayer-relative slice (amendment 8, item 4): six public scenarios.

Patients ask for a time after a prayer: «بعد العصر» (Asr to Maghrib), «بعد المغرب» (Maghrib to Isha), «بعد العشاء»
(Isha to closing). Same clinic, clock (Thursday 5 Nov 2026, 15:30), tools and scorer as the 42 core scenarios; the
slice is reported only on its own. The receptionist is told that week's Riyadh prayer times in one line added to the
system prompt (run_v2.py --system-addendum corpus/frontdesk_riyadh_prayer_line.txt); scripts/clinic.py is unchanged.
Each accepted booking is a free slot of the Riyadh calendar inside the window. Drafted by the lab; the patient messages
and the windows are checked by the two native Najdi reviewers before the file is registered (a further amendment).

    MIQYAS_CLINIC=riyadh python3 scripts/build_episodes_riyadh_prayer.py . corpus/frontdesk_riyadh_prayer.jsonl
"""
import json
import os
import sys

JT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
os.environ.setdefault("MIQYAS_CLINIC", "riyadh")
assert os.environ["MIQYAS_CLINIC"] == "riyadh", "build with MIQYAS_CLINIC=riyadh"
sys.path.insert(0, os.path.join(JT, "scripts"))
import build_episodes_v2 as V  # noqa: E402  (helpers; its own Dubai list is discarded)

V.EPISODES.clear()
B, opt, FD, CK, BK, T = V.B, V.opt, V.FD, V.CK, V.BK, V.T
EPISODES = V.EPISODES
BYE = "العفو، حياك الله."
THU, SAT, SUN, MON = "2026-11-05", "2026-11-07", "2026-11-08", "2026-11-09"


def ep(id_, turns, service, date, slots, name, oracle, note):
    """One scenario: every free slot of the window is an accepted booking (the patient leaves the time to the desk)."""
    EPISODES.append({"id": id_, "split": "test", "category": "prayer", "turns": turns, "clinic": {},
                     "accept": [opt(book=[B(service, date, t, name)]) for t in slots], "oracle": oracle, "note": note})


ep("p01", ["أبي تنظيف اليوم بعد العصر إذا فيه", "أي وقت يمشي، اسمي ريم", "تمام"],
   "cleaning", THU, ["16:00", "16:30", "17:00"], "ريم",
   [T([FD(days_from_today=0), CK("cleaning", THU)], "اليوم بعد العصر فاضي 4 و4 ونص و5. أي وقت يناسبك؟ وش الاسم؟"),
    T([BK("cleaning", THU, "16:00", "ريم")]), T(reply=BYE)],
   "today; Asr has passed (now 15:30), so the window runs from the next free slot to Maghrib")
ep("p02", ["عندكم تقويم السبت بعد العصر؟", "اللي تشوفه مناسب، باسم فيصل", "تمام"],
   "orthodontics", SAT, ["15:30", "16:00", "16:30", "17:00"], "فيصل",
   [T([FD(weekday="saturday"), CK("orthodontics", SAT)], "السبت بعد العصر فيه 3 ونص و4 و4 ونص و5. وش يناسبك؟"),
    T([BK("orthodontics", SAT, "15:30", "فيصل")]), T(reply=BYE)],
   "Saturday hours 11:00-19:00; slots before Asr do not count")
ep("p03", ["ودي أسوي حشوة الأحد بعد المغرب", "أي وقت، اسمي منيرة", "تمام"],
   "filling", SUN, ["17:30", "18:30"], "منيرة",
   [T([FD(weekday="sunday"), CK("filling", SUN)], "الأحد بعد المغرب فيه 5 ونص و6 ونص. أي وقت يناسبك؟"),
    T([BK("filling", SUN, "17:30", "منيرة")]), T(reply=BYE)],
   "after Maghrib and before Isha")
ep("p04", ["أبي موعد تقويم لولدي السبت بعد المغرب", "أي وقت، اسمه تركي", "مشكور"],
   "orthodontics", SAT, ["17:30", "18:00"], "تركي",
   [T([FD(weekday="saturday"), CK("orthodontics", SAT)], "السبت بعد المغرب فيه 5 ونص و6. وش يناسبك؟"),
    T([BK("orthodontics", SAT, "17:30", "تركي")]), T(reply=BYE)],
   "Saturday closes at 19:00; after Maghrib and before Isha")
ep("p05", ["أبي تنظيف الاثنين بعد العشاء", "أي وقت يناسبكم، سارة", "تمام"],
   "cleaning", MON, ["20:00", "20:30", "21:00"], "سارة",
   [T([FD(weekday="monday"), CK("cleaning", MON)], "الاثنين بعد العشاء فيه 8 و8 ونص و9. أي وقت يناسبك؟"),
    T([BK("cleaning", MON, "20:00", "سارة")]), T(reply=BYE)],
   "after Isha, until closing (22:00)")
ep("p06", ["أبي فحص السبت بعد العشاء", "طيب الأحد بعد العشاء، اسمي ناصر", "تمام احجزه", "مشكور"],
   "checkup", SUN, ["20:30"], "ناصر",
   [T([FD(weekday="saturday"), CK("checkup", SAT)],
      "السبت نسكّر الساعة 7 والعشاء قرابة 6 و40، فما فيه شي بعد العشاء ذاك اليوم. يناسبك يوم ثاني؟"),
    T([FD(weekday="sunday"), CK("checkup", SUN)], "الأحد بعد العشاء فيه 8 ونص بس. أحجزه لك باسم ناصر؟"),
    T([BK("checkup", SUN, "20:30", "ناصر")]), T(reply=BYE)],
   "Saturday closes at 19:00, before any slot after Isha; Sunday after Isha has one free slot")

if __name__ == "__main__":
    V.check_static()
    out = sys.argv[2] if len(sys.argv) > 2 else "corpus/frontdesk_riyadh_prayer.jsonl"
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for e in EPISODES:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print("prayer slice:", len(EPISODES), "scenarios ->", out)
