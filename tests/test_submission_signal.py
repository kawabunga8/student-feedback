"""A student's page is compared with the assignment instructions: only the instructions = Emerging + 'no submission'; more than half
answered = Developing; 90% = Proficient; all = Proficient+; all at length = Extending. Invented wording; no model or Teams contact."""
import os, sys, tempfile
from _common import APPDIR, guard, guard_app
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
import app
guard_app(app, HOME)
ok = []
def check(l, c, x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ") + l + (("  | " + str(x)[:200]) if x != "" else ""))
INS = ("Remix: combine two ideas into something new.\nFlip it: ask what would make the problem worse, then reverse it.\n"
       "Borrow: look at how other apps solve a similar problem.\n1. Write three ideas for your client, one using each method.\n"
       "2. Explain how each idea could help your client. One or two sentences per idea is enough.")
A1 = "Remix a fitness app with a quiz so clients stay motivated each day.\nFlip: hide the times, then reverse it with clear reminders.\nBorrow map pins from a ride app so rooms are easy to find."
A2 = ("The remix helps because the quiz makes practice feel like a game they want to win.\nThe flip shows that clear times matter, so reminders stop lateness.\n"
      "The borrowed map makes new rooms easy to find, which lowers stress on the first day.")
def st(w): return app.submission_signal(w, INS)["state"]
check("copy of the instructions is none", st(INS) == "none")
check("instructions plus a few words is none", st(INS + "\nidea idea idea") == "none")
check("answer to one of two prompts is some (no default)", st(INS.replace("each method.", "each method.\n" + A1)) == "some")
check("both prompts answered briefly is complete", st(INS.replace("each method.", "each method.\nA quiz in a fitness app.").replace("is enough.", "is enough.\nIt keeps clients motivated.")) == "complete")
check("both prompts answered at length is substantial", st(INS.replace("each method.", "each method.\n" + A1).replace("is enough.", "is enough.\n" + A2)) == "substantial")
check("an answer typed on the prompt's own line counts", st(INS.replace("each method.", "each method. " + A1).replace("is enough.", "is enough. " + A2)) == "substantial")
check("the student's own text with no instructions is unknown", st("I practised for 20 minutes and my score went up a lot this week.") == "unknown")
check("empty work is unknown", st("") == "unknown")
check("no instructions is unknown", app.submission_signal("anything here at all", "")["state"] == "unknown")
# the level ladder, on a ten-prompt page
TEN = [f"{i}. Describe what you noticed about {w} today." for i, w in enumerate(
    "rhythm pitch tempo balance tone phrasing posture breathing dynamics intonation".split(), 1)]
def ten(k): return app.submission_signal("\n".join(l + ("\nIt felt steadier today." if i < k else "") for i, l in enumerate(TEN)), "\n".join(TEN))["state"]
for k, state, level in [(5, "some", None), (6, "most", "Developing"), (8, "most", "Developing"), (9, "all", "Proficient"), (10, "complete", "Proficient+")]:
    got = ten(k)
    check(f"{k} of 10 answered: {state} -> {level}", got == state and app.SIGNAL_LEVEL.get(got) == level, got)
check("substantial -> Extending", app.SIGNAL_LEVEL["substantial"] == "Extending")
# worksheet pages: answer spaces are counted, not the instructions' lines (invented answers)
BRIEF = "What to do:\nComplete the worksheet and type your answers on the page.\nExplain the argument with an everyday analogy."
LONG = "I think this because " + "the reason matters a lot " * 5
def sheet(answers):
    q = ["1. Why would nobody accept that?", "2. Now think bigger.", "Examining the logic", "Objection 1: What caused it?", "3. Concept check"]
    return "\n".join(f"{x}\n{'My' if i == 4 else 'Your'} answer: {'______' if i == 4 and not a else ''}\n{a}" for i, (x, a) in enumerate(zip(q, answers)))
def sig(w): return app.submission_signal(w, BRIEF)
s = sig(sheet([LONG, "", LONG, "", ""]))
check("2 of 5 spaces is some, not substantial", s["state"] == "some" and s["prompts"] == 5 and s["answered"] == 2, s)
check("blank worksheet is none", sig(sheet([""] * 5))["state"] == "none")
check("3 of 5 spaces is most", sig(sheet([LONG, LONG, LONG, "", ""]))["state"] == "most")
check("all filled at length is substantial; a choice letter doesn't shorten it", sig(sheet([LONG] * 4 + ["B"]))["state"] == "substantial")
check("instructions with no questions give no default", sig("Explain the argument with an everyday analogy.\n" + LONG)["state"] == "unknown")
# the model sees the student's answers and their questions, not the rest of the printed page
page = ("Words to know: PRINTEDGLOSSARY\n1. Why would nobody accept that?\nYour answer:\nBecause things have causes.\n"
        "3. Evidence\nPRINTEDPARAGRAPH about galaxies.\n2. Explain the expanding universe.\nYour answer:\n")
m = app.work_for_model(page)
check("printed text outside questions is not sent", "PRINTEDGLOSSARY" not in m and "PRINTEDPARAGRAPH" not in m, m)
check("answers and blanks are labelled", "Student wrote: Because things have causes." in m and "1 of 2" in m and "- 2. Explain" in m, m)
check("an ordinary page is unchanged", app.work_for_model(A1) == A1)
seen = []
real_gen = app.fb.generate
app.fb.generate = lambda *a, **k: seen.append(a[4]) or "A draft."
app.draft_for({"model": "m", "rubric": BRIEF, "work": page})
app.fb.generate = real_gen
check("draft_for passes the filtered work to the model", seen == [m], seen)
# with the blank worksheet pasted, printed text is told apart from answers by comparing the two (invented wording)
BLANK = ("Words to know: PRINTEDGLOSSARY means a list.\nWhy would nobody accept that?\nYour answer:\n"
         "Fill the table.\nTimeless\nPowerful\nWhat about the universe?\nYour answer:\nWhich letter?\nMy answer: ______")
filled = BLANK.replace("accept that?\nYour answer:", "accept that?\nYour answer: Because things have causes.").replace("Timeless", "Timeless it made time")
f = app.ws_text.read(BLANK, filled.replace("\n", " \n\n"))
check("only the first space is answered", [s["answer"] for s in f["spaces"]] == ["Because things have causes.", "", ""], f)
check("a table cell is picked up separately", [x["answer"] for x in f["extra"]] == ["it made time"], f)
m = app.work_for_model(filled, BLANK)
check("model gets answers, not the glossary", "it made time" in m and "PRINTEDGLOSSARY" not in m and "1 of 3" in m, m)
check("level follows the spaces", app.submission_signal(filled, BRIEF, BLANK)["state"] == "some")
check("untouched worksheet is none", app.submission_signal(BLANK, BRIEF, BLANK)["state"] == "none")
check("a page that isn't this worksheet is left alone", app.ws_text.read(BLANK, A1) is None and app.work_for_model(A1, BLANK) == A1)
# a OneNote link is read through the one-page reader (stubbed here; OneNote is never contacted)
asked = []
app.onenote_runner = lambda url, wait=60: asked.append(url) or {"ok": True, "page": {"text": "Why?\nYour answer:"}}
link = "https://example.sharepoint.com/sites/x/_layouts/15/Doc.aspx?sourcedoc=abc"
check("a pasted link is read", app.read_worksheet_link(link + "\nonenote:https://other") == {"text": "Why?\nYour answer:"} and asked == [link], asked)
def refused(v):
    try: app.read_worksheet_link(v)
    except ValueError as e: return str(e)
    return ""
check("other addresses are never opened", refused("https://evil.test/Doc.aspx") and refused("nonsense") and len(asked) == 1)
app.onenote_runner = lambda url, wait=60: {"ok": False, "error": "Sign in first."}
check("a failed read says to paste instead", "paste" in refused(link))
# draft_result: 'none' never reaches the model; levels follow the state
def boom(*a, **k): raise AssertionError("the model must not be called")
real = app.fb.generate
app.fb.generate = boom
r = app.draft_result({"model": "m", "rubric": INS, "work": INS, "title": "Task 2", "level": ""})
check("only-instructions page: incomplete comment, Emerging, no model call", r["level"] == "Emerging" and "incomplete" in r["feedback"] and "Task 2" in r["feedback"], r)
app.fb.generate = lambda *a, **k: "A draft."
full = INS.replace("each method.", "each method.\n" + A1).replace("is enough.", "is enough.\n" + A2)
r = app.draft_result({"model": "m", "rubric": INS, "work": full, "title": "Task 2"})
check("fully answered page: model draft, Extending", r["feedback"] == "A draft." and r["level"] == "Extending", r)
r = app.draft_result({"model": "m", "rubric": INS, "work": INS.replace("each method.", "each method.\n" + A1), "title": "Task 2"})
check("partly answered page: model draft, no default level", r["feedback"] == "A draft." and r["level"] == "", r)
app.fb.generate = real
print(f"\n{sum(ok)}/{len(ok)} passed"); sys.exit(0 if all(ok) else 1)
