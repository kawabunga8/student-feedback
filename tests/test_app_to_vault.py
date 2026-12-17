"""app_to_vault.py end to end on INVENTED students in a temporary folder: a fake app Assessment folder (both weeks,
several Bands, a duplicate entry and a mixed-class entry) and a fake vault. Covers: vault guard, key.csv (codes,
grades only from matched cards, consent read from the Nov 23 page), consent-only copying, Nov 23 consent carried
to Nov 30, conflicting copies never guessed, consent block and header removed, question labels kept, nothing
named on screen, stale files removed when consent changes, and a real earmaster_intake run on the result.
No real data, no model, no network."""
import csv, io, json, sys, tempfile
from pathlib import Path
from contextlib import redirect_stdout
from _common import APPDIR
sys.path.insert(0, APPDIR)
import app_to_vault as A
import earmaster_intake as I
ok = []
def check(l, c, x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ") + l + (("  | " + str(x)[:220]) if x != "" else ""))

tmp = Path(tempfile.mkdtemp(prefix="sf-app2vault-")).resolve()
root = tmp / "Assessment"; vault = tmp / "StudentVault"; vault.mkdir()
I.DATA = tmp / "data"
NAMES = ["Alex Rivera", "Jordan Lee", "Sam Okafor", "Riley Chen", "Casey Moreno", "Taylor Kim", "Morgan Diaz", "Avery Fox"]

HEAD23 = "EarMaster Reflection – Week of Nov 23\nThursday, November 19, 2026\n7:11 AM\n"
ABOUT = ("About this reflection\nThis reflection is part of our normal practice journaling. Saying no is completely fine "
         "and won't affect your mark.\n\nMay I use your reflection for my project? Type YES or NO:")
Q23 = ("\nBefore you practise\n1. Open EarMaster and look at your Results and Statistics. What do you notice?\n{a1}\n"
       "2. Set one goal for this week: a lesson, a rhythm, or a bar in our music.\n{a2}\n\nAt the end of the week\n"
       "3. What did you practise? Which exercises did you choose yourself?\n{a3}\n")
HEAD30 = "EarMaster Reflection – Week of Nov 30\nThursday, November 19, 2026\n7:23 AM\n"
Q30 = ("\nLook back\n1. Open last week's reflection. What did you say you'd work on next? How did it go?\n{a1}\n"
       "Before you practise\n2. Open EarMaster and look at your Results and Statistics. What do you notice?\n{a2}\n")

def p23(consent, a1="My scores went up on the syncopation lesson this week.", a2="Pass lesson 6 with steady eighth notes.",
        a3="I practised the dotted rhythm lesson twice after passing it.", same_line=False):
    c = (" " + consent) if same_line else ("\n" + consent if consent else "")
    return HEAD23 + ABOUT + c + "\n" + Q23.format(a1=a1, a2=a2, a3=a3)
def p30(a1="Last week I said I'd pass lesson 6 and I did, after three tries.", a2="My average stayed about the same."):
    return HEAD30 + Q30.format(a1=a1, a2=a2)
BLANK23 = HEAD23 + ABOUT + "\n" + Q23.format(a1="", a2="", a3="")

def card(name, work, matched=True, nosub=""):
    return {"name": name, "student_id": ("cls-" + name.split()[0].lower()) if matched else "", "work": work, "nosub": nosub,
            "orig": "", "grade": "", "notes": "", "level": "", "feedback": "", "myschool_comment": "", "basis": "",
            "approval": None, "posting": {"teams": None, "myschool": None}}
def session(term, course, week, students):
    d = root / "2026-27" / term / course / A.TITLE.format(week=week); d.mkdir(parents=True)
    (d / "manifest.json").write_text(json.dumps({"format": 1, "assignment": {"id": "asg-x"}, "students": students, "version": 3}), encoding="utf-8")

session("Q2", "Band 11", "Nov 23", [card("Alex Rivera", p23("YES OF COURSE MR K! <3")), card("Jordan Lee", p23("NO")),
                                     card("Sam Okafor", p23("Yes!! of course", same_line=True)), card("Riley Chen", BLANK23, nosub="No submission found"),
                                     card("Casey Moreno", p23("yes")), card("Avery Fox", p23("maybe later"))])
session("Q2", "Band 12", "Nov 23", [card("Casey Moreno", p23("yes"), matched=False)])                 # a stray copy under another class
session("Q2", "Band 10", "Nov 23", [card("Taylor Kim", p23("Yes", a3="Version one of my answer.")), card("Morgan Diaz", p23("yes"), matched=False)])
session("Q1", "Band 10", "Nov 23", [card("Taylor Kim", p23("Yes", a3="Version two, edited later."))])  # duplicate entry, different text
session("Q1", "Band 10", "Nov 30", [card("Alex Rivera", p30(), matched=False), card("Jordan Lee", p30()), card("Sam Okafor", p30())])
session("Q2", "Band 11", "Nov 30", [card("Sam Okafor", p30())])                                      # identical copy elsewhere
session("Q2", "Band 12", "Nov 30", [card("Taylor Kim", p30(a1="", a2=""), nosub="")])                 # only the questions

def run(args):
    buf = io.StringIO()
    with redirect_stdout(buf):
        try: rc = A.main(args + ["--assessment", str(root)])
        except SystemExit as e: rc = str(e)
    return rc, buf.getvalue()

# ---- guard ----
rc, _ = run(["key", str(Path(APPDIR) / "tests")])
check("1 a vault inside the repo is refused", isinstance(rc, str) and "Refusing" in rc, rc)

# ---- key ----
rc, out = run(["key", str(vault)])
rows = {r["name"]: r for r in csv.DictReader(open(vault / "key.csv", encoding="utf-8"))}
check("2 key.csv has the intake columns plus notes, one row per student", list(next(iter(rows.values())).keys()) == I.KEY_COLS + ["notes"] and len(rows) == 8, list(rows))
codes = [r["code"] for r in rows.values()]
check("3 codes are random S## and unique", all(len(c) == 3 and c[0] == "S" for c in codes) and len(set(codes)) == 8, codes)
check("4 consent read from the page: YES (next line), Yes (same line), yes", [rows[n]["consent"] for n in ("Alex Rivera", "Sam Okafor", "Casey Moreno", "Taylor Kim")] == ["yes"] * 4)
check("5 NO is no; a blank or unclear answer is left for the teacher", (rows["Jordan Lee"]["consent"], rows["Riley Chen"]["consent"], rows["Avery Fox"]["consent"]) == ("no", "", "") and "check by hand" in rows["Avery Fox"]["notes"])
check("6 grade comes only from a matched card (a stray copy under Band 12 is ignored)", rows["Casey Moreno"]["grade"] == "11" and rows["Taylor Kim"]["grade"] == "10", (rows["Casey Moreno"]["grade"], rows["Taylor Kim"]["grade"]))
check("7 a student matched to no class gets no guessed grade", rows["Morgan Diaz"]["grade"] == "" and "fill in by hand" in rows["Morgan Diaz"]["notes"])
check("8 nothing named on screen", not any(n.split()[0] in out or n.split()[1] in out for n in NAMES), out)
rc2, _ = run(["key", str(vault)])
check("9 an existing key.csv is never overwritten", isinstance(rc2, str) and "not overwriting" in rc2)

# ---- reflections ----
rc, out = run(["reflections", str(vault)])
n23 = sorted(p.stem for p in (vault / "nov23" / "reflections").glob("*.txt"))
n30 = sorted(p.stem for p in (vault / "nov30" / "reflections").glob("*.txt"))
check("10 Nov 23: only consenting students with one clear page (Taylor's two copies differ: left out)", n23 == ["Alex Rivera", "Casey Moreno", "Morgan Diaz", "Sam Okafor"], n23)
check("11 Nov 30: consent carried from Nov 23; Jordan (NO) never copied; identical copies are fine", n30 == ["Alex Rivera", "Sam Okafor"], n30)
t = (vault / "nov23" / "reflections" / "Alex Rivera.txt").read_text()
check("12 consent paragraph, YES answer and title/date/time lines removed", "About this reflection" not in t and "MR K" not in t and "Type YES" not in t and "Week of" not in t and "7:11" not in t, t[:120])
check("13 question labels stay above their answers", t.index("1. Open EarMaster") < t.index("My scores went up") < t.index("2. Set one goal") < t.index("Pass lesson 6"), t[:200])
s = (vault / "nov23" / "reflections" / "Sam Okafor.txt").read_text()
check("14 a same-line answer is removed too", "of course" not in s and "Yes!!" not in s)
ck = (vault / "app-to-vault-check.txt").read_text()
tk = rows["Taylor Kim"]["code"]; ca = rows["Casey Moreno"]["code"]
check("15 the check list names the conflict and the missing week by code, not by name", f"code {tk}" in ck and "different versions" in ck and f"Nov 30: code {ca}" in ck and "Taylor" not in ck and "Casey" not in ck, ck)
check("16 a page with only the questions is not copied", f"Nov 30: code {tk}: no submission" in ck)
check("17 each week folder gets the same key.csv", (vault / "nov23" / "key.csv").read_text() == (vault / "key.csv").read_text() == (vault / "nov30" / "key.csv").read_text())
check("18 nothing named on screen", not any(n.split()[0] in out or n.split()[1] in out for n in NAMES), out)

# ---- consent withdrawn: re-run removes the old files ----
kp = vault / "key.csv"; txt = kp.read_text(encoding="utf-8")
lines = txt.splitlines(); hdr = lines[0].split(",")
new = [lines[0]] + [(",".join(l.split(",")[:5] + ["no"] + l.split(",")[6:]) if l.startswith("Alex Rivera,") else l) for l in lines[1:]]
kp.write_text("\n".join(new) + "\n", encoding="utf-8")
rc, out = run(["reflections", str(vault)])
hand = vault / "nov23" / "reflections" / "Taylor Kim.txt"; hand.write_text("Hand-copied version.\n")
with redirect_stdout(io.StringIO()): A.main(["reflections", str(vault), "--assessment", str(root)])
check("19b a page copied by hand for a 'yes' student survives a re-run", hand.exists())
check("19 a student whose consent changes to no has their copied pages removed",not (vault / "nov23" / "reflections" / "Alex Rivera.txt").exists() and not (vault / "nov30" / "reflections" / "Alex Rivera.txt").exists() and "removed" in out, out)

# ---- the real intake accepts the week folder ----
cols = json.loads(I.COLUMNS_FILE.read_text()); w = vault / "nov30"
with open(w / "earmaster.csv", "w", newline="", encoding="utf-8") as f:
    wr = csv.writer(f); wr.writerow([cols["student"], cols["datetime"], cols["exercise"], cols["kind"], cols["score"], cols["passed"]])
    wr.writerow(["Okafor, Sam", "2026-11-30 16:00:00", "Rhythm 6", "Lesson", "72", "no"])
    wr.writerow(["Okafor, Sam", "2026-12-01 16:00:00", "Rhythm 6", "Lesson", "90", "yes"])
    wr.writerow(["Okafor, Sam", "2026-12-02 16:00:00", "Rhythm 6", "Lesson", "94", "yes"])
with redirect_stdout(io.StringIO()): I.main(["intake", str(w)])
case = json.loads((w / "cases" / f"{rows['Sam Okafor']['code']}.json").read_text())
check("20 earmaster_intake makes a case from the copied page (counts only, journal = the cleaned page)",
      case["attempts_30d"] == 3 and case["attempts_after_pass"] == 1 and case["grade"] == 11 and "Last week I said" in case["journal_entry"], case.get("attempts_30d"))
# ---- earmaster: per-student exports -> each week's earmaster.csv ----
em = tmp / "EarMasterCSV"; em.mkdir()
HDR = "﻿Time,Lesson title,Workbook,Activity,Duration,Duration (Seconds),Avg. answer time,Avg. answer time (Seconds),Score,Score (%),Questions answered,Correct answers\n"
(em / "EarMasterCSV_Students.csv").write_text("﻿Name,Username,Training time,Training time (Seconds),Score - All Attempts,Score - All Attempts (%),Attempts\n"
    "Sam Okafor,samokafor@x.ca,1h,3600,80%,80,4\nCasey Moreno,caseymoreno@x.ca,1h,3600,80%,80,1\nJordan Lee,jordanlee@x.ca,1h,3600,80%,80,1\nMorgan Diaz,morgandiaz@x.ca,1h,3600,80%,80,1\n", encoding="utf-8")
(em / "EarMasterCSV_Results_samokafor@x.ca.csv").write_text(HDR +
    "2026-10-01 9:00:00,1.1 Old lesson,General Workshops,Rhythmic Sight-Reading,1m,60,2s,2,9/10,90,10,9\n"
    "2026-11-10 9:05:00,2.1 Eighths,General Workshops,Rhythmic Sight-Reading,1m,60,2s,2,8/10,80,10,8\n"
    "2026-11-20 16:30:00,2.1 Eighths,General Workshops,Rhythmic Sight-Reading,1m,60,2s,2,19/20,95,20,19\n"
    "2026-12-02 16:30:00,Habanera bars 1-8,FromTheStart,Rhythmic Sight-Reading,9m,540,2s,2,7/10,70,10,7\n", encoding="utf-8")
(em / "EarMasterCSV_Results_caseymoreno@x.ca.csv").write_text(HDR + "2026-12-03 8:00:00,3.4 Rests,General Workshops,Rhythmic Sight-Reading,1m,60,2s,2,9/10,90,10,9\n", encoding="utf-8")
(em / "EarMasterCSV_Results_jordanlee@x.ca.csv").write_text(HDR + "not a date,1.1 X,General Workshops,R,1m,60,2s,2,1/1,oops,1,1\n", encoding="utf-8")
(em / "EarMasterCSV_Info.txt").write_text("﻿EarMaster Student Results Report\n2026-12-05 9:51:02 AM\nAll results (2025-11-30 - 2026-12-04)\nSr Band\n4\n", encoding="utf-8")
buf = io.StringIO()
with redirect_stdout(buf): A.main(["earmaster", str(vault), "--earmaster-dir", str(em)])
out = buf.getvalue()
r23 = list(csv.DictReader(open(vault / "nov23" / "earmaster.csv", encoding="utf-8")))
r30 = list(csv.DictReader(open(vault / "nov30" / "earmaster.csv", encoding="utf-8")))
check("22 the header is exactly what earmaster_columns.json expects", list(r30[0].keys()) == [cols["student"], cols["datetime"], cols["exercise"], cols["kind"], cols["score"], cols["passed"]], list(r30[0].keys()))
check("23 each week keeps only its 30-day window (Oct 1 dropped; Dec 2 only in Nov 30)", [x[cols["exercise"]] for x in r23 if x[cols["student"]] == "Sam Okafor"] == ["2.1 Eighths", "2.1 Eighths"] and len([x for x in r30 if x[cols["student"]] == "Sam Okafor"]) == 3, [x[cols["datetime"]] for x in r30])
check("24 General Workshops = Assigned, other workbooks = Self-chosen; 90% or more = passed", [(x[cols["kind"]], x[cols["passed"]]) for x in r30 if x[cols["student"]] == "Sam Okafor"] == [("Assigned", "no"), ("Assigned", "yes"), ("Self-chosen", "no")])
check("25 no duration columns are copied", not any("Duration" in k or "answer" in k for k in r30[0].keys()))
ek = (vault / "app-to-vault-earmaster-check.txt").read_text()
check("26 a non-consenting student's export is never opened (its broken row raised nothing)", rows["Jordan Lee"]["code"] not in ek and not any(x[cols["student"]] == "Jordan Lee" for x in r23 + r30), ek)
check("27 missing export, missing file and an empty window are listed by code, nothing guessed",
      f"code {rows['Taylor Kim']['code']}: no EarMaster export" in ek and f"code {rows['Morgan Diaz']['code']}: the EarMaster export file is missing" in ek
      and f"Nov 23: code {rows['Casey Moreno']['code']}: no EarMaster attempts" in ek, ek)
check("28 nothing named on screen", not any(n.split()[0] in out or n.split()[1] in out for n in NAMES), out)
with redirect_stdout(io.StringIO()): I.main(["intake", str(w)])
case = json.loads((w / "cases" / f"{rows['Sam Okafor']['code']}.json").read_text())
check("29 intake reads the built file: counts, lessons passed and self-chosen work",
      case["attempts_30d"] == 3 and case["lessons_completed"] == ["2.1 Eighths"] and case["self_chosen_exercises"] == ["Habanera bars 1-8"]
      and case["accuracy_first_pct"] == 80 and case["accuracy_latest_pct"] == 70, case)
# ---- marking sheet ----
with redirect_stdout(io.StringIO()): A.main(["marking-sheet", str(w)])
ms = list(csv.DictReader(open(w / "marking.csv", encoding="utf-8")))
sam = rows["Sam Okafor"]["code"]
check("30 marking.csv has one row per case with prompts_on_page pre-counted", [m["case_id"] for m in ms] == sorted(p.stem for p in (w / "cases").glob("S*.json")) and next(m for m in ms if m["case_id"] == sam)["prompts_on_page"] == "2", ms)
try: A.main(["marking-sheet", str(w)]); again = False
except SystemExit as e: again = "not overwriting" in str(e)
check("31 an existing marking.csv is never overwritten", again)
def write_marks(goal, ans):
    with open(w / "marking.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f); wr.writerow(A.MARK_COLS)
        for m in ms: wr.writerow([m["case_id"], goal if m["case_id"] == sam else "", "", ans if m["case_id"] == sam else "", m["prompts_on_page"] if m["case_id"] == sam else ""])
before = (w / "cases" / f"{sam}.json").read_text()
write_marks("maybe", "3")
with redirect_stdout(io.StringIO()): rc = A.main(["marking-apply", str(w)])
check("32 a bad mark (goal 'maybe', 3 of 2 prompts) changes nothing", rc == 1 and (w / "cases" / f"{sam}.json").read_text() == before)
write_marks("Yes", "1")
with redirect_stdout(io.StringIO()): rc = A.main(["marking-apply", str(w)])
c = json.loads((w / "cases" / f"{sam}.json").read_text())
check("33 good marks reach the case file and still validate", rc == 0 and c["goal_stated"] == "yes" and c["prompts_answered"] == 1 and c["prompts_on_page"] == 2 and not __import__("earmaster_cases").validate(c), c)
import earmaster_feedback as F
check("34 the marks never reach the AI prompt", "goal_stated" not in json.dumps(F.build_messages(c)[0]) and "prompts_answered" not in json.dumps(F.build_messages(c)[0]))
check("21 the repo's real data/ folder was never touched or created", not (Path(APPDIR) / "data").exists())
print(f"{sum(ok)}/{len(ok)} checks passed"); sys.exit(0 if all(ok) else 1)
