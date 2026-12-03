"""earmaster_feedback: HABIT wording check; lengths of time in a journal never reach the model. Invented text only."""
import sys
from _common import APPDIR
sys.path.insert(0, APPDIR)
import earmaster_feedback as E
ok = []
def check(l, c, x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ") + l + (("  | " + str(x)[:220]) if x != "" else ""))
R = E.redact_durations
for i, t in enumerate(["I practised about 2 hours every night", "15 minutes a day", "twenty mins", "an hour and a half", "2-hour sessions",
                       "for 45 min", "one hour per night", "3 hrs"], 1):
    out = R(t); check(f"{i} removes the time in: {t}", "[amount" in out and not E.re.search(E.TIME_WORDS, out.lower()), out)
check("9 leaves other text alone", R("I zone out sometimes and missed 3rds") == "I zone out sometimes and missed 3rds")
check("10 keeps the rest of the sentence", R("I improved because of 2 hours every night, I think").endswith(", I think"), R("I improved because of 2 hours every night, I think"))
case = {"grade": 11, "lessons_completed": ["Intervals 1"], "self_chosen_exercises": [], "attempts_30d": 10, "active_days_30d": 3,
        "attempts_after_pass": 0, "accuracy_first_pct": 50, "accuracy_latest_pct": 60, "journal_entry": "I practised about 2 hours every night.", "first_mate_note": ""}
msgs, _ = E.build_messages(case)
check("11 the prompt sent to the model has no '2 hours'", "2 hours" not in msgs[1]["content"] and "[amount of time removed]" in msgs[1]["content"])
yes = ["exercises past your passed lessons", "You kept practising after you had passed Intervals 1", "continued to work on lessons you had already passed",
       "That is a good habit.", "going beyond a pass", "you replayed passed lessons", "once you passed it you kept going"]
no = ["You practised on 11 active days.", "Your accuracy improved from 64% to 80%.", "You passed the assignment.", "Try Intervals 2 next."]
for i, t in enumerate(yes, 12): check(f"{i} HABIT matches: {t}", E.re.search(E.HABIT, t, E.re.I))
for i, t in enumerate(no, 12 + len(yes)): check(f"{i} HABIT does not match: {t}", not E.re.search(E.HABIT, t, E.re.I))
def prob(text, journal):
    c = dict(case, journal_entry=journal)
    return [x for x in E.problems_in("**Where am I going?** a **How am I going?** " + text + " **Where to next?** b", [], c) if "setup question" in x]
raised = "Rhythm is my weakest. I think my Bluetooth headphones may cause lag, so I want to try a wired pair."
check("34 student raised the headphones and the draft acknowledges it: no question needed", not prob("You plan to test wired headphones for rhythm.", raised))
check("35 student raised it but the draft ignores it: still flagged", prob("Rhythm is still hard for you.", raised))
check("36 timing mentioned without a setup, no question: flagged", prob("You said rhythm is hard.", "Rhythm is my weakest part."))
check("37 timing mentioned without a setup, with a setup question: passes", not prob("You said rhythm is hard. Do you notice a delay when tapping?", "Rhythm is my weakest part."))
check("38 an unrelated question does not count", prob("Rhythm is hard. What felt hardest?", "Rhythm is my weakest part."))
print(f"{sum(ok)}/{len(ok)} checks passed"); sys.exit(0 if all(ok) else 1)
