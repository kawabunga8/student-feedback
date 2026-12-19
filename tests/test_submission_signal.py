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
check("fully answered page: model draft, Extending from counting", r["feedback"] == "A draft." and r["level"] == "Extending" and r["level_from"] == "count", r)
r = app.draft_result({"model": "m", "rubric": INS, "work": INS.replace("each method.", "each method.\n" + A1), "title": "Task 2"})
check("partly answered page: model draft, no default level", r["feedback"] == "A draft." and r["level"] == "", r)
# empty labels the student added are not answers, and don't split an answer in two (invented wording)
STAGES = ("1. Plan your app and list the tools you will use.\n2. Test it with your client and one peer.\n"
          "3. Keep a change log with three columns: Feedback | What I changed | Why.")
PLAN = "I will use buttons, labels and a dropdown, then setScreen to move between the three screens I sketched."
labels_only = STAGES.replace("will use.", "will use.\n" + PLAN).replace("one peer.", "one peer.\nClient:\nPeer:")
sig = app.submission_signal(labels_only, STAGES)
check("bare labels don't count as answers", sig["answered"] == 1 and sig["state"] == "some", sig)
filled = labels_only.replace("Client:\nPeer:", "Client: she liked the colours and wanted a back button.\nPeer: he found the menu confusing at first.")
split = STAGES.replace("will use.", "will use.\nI will use buttons and labels\nPhotos:\nthen setScreen between three screens")
check("a bare label doesn't split one answer into two", app.submission_signal(split, STAGES)["answered"] == 1, app.submission_signal(split, STAGES))
check("a label with words after it still counts", app.submission_signal(filled, STAGES)["answered"] == 2, app.submission_signal(filled, STAGES))
# the rubric judgement: asked for only with the Teams rubric, kept only with real evidence (stand-in model; no Teams contact)
RUB = {"title": "R", "criteria": [{"name": "Plan", "levels": [{"level": lv, "descriptor": f"{lv} plan."} for lv in ("Extending", "Proficient", "Developing", "Emerging")]},
                                  {"name": "Feedback", "levels": [{"level": lv, "descriptor": f"{lv} use of feedback."} for lv in ("Extending", "Proficient", "Developing", "Emerging")]}]}
app.rubric_for = lambda p: RUB
app.fb.generate = lambda *a, **k: "A draft."
replies, calls = [], []
app.fb.chat = lambda model, messages, temperature: (calls.append(1), replies.pop(0))[1]
page = STAGES.replace("will use.", "will use.\n" + PLAN).replace("one peer.", "one peer.\nClient: she liked the colours and wanted a back button.")
base = {"model": "m", "rubric": STAGES, "work": page, "title": "Task 3", "assignment": "asg-20260101-aaaaaaaa"}
r = app.draft_result(dict(base))
check("without ai_level the model is not asked for a level", not calls and r["level_from"] == "count" and "level_criteria" not in r, r)
r = app.draft_result(dict(base, ai_level=True))
check("ai_level without the Teams rubric is not used", not calls and r["level_from"] == "count", r)
replies[:] = ['{"level": "Proficient", "quote": "setScreen to move between the three screens", "missing": "x"}',
              '{"level": "Extending", "quote": "she liked the colours and wanted a back button", "missing": "x"}']
r = app.draft_result(dict(base, ai_level=True, use_rubric=True))
check("both criteria with real quotes: rubric level, halves round up", r["level"] == "Extending" and r["level_from"] == "rubric" and len(calls) == 2
      and [k["level"] for k in r["level_criteria"]] == ["Proficient", "Extending"], r)
replies[:] = ['{"level": "Extending", "quote": "I interviewed ten users and rebuilt the menu", "missing": "x"}',
              '{"level": "Proficient", "quote": "she liked the colours and wanted a back button", "missing": "x"}']
r = app.draft_result(dict(base, ai_level=True, use_rubric=True))
check("an invented quote: that criterion has no evidence, so the count's level stays", r["level_from"] == "count" and r["level"] == "Developing"
      and r["level_criteria"][0]["level"] == app.level_suggest.NONE and "not in the work" in r["level_criteria"][0]["why"], r)
replies[:] = ['{"level": "Proficient", "quote": "Test it with your client and one peer", "missing": "x"}',
              '{"level": "Proficient", "quote": "she liked the colours and wanted a back button", "missing": "x"}']
r = app.draft_result(dict(base, ai_level=True, use_rubric=True))
check("quoting the instructions is not evidence", r["level_criteria"][0]["level"] == app.level_suggest.NONE and "assignment's own words" in r["level_criteria"][0]["why"], r)
check("a heading is not evidence", not app.level_suggest.quoted_from("Must have:", "Must have:\nscreens") and app.level_suggest.quoted_from("wanted a back button", page))
n = len(calls)
r = app.draft_result(dict(base, work=STAGES, ai_level=True, use_rubric=True))
check("a page of only instructions never reaches the model", len(calls) == n and r["level"] == "Emerging", r)
def slow(*a, **k): raise TimeoutError("timed out")
app.fb.chat = slow
r = app.draft_result(dict(base, ai_level=True, use_rubric=True))
check("a model that times out on the level still gives the draft", r["feedback"] == "A draft." and r["level_from"] == "count"
      and all("did not answer" in k["why"] for k in r["level_criteria"]), r)
app.fb.generate = real
print(f"\n{sum(ok)}/{len(ok)} passed"); sys.exit(0 if all(ok) else 1)
