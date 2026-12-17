"""Copy EarMaster reflections from the Student Feedback app into the private vault (ETEC 543 Assignment 2 study).

Run it yourself, in Terminal, from this folder. Nothing is sent anywhere. Only counts are shown on screen:
names and reflection text are written only inside the vault.

    python3 app_to_vault.py key          VAULT    make VAULT/key.csv from the app's "Week of Nov 23" sessions
    python3 app_to_vault.py reflections  VAULT    copy consenting students' pages into VAULT/nov23 and VAULT/nov30
    python3 app_to_vault.py earmaster    VAULT    build VAULT/<week>/earmaster.csv from the per-student EarMaster exports
    python3 app_to_vault.py marking-sheet VAULT/<week>   a marking.csv for the rules' hand-coded fields
    python3 app_to_vault.py marking-apply VAULT/<week>   copy the filled-in marks into the case files

1. `key` reads every saved "EarMaster Reflection - Week of Nov 23" session (all Bands) and writes VAULT/key.csv:
   one row per student, a random code, the grade (from the class list the student is matched to in the app) and
   consent as read from the YES/NO question on their Nov 23 page. A "notes" column says how each value was found.
   Read key.csv yourself and correct it before step 2: consent decides who is included, and earmaster_name must
   be spelled the way the EarMaster export spells it.
2. `reflections` reads VAULT/key.csv and, for students whose consent is "yes" only, writes one .txt per week into
   VAULT/<week>/reflections/ (named like the OneNote name), and copies key.csv into each week folder. The Week of
   Nov 30 page has no consent question, so the Nov 23 answer carries forward. Students without consent are never
   copied, and a page left from an earlier run for a student who is no longer "yes" is removed.
3. `earmaster` reads the per-student EarMaster exports (~/Desktop/EarMasterCSV: EarMasterCSV_Students.csv plus one
   EarMasterCSV_Results_<username>.csv per student) for consenting students only, keeps each week's 30-day window
   (ending Nov 29 and Dec 4), and writes VAULT/<week>/earmaster.csv in the layout earmaster_columns.json describes.
   Shingo's rules (Dec 6): attempts in the "General Workshops" workbook are the assigned work, every other workbook
   is self-chosen; an attempt scoring 90% or more counts as passed. Durations are never copied.
4. Run earmaster_intake.py on each week folder: intake, run, scrub, publish (README, "Real students: private intake").

Nothing is guessed. When the app holds two different versions of a student's page, a page has no answers, or a
grade is unclear, it is listed in VAULT/app-to-vault-check.txt (inside the vault) and left out.
The "About this reflection" consent paragraph, the YES/NO answer and the page's title/date/time lines are removed;
each question stays above its answer, as earmaster_intake expects.
"""
import argparse
import csv
import json
import re
import secrets
import shutil
import sys
from pathlib import Path

import earmaster_intake as I

ASSESSMENT = Path.home() / "Desktop" / "Teaching" / "Assessment"   # where the Student Feedback app saves sessions
YEAR = "2026-27"
WEEKS = ["Nov 23", "Nov 30"]
CONSENT_WEEK = "Nov 23"
TITLE = "EarMaster Reflection – Week of {week}"
EXTRA_COLS = ["notes"]
EARMASTER_DIR = Path.home() / "Desktop" / "EarMasterCSV"
WEEK_ENDS = {"Nov 23": "2026-11-29", "Nov 30": "2026-12-04"}   # last day of each week's 30-day EarMaster window
WINDOW_DAYS = 30
ASSIGNED_WORKBOOKS = ["General Workshops"]
PASS_MARK = 90.0

# The page's own title/date/time lines (same idea as NO_CONTENT_LINE in app.py).
HEADER_LINE = re.compile(
    r"^\s*([A-Za-z][\w \-']{0,60}\s*[–—-]\s*(week of|wk of).*"
    r"|(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2},?\s*\d{0,4}"
    r"|(january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},\s*\d{4}"
    r"|\d{1,2}:\d{2}\s*(am|pm)?)\s*$", re.I)
ABOUT = re.compile(r"^\s*about\s+this\s+reflection\b", re.I)
CONSENT_Q = re.compile(r"may\s+i\s+use\s+your\s+reflection.*?type\s+yes\s+or\s+no\s*:?[ \t]*(.*)$", re.I)
HEADING = re.compile(r"^\s*(look\s+back|before\s+you\s+practi[sz]e|at\s+the\s+end\s+of\s+the\s+week)\s*:?\s*$", re.I)
PROMPT = re.compile(r"^\s*\d{1,2}[.)]\s*(open\s+last\s+week|open\s+earmaster|set\s+one\s+goal|what\s+did\s+you\s+practi|"
                    r"did\s+you\s+keep\s+practi|what\s+changed|did\s+anything\s+besides|where\s+to\s+next)", re.I)
MIN_WORDS = 5          # fewer of the student's own words than this = only the questions are on the page


def week_folder(week):
    return re.sub(r"\W+", "", week).lower()          # "Nov 23" -> "nov23"


# ---------- reading the app's saved sessions ----------
def sessions(root, year, week):
    """Every student card in every saved session for this week, all Bands. Names and text stay in memory."""
    title = TITLE.format(week=week)
    base = Path(root) / year
    files = sorted(set(base.glob(f"*/*/{title}/manifest.json")) | set(base.glob(f"*/*/{title} (*)/manifest.json")))
    cards = []
    for m in files:
        course = m.parent.parent.name                                   # e.g. "Band 11"
        g = re.search(r"\b(9|1[0-2])\b", course)
        data = json.loads(m.read_text(encoding="utf-8"))
        for st in data.get("students", []):
            name = " ".join((st.get("name") or "").split())
            if name:
                cards.append({"name": name, "matched": bool((st.get("student_id") or "").strip()),
                              "grade": int(g.group(1)) if g else None, "nosub": bool((st.get("nosub") or "").strip()),
                              "text": st.get("work") or "", "where": f"{m.parent.parent.parent.name}/{course}"})
    return cards


def by_student(cards):
    groups = {}
    for c in cards:
        groups.setdefault(I.norm(c["name"]), []).append(c)
    return groups


# ---------- consent and cleaning ----------
def classify(answer):
    a = (answer or "").strip()
    if not a:
        return "no answer"
    if re.match(r"^\W*yes\b", a, re.I):
        return "yes"
    if re.match(r"^\W*no\b", a, re.I):
        return "no"
    return "unclear answer"


def consent_lines(lines):
    """(answer, first line of the consent block, last line of it) or (None, None, None) if the page has no question."""
    for i, ln in enumerate(lines):
        m = CONSENT_Q.search(ln)
        if not m:
            continue
        start = i
        for k in range(i, -1, -1):                       # the "About this reflection" paragraph above the question
            if ABOUT.match(lines[k]):
                start = k
                break
        answer, end = m.group(1).strip(), i
        if not answer:                                   # answered on the next line
            for k in range(i + 1, min(i + 4, len(lines))):
                nxt = lines[k].strip()
                if not nxt:
                    continue
                if not (HEADING.match(nxt) or PROMPT.match(nxt)):
                    answer, end = nxt, k
                break
        return answer, start, end
    return None, None, None


def consent_of(text):
    answer, _, _ = consent_lines((text or "").splitlines())
    return None if answer is None else classify(answer)


def clean(text):
    """The page without its consent block and title/date/time lines. Questions and answers stay, in order."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    _, start, end = consent_lines(lines)
    if start is not None:
        lines = lines[:start] + lines[end + 1:]
    lines = [ln.rstrip() for ln in lines if not HEADER_LINE.match(ln)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def own_words(cleaned):
    return sum(len(ln.split()) for ln in cleaned.splitlines() if not (HEADING.match(ln) or PROMPT.match(ln)))


def choose(cards):
    """(text, problem). One clear version of a student's page for the week, or a problem. Never a guess."""
    pages = [clean(c["text"]) for c in cards if not c["nosub"]]
    pages = [p for p in pages if own_words(p) >= MIN_WORDS]
    if not pages:
        return None, "no submission (only the questions, or marked no-submission in the app)"
    versions = {" ".join(p.split()).casefold(): p for p in pages}
    if len(versions) > 1:
        where = sorted({c["where"] for c in cards})
        return None, f"{len(versions)} different versions of the page in the app ({', '.join(where)}): copy the right one by hand"
    return next(iter(versions.values())), None


# ---------- key ----------
def cmd_key(a):
    v = I.need_vault(a.vault)
    out = v / "key.csv"
    if out.exists():
        sys.exit("key.csv already exists in the vault; not overwriting it. Edit it, or move it away to start again.")
    groups = by_student(sessions(a.assessment, a.year, CONSENT_WEEK))
    if not groups:
        sys.exit(f"No saved '{TITLE.format(week=CONSENT_WEEK)}' sessions found under {Path(a.assessment) / a.year}.")
    pool = list(range(1, max(99, len(groups) * 2) + 1))
    rows, tally = [], {"yes": 0, "no": 0, "check": 0, "grade": 0}
    for key in sorted(groups):
        cards = groups[key]
        names = [c["name"] for c in cards]
        name = max(set(names), key=names.count)
        answers = {x for x in (consent_of(c["text"]) for c in cards) if x and x != "no answer"}
        notes = []
        if answers == {"yes"}:
            consent = "yes"
        elif answers == {"no"}:
            consent = "no"
        else:
            consent = ""
            notes.append("consent: " + ("copies of the page disagree" if len(answers) > 1 else
                                        "unclear answer on the page" if answers else "no answer on the page") + ", check by hand")
        grades = {c["grade"] for c in cards if c["matched"] and c["grade"]}
        grade = str(grades.pop()) if len(grades) == 1 else ""
        if not grade:
            notes.append("grade: " + ("matched to more than one class in the app" if grades else "not matched to a class list in the app")
                         + ", fill in by hand")
        code = f"S{pool.pop(secrets.randbelow(len(pool))):02d}"          # random, never derived from the name
        rows.append([name, name, name, "", grade, consent, code, "; ".join(notes) or f"consent read from the {CONSENT_WEEK} page"])
        tally["yes" if consent == "yes" else "no" if consent == "no" else "check"] += 1
        tally["grade"] += not grade
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(I.KEY_COLS + EXTRA_COLS)
        w.writerows(rows)
    print(f"Wrote key.csv with {len(rows)} students: consent yes {tally['yes']}, no {tally['no']}, "
          f"to check by hand {tally['check']}. Grades to fill in by hand: {tally['grade']}.")
    print("Open key.csv in the vault and check it (see the notes column) before running: python3 app_to_vault.py reflections VAULT")
    return 0


# ---------- reflections ----------
def cmd_reflections(a):
    v = I.need_vault(a.vault)
    key = I.load_key(v)
    yes = [r for r in key if I.consents(r)]
    check = []
    for week in WEEKS:
        wd = v / week_folder(week)
        (wd / "reflections").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(v / "key.csv", wd / "key.csv")
        groups = by_student(sessions(a.assessment, a.year, week))
        keep, written = set(), 0
        for r in yes:
            code = r["code"].strip()
            on = r["onenote_name"].strip()
            if re.search(r"[/\\:]", on):
                check.append(f"{week}: code {code}: the OneNote name has a / \\ or : in it, so no file was made")
                continue
            cards = groups.get(I.norm(on)) or groups.get(I.norm(r["name"]))
            if not cards:
                check.append(f"{week}: code {code}: no page for this student in the app's {week} sessions")
                continue
            text, problem = choose(cards)
            if problem:
                check.append(f"{week}: code {code}: {problem}")
                continue
            fn = f"{on}.txt"
            (wd / "reflections" / fn).write_text(text + "\n", encoding="utf-8")
            keep.add(fn)
            written += 1
        removed = 0
        yes_names = {I.norm(r["onenote_name"]) for r in yes}
        for p in (wd / "reflections").glob("*.txt"):          # a page for someone who is not (or no longer) "yes"
            if p.name not in keep and I.norm(p.stem) not in yes_names:   # a page copied by hand for a "yes" student stays
                p.unlink()
                removed += 1
        print(f"{week}: {written} reflections copied to {wd.name}/reflections"
              + (f", {removed} left from an earlier run removed" if removed else ""))
    (v / "app-to-vault-check.txt").write_text("\n".join(check) + ("\n" if check else ""), encoding="utf-8")
    print(f"Consent yes in key.csv: {len(yes)} of {len(key)} students. Only they were copied.")
    print(f"Needs a look: {len(check)}" + ("  (see app-to-vault-check.txt in the vault; nothing was guessed)" if check else ""))
    print("Next: put each week's EarMaster export in its folder as earmaster.csv, then run "
          "python3 earmaster_intake.py intake VAULT/<week> (and run, scrub) for each week.")
    return 0


def cmd_earmaster(a):
    v = I.need_vault(a.vault)
    key = I.load_key(v)
    yes = [r for r in key if I.consents(r)]
    src = Path(a.earmaster_dir)
    roster = src / "EarMasterCSV_Students.csv"
    if not roster.exists():
        sys.exit(f"No EarMasterCSV_Students.csv in {src}")
    users = {}
    for r in I.read_csv(roster):
        users.setdefault(I.norm(r["Name"]), []).append(r["Username"].strip())
    cols = I.load_columns(a.columns)
    info = src / "EarMasterCSV_Info.txt"
    if info.exists():
        lines = [ln.strip() for ln in info.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
        print("EarMaster export: " + " | ".join(lines[1:3]))
    from datetime import datetime, timedelta
    check, attempts = [], {}                                     # attempts: code -> [(when, row)], read once
    for r in yes:
        code = r["code"].strip()
        hits = users.get(I.norm(r["earmaster_name"])) or users.get(I.norm(r["name"])) or []
        if len(hits) != 1:
            check.append(f"code {code}: {'no' if not hits else 'more than one'} EarMaster export under the EarMaster name in key.csv")
            continue
        f = src / f"EarMasterCSV_Results_{hits[0]}.csv"
        if not f.exists():
            check.append(f"code {code}: the EarMaster export file is missing")
            continue
        rows = []
        for row in I.read_csv(f):
            when = I.parse_when(row["Time"])
            try:
                score = float(str(row["Score (%)"]).strip().rstrip("%"))
            except ValueError:
                score = None
            if when is None or score is None:
                check.append(f"code {code}: a date or score could not be read, so this student was left out")
                rows = None
                break
            rows.append((when, row["Lesson title"].strip(), row["Workbook"].strip(), score))
        if rows is not None:
            attempts[code] = (r["earmaster_name"].strip(), rows)
    assigned = {w.casefold() for w in a.assigned}
    for week in WEEKS:
        end = datetime.strptime(WEEK_ENDS[week], "%Y-%m-%d") + timedelta(days=1)    # up to the end of the last day
        start = end - timedelta(days=WINDOW_DAYS)
        wd = v / week_folder(week)
        wd.mkdir(exist_ok=True)
        n_students = n_rows = 0
        with open(wd / "earmaster.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow([cols["student"], cols["datetime"], cols["exercise"], cols["kind"], cols["score"], cols["passed"]])
            for code, (name, rows) in sorted(attempts.items()):
                inside = [x for x in rows if start <= x[0] < end]
                if not inside:
                    check.append(f"{week}: code {code}: no EarMaster attempts in the 30 days before {WEEK_ENDS[week]}")
                    continue
                n_students += 1
                for when, lesson, workbook, score in sorted(inside):
                    w.writerow([name, when.strftime("%Y-%m-%d %H:%M:%S"), lesson,
                                "Assigned" if workbook.casefold() in assigned else "Self-chosen",
                                f"{score:g}", "yes" if score >= a.pass_mark else "no"])
                    n_rows += 1
        print(f"{week}: earmaster.csv written for {n_students} students ({n_rows} attempts, {WINDOW_DAYS} days to {WEEK_ENDS[week]})")
    (v / "app-to-vault-earmaster-check.txt").write_text("\n".join(check) + ("\n" if check else ""), encoding="utf-8")
    print(f"Consent yes in key.csv: {len(yes)}. Only their EarMaster files were opened.")
    print(f"Needs a look: {len(check)}" + ("  (see app-to-vault-earmaster-check.txt in the vault; nothing was guessed)" if check else ""))
    return 0


# ---------- marking sheet for the rules (hand-coded fields) ----------
MARK_COLS = ["case_id", "goal_stated", "area_named", "prompts_answered", "prompts_on_page"]


def cmd_marking_sheet(a):
    """VAULT/<week>/marking.csv: one row per case, prompts_on_page pre-counted from the page. Never overwrites."""
    w = I.need_vault(a.week)
    cases = sorted((w / "cases").glob("S*.json"))
    if not cases:
        sys.exit("No cases in this folder. Run earmaster_intake.py intake on it first.")
    out = w / "marking.csv"
    if out.exists():
        sys.exit("marking.csv already exists here; not overwriting it.")
    with open(out, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(MARK_COLS)
        for p in cases:
            c = json.loads(p.read_text(encoding="utf-8"))
            on_page = sum(1 for ln in c["journal_entry"].splitlines() if PROMPT.match(ln))
            wr.writerow([c["case_id"], c.get("goal_stated", ""), c.get("area_named", ""), c.get("prompts_answered", ""),
                         c.get("prompts_on_page", on_page or "")])
    print(f"Wrote marking.csv with {len(cases)} rows. Fill in goal_stated (yes/no), area_named (one short word or blank) "
          "and prompts_answered; check prompts_on_page. Then: python3 app_to_vault.py marking-apply " + str(a.week))
    return 0


def cmd_marking_apply(a):
    """Copy marking.csv into the case files after checking every row. Nothing is written if any row has a problem."""
    from earmaster_cases import validate
    w = I.need_vault(a.week)
    sheet = w / "marking.csv"
    if not sheet.exists():
        sys.exit("No marking.csv here. Make it with: python3 app_to_vault.py marking-sheet " + str(a.week))
    problems, updates = [], {}
    for r in I.read_csv(sheet):
        code = (r.get("case_id") or "").strip()
        p = w / "cases" / f"{code}.json"
        if not p.exists():
            problems.append(f"{code or '(blank case_id)'}: no case file with this code")
            continue
        c = json.loads(p.read_text(encoding="utf-8"))
        for k in ("goal_stated", "area_named", "prompts_answered", "prompts_on_page"):
            c.pop(k, None)
        goal = (r.get("goal_stated") or "").strip().casefold()
        if goal:
            c["goal_stated"] = goal
        area = (r.get("area_named") or "").strip()
        if area:
            c["area_named"] = area
        ans, page = (r.get("prompts_answered") or "").strip(), (r.get("prompts_on_page") or "").strip()
        if ans or page:
            try:
                c["prompts_answered"], c["prompts_on_page"] = int(ans), int(page)
            except ValueError:
                problems.append(f"{code}: prompts_answered and prompts_on_page must both be whole numbers")
                continue
        bad = validate(c)
        if bad:
            problems.append(f"{code}: {'; '.join(bad)}")
            continue
        updates[p] = c
    if problems:
        print("Nothing was changed. Fix these rows in marking.csv, then run this again:")
        print("\n".join("  " + x for x in problems))
        return 1
    for p, c in updates.items():
        p.write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
    print(f"Marks copied into {len(updates)} case files. The AI never sees them; the rules do. "
          f"Next: python3 earmaster_rules.py {w / 'cases'} --out {w / 'outputs'}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("key", "reflections", "earmaster"):
        s = sub.add_parser(name)
        s.add_argument("vault")
        if name == "earmaster":
            s.add_argument("--earmaster-dir", default=EARMASTER_DIR, help="folder of EarMaster exports (default: ~/Desktop/EarMasterCSV)")
            s.add_argument("--assigned", nargs="*", default=ASSIGNED_WORKBOOKS, help="workbooks that count as assigned (default: General Workshops)")
            s.add_argument("--pass-mark", type=float, default=PASS_MARK, help="score %% that counts as passed (default: 90)")
            s.add_argument("--columns", default=I.COLUMNS_FILE, help="column names file (default: earmaster_columns.json)")
        else:
            s.add_argument("--assessment", default=ASSESSMENT, help="the app's Assessment folder (default: ~/Desktop/Teaching/Assessment)")
            s.add_argument("--year", default=YEAR, help="school-year folder (default: 2026-27)")
    for name in ("marking-sheet", "marking-apply"):
        sub.add_parser(name).add_argument("week", help="a week folder in the vault, e.g. /Volumes/StudentVault/nov23")
    a = ap.parse_args(argv)
    return {"key": cmd_key, "reflections": cmd_reflections, "earmaster": cmd_earmaster,
            "marking-sheet": cmd_marking_sheet, "marking-apply": cmd_marking_apply}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
