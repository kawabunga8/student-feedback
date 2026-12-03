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
]
for name, text, want in cases:
    check(f"{name}: substantive_work is {want}", app.substantive_work(text) is want)
json.dump([{"name": n, "text": t, "substantive": w} for n, t, w in cases], open(os.path.join(APPDIR, "tests", "_blank_cases.json"), "w"))
print(f"\n{sum(ok)}/{len(ok)} passed"); sys.exit(0 if all(ok) else 1)
