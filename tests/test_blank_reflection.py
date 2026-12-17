"""A reflection page a student opened but never answered (only the teacher's template) is not a submission. Invented
wording throughout; the model and Teams are never contacted. Also writes tests/_blank_cases.json, which
test_blank_reflection.js runs against the page's own copy of the rule so the two cannot drift apart."""
import json, os, sys, tempfile
from _common import APPDIR, guard, guard_app
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
import app
guard_app(app, HOME)
ok = []
def check(l, c, x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ") + l + (("  | " + str(x)[:200]) if x != "" else ""))

HEAD = ("EarMaster Reflection – Week of Nov 23\n\nThursday, November 19, 2026\n\n7:11 AM\n\nAbout this reflection\n\n"
        "This reflection is part of our normal practice journaling. I'm also taking a university course, and I'm testing a "
        "feedback tool that runs only on my computer. If you agree, the tool will read your reflection to draft feedback. "
        "Saying no is completely fine and won't affect your mark.\n\n")
CONSENT = "May I use your reflection for my project? Type YES or NO:"
NOV23 = ("\n\nBefore you practise\n\n1. Open EarMaster and look at your Results and Statistics. What do you notice?\n\n{a1}"
         "2. Set one goal for this week: a lesson, a rhythm, or a bar in our music.\n\n{a2}At the end of the week\n\n"
         "3. What did you practise? Which exercises did you choose yourself?\n\n{a3}"
         "4. Did you keep practising a lesson after you passed it? Why or why not?\n\n"
         "5. What changed? Compare your scores, or how the rhythm felt.\n\n"
         "6. Did anything besides your playing affect your scores, like lag, earbuds or your device?\n\n"
         "7. Where to next? What will you work on next week?")
# A different week: new heading, eight prompts, reworded questions. Invented, not the real Nov 30 page.
NEWER = ("\n\nLook back at last week\n\n1. Did you reach the goal you set last week? Why or why not?\n\n{a1}"
         "Before you practise\n\n2. Open EarMaster and look at your Results and Statistics. What do you notice?\n\n"
         "3. Set one goal for this week: a lesson, a rhythm, or a bar in our music.\n\n{a2}At the end of the week\n\n"
         "4. What did you practise? Which exercises did you choose yourself?\n\n"
         "5. Did you keep practising a lesson after you passed it? Why or why not?\n\n"
         "6. What changed? Compare your scores, or how the rhythm felt.\n\n"
         "7. Did anything besides your playing affect your scores, like lag, earbuds or your device?\n\n"
         "8. Where to next? What will you work on next week?\n\n{a3}")

LABELLED = ("Winter Concert Reflection\n\n"
            "1.The moment — Describe one moment from your performance (a cue, a hard passage, a look between players) "
            "rather than \"it went fine.\"\n\n{a1}"
            "2.Balance & sound — How did your group's instruments and parts fit together? What would you change next time?\n\n"
            "3.Listeners — You played for people passing by, not a seated audience. What felt different from a concert? "
            "Did it change how you played?\n\n"
            "4.Growth — Compare your first performance with your second. What changed between the two?\n\n{a2}")


def page(tpl, consent="", **a):
    fill = {k: (a.get(k, "") + "\n\n") if a.get(k) else "" for k in ("a1", "a2", "a3")}
    return HEAD + CONSENT + (" " + consent if consent else "") + tpl.format(**fill)


cases = [
    ("blank Nov 23 template", page(NOV23), False),
    ("blank Nov 23 + only 'yes'", page(NOV23, "yes"), False),
    ("blank Nov 23 + only 'NO'", page(NOV23, "NO"), False),
    ("blank newer template (8 prompts)", page(NEWER), False),
    ("blank newer template + 'yes'", page(NEWER, "yes"), False),
    ("no title/date header", "About this reflection" + page(NOV23).split("About this reflection", 1)[1], False),
    ("empty text", "", False),
    ("Nov 23, answer to Q1 only", page(NOV23, "yes", a1="I did Rhythm Clapback and scored 95%."), True),
    ("Nov 23, answer to Q3 only", page(NOV23, a3="I practised the triplets."), True),
    ("newer, answer to the last-week question only", page(NEWER, a1="Yes, I reached it."), True),
    ("newer, answer to the goal question only", page(NEWER, a2="Finish two rhythm lessons."), True),
    ("newer, answer after the last prompt", page(NEWER, a3="Next week I will try minor scales."), True),
    ("a student's own numbered list is an answer, not a prompt", page(NOV23, a1="1. Rhythm Clapback\n2. Sight Reading"), True),
    ("plain text with no template at all", "I practised for 20 minutes and my score went up.", True),
    # A journal page whose prompts are "N.Label — prompt" (no space after the number, a short label, then a dash) under a
    # plain title. Invented wording in the layout of a band performance reflection.
    ("blank labelled template (\"1.Label — …\")", LABELLED.format(a1="", a2=""), False),
    ("blank labelled template, spaced numbers and en dashes", LABELLED.replace("—", "–").replace("1.T", "1. T").replace("2.B", "2. B").format(a1="", a2=""), False),
    ("labelled template, answer to the first prompt only", LABELLED.format(a1="We lost count in bar 9, so the drummer clapped us back in.\n\n", a2=""), True),
    ("labelled template, answer after the last prompt", LABELLED.format(a1="", a2="We sounded louder in the gym than in the hall.\n\n"), True),
    ("a student's labelled numbered answer is not a prompt", "Concert Reflection\n\n1. Balance — our group sounded full because we had two trombones.", True),
    ("a line starting '1.5 hours' is an answer", "Concert Reflection\n\n1.5 hours of practice with my section this week.", True),
    ("a title alone is not an answer, a sentence under it is", "Concert Reflection\n\nI liked playing for the younger students.", True),
]
for name, text, want in cases:
    check(f"{name}: substantive_work is {want}", app.substantive_work(text) is want)
json.dump([{"name": n, "text": t, "substantive": w} for n, t, w in cases], open(os.path.join(APPDIR, "tests", "_blank_cases.json"), "w"))
print(f"\n{sum(ok)}/{len(ok)} passed"); sys.exit(0 if all(ok) else 1)
