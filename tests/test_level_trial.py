"""The level trial: reading the standards table, refusing unsupported suggestions, and scoring. Made-up work only; no model."""
import contextlib, csv, io, json, os, sys, tempfile
from pathlib import Path
from _common import APPDIR, guard
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); sys.path.insert(0, os.path.join(APPDIR, "tools")); os.chdir(APPDIR)
import level_trial as lt

ok_all = []
def check(label, cond, extra=""):
    ok_all.append(bool(cond)); print(("PASS " if cond else "FAIL ") + label + (("  | " + str(extra)[:220]) if extra != "" else ""))

st = lt.parse_standards(9)
check("five grade 9 standards with four descriptions each", sorted(st) == [1, 2, 3, 4, 5] and all(len(s["levels"]) == 4 and all(s["levels"].values()) for s in st.values()), st.keys())
check("each description is the right grade's cell", st[1]["title"] == "Ideate" and st[1]["levels"]["Emerging"].startswith("Begins to explore research")
      and st[1]["levels"]["Extending"].startswith("Explores and describes research"), st[1]["levels"])

TASK = "Design a bird feeder. Explain who it is for and why."
WORK = "My feeder is for my neighbour because she cannot bend down, so I put it on a tall hook."
reply = {}
asked = []
lt.fb.chat = lambda model, messages, temperature: (asked.append(messages), json.dumps(reply))[1]
def judge(level, quote, work=WORK):
    reply.update(level=level, quote=quote, missing="m")
    return lt.judge("m", TASK, st[1], 9, work)
check("a level with a real quote is kept", judge("Proficient", "she cannot bend down")["level"] == "Proficient")
r = judge("Extending", "I surveyed forty people first")
check("an invented quote drops the level", r["level"] == lt.NONE and "not in the work" in r["why"], r)
r = judge("Developing", "Explain who it is for", work=WORK + " Explain who it is for and why.")
check("quoting the assignment itself drops the level", r["level"] == lt.NONE and "own words" in r["why"], r)
check("punctuation and spacing differences don't lose a real quote", judge("Proficient", "she cannot bend down; so I put it")["level"] == "Proficient")
check("an ellipsis quote needs every piece in the work", judge("Proficient", "she cannot bend down ... a tall hook")["level"] == "Proficient"
      and judge("Proficient", "she cannot bend down ... a solar panel")["level"] == lt.NONE)
check("part of a word doesn't count as a quote", judge("Proficient", "not bend dow")["level"] == lt.NONE)
n = len(asked)
check("a blank page is not sent to the model", judge("Extending", "x", work="")["level"] == lt.NONE and len(asked) == n)
check("an unknown level is refused", judge("Excellent", "she cannot bend down")["level"] == lt.NONE)

mine = {str(i): "Proficient" for i in range(10)}
theirs = dict(mine, **{"0": "Developing", "1": "Extending"})
check("8 of 10 with the rest one off passes", lt.score(mine, theirs)["passed"])
check("any result two levels off fails", not lt.score(mine, dict(theirs, **{"1": "Emerging"}))["passed"])
check("fewer than 10 can't pass", not lt.score({"0": "Proficient"}, {"0": "Proficient"})["passed"])

d = Path(HOME) / "work"; d.mkdir()
for i in range(12):
    (d / f"Sample_{i:02d}.txt").write_text(WORK)
task = Path(HOME) / "task.txt"; task.write_text(TASK)
reply.update(level="Proficient", quote="she cannot bend down")
trial = Path(HOME) / "trial"
with contextlib.redirect_stdout(io.StringIO()):
    lt.main(["suggest", str(d), "--instructions", str(task), "--standards", "1,3", "--out", str(trial)])
rows = list(csv.reader(open(trial / "my_levels.csv")))
check("suggest writes ten blank rows to level, with no suggestions in them", len(rows) == 11 and rows[0] == ["file", "1 Ideate", "3 Make"] and all(r[1:] == ["", ""] for r in rows[1:]), rows[:2])
with open(trial / "my_levels.csv", "w", newline="") as h:
    csv.writer(h).writerows([rows[0]] + [[r[0], "P", "p+"] for r in rows[1:]])
out = io.StringIO()
with contextlib.redirect_stdout(out):
    lt.main(["compare", str(trial)])
check("compare reports counts per standard, without file names", out.getvalue().count("10 of 10 the same") == 2 and "Sample_" not in out.getvalue(), out.getvalue())

lt.app.load_assignment_record = lambda aid: {"instructions": TASK, "worksheet": ""}
sess = Path(HOME) / "session"; sess.mkdir()
(sess / "manifest.json").write_text(json.dumps({"assignment": {"id": "x"}, "students": [{"name": "Alpha Test", "work": WORK}, {"name": "Bravo Test", "work": ""}]}))
trial2 = Path(HOME) / "trial2"
with contextlib.redirect_stdout(io.StringIO()):
    lt.main(["suggest", str(sess), "--standards", "1", "--out", str(trial2)])
check("a saved session is read with its own instructions, and blank pages are left out",
      list(csv.reader(open(trial2 / "my_levels.csv")))[1:] == [["Alpha Test", ""]] and "Alpha Test" in (trial2 / "pieces.txt").read_text())

import argparse
answers = iter(["zzz", "q"])
with contextlib.redirect_stdout(io.StringIO()):
    lt.level(argparse.Namespace(trial=str(trial2)), ask=lambda q: next(answers))
check("guided levelling can be stopped without saving a bad answer", list(csv.reader(open(trial2 / "my_levels.csv")))[1] == ["Alpha Test", ""])
out = io.StringIO()
with contextlib.redirect_stdout(out):
    lt.level(argparse.Namespace(trial=str(trial2)), ask=lambda q: "p")
check("guided levelling shows the work, saves the answer and compares",
      WORK in out.getvalue() and list(csv.reader(open(trial2 / "my_levels.csv")))[1] == ["Alpha Test", "P"] and "1 of 1 the same" in out.getvalue(), out.getvalue()[-200:])

print(f"\n{sum(ok_all)}/{len(ok_all)} passed"); sys.exit(0 if all(ok_all) else 1)
