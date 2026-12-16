#!/usr/bin/env python3
"""Folder-staging script for the assessment workflow (Phase A, step 1).

Given an assignment's collected student work (one text file per student,
already produced by whatever collection step pulled it from OneNote/Teams/
Canva/etc.), this script:

  1. Writes each student's work into the exact folder convention app.py and
     feedback.py already expect:
       ~/Desktop/Teaching/Assessment/<year>/<quarter>/<course>/<assignment>/FirstName_LastName.txt
  2. Checks the folder against the live class roster (via the student-feedback
     app's own running /api/roster endpoint) to find who's missing.
  3. Flags anything that couldn't be matched to a roster name, by writing a
     clearly-named placeholder file instead of silently dropping it.
  4. Prints an end-of-run summary: how many matched cleanly, how many are
     flagged, and where the folder is.

This script does NOT talk to OneNote, Teams, Canva, SharePoint, or any other
external submission source — that collection step (done separately, via
browser automation) is expected to have already produced one text blob per
student, handed to this script as a simple list of (student_name, work_text)
pairs, or as a folder of loosely-named .txt files to be matched against the
roster.

Run directly for a quick check of what the roster/collected-file matching
would produce (the --dry-run default); nothing is written to the Assessment
folder until you pass --commit.

Usage (dry run, see what would happen):
    python3 stage_submissions.py \
        --course "Computer Studies 10" \
        --assignment "Unit3-Lesson2" \
        --quarter 2 \
        --input ./collected/

Usage (actually write the Assessment folder):
    python3 stage_submissions.py \
        --course "Computer Studies 10" \
        --assignment "Unit3-Lesson2" \
        --quarter 2 \
        --input ./collected/ \
        --commit

--input is a folder of .txt/.md files, one per student. The filename (minus
extension, with underscores read as spaces) is matched against the roster
exactly: its words must be the student's first and last name, in either order.
Reports (names starting with "_") and drafts (*.feedback.md) are skipped.
A file that can't be matched exactly once, a second file for the same student,
or a file for a student who is already staged with different text is written
as "_NEEDS_ATTENTION_<original name>.txt" with the reason inside; existing
student work is never overwritten. The app and feedback.py both ignore "_"
files, so open the folder to deal with them.
"""
import argparse
import datetime as dt
import json
import re
import shutil
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

ASSESSMENT = Path.home() / "Desktop" / "Teaching" / "Assessment"
APP_BASE = "http://127.0.0.1:8765"  # the student-feedback app's own local server


def _norm(s):
    """Lowercase, strip accents/punctuation, collapse whitespace - for fuzzy name matching."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^a-z0-9\s]", " ", s.lower())
    return re.sub(r"\s+", " ", s).strip()


def fetch_roster(course_name, quarter):
    """Ask the running student-feedback app for the live roster of a course/quarter.

    Returns a list of {"id", "first", "last", "grade", "block"} dicts, or
    raises RuntimeError with a clear message if the app isn't running or
    Course Hub can't be reached - the caller should treat that as "no roster
    available, flag everything for manual review" rather than a hard stop.
    """
    url = f"{APP_BASE}/api/roster?name={urllib.parse.quote(course_name)}&quarter={quarter or ''}"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            data = json.load(r)
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(
            f"Can't reach the student-feedback app at {APP_BASE}. "
            f"Make sure it's running (`python3 app.py`) before staging. ({e})"
        )
    if "error" in data:
        raise RuntimeError(f"Roster lookup failed: {data['error']}")
    return data["students"]


def match_student(filename_stem, roster):
    """Match a collected file's name to one roster entry.

    Returns (student_dict_or_None, reason_if_unmatched).
    A roster entry's display name is "First Last". The name matches only when its words, after normalization, are
    exactly the student's first and last name words, in either order ("First Last", "First_Last", "Last, First").
    Anything else (a nickname, an initial, extra words) is flagged for the teacher, never guessed: a looser rule
    once matched "Alex Wong" to "Adam Ng" because "ng" is inside "wong".
    """
    words = sorted(_norm(filename_stem.replace("_", " ")).split())
    if not roster:
        return None, "no roster available"
    if not words:
        return None, "no name"

    exact = [s for s in roster if sorted(_norm(f"{s['first']} {s['last']}").split()) == words]
    if len(exact) == 1:
        return exact[0], None
    if len(exact) > 1:
        return None, "matched more than one roster entry (duplicate name?)"
    return None, "no confident roster match (the name must be exactly the class-list first and last name)"


AUTO_SUFFIX = re.compile(r"\s*\((?:Q\d(?:\s*/\s*Q\d)*|full year)\)\s*$", re.I)


def base_course_name(name):
    """A course's name without the quarter suffix the app adds to tell same-named courses apart ("ICT 9 (Q1)" ->
    "ICT 9"). The term is already its own folder level, so in a path the suffix only split one course's work in two."""
    return AUTO_SUFFIX.sub("", str(name or "")).strip()


def staged_path(year, quarter, course, assignment):
    safe = lambda s: re.sub(r"[\/:*?\"<>|]", "-", s.strip())
    return (
        ASSESSMENT
        / safe(str(year))
        / f"Q{quarter}"
        / safe(base_course_name(course))
        / safe(assignment)
    )


def is_submission_name(name):
    """True for a file that can be a student's work: not a report this workflow writes (names starting with "_",
    such as _MISSING_SUBMISSIONS.txt or _NEEDS_ATTENTION_*.txt) and not a draft (<name>.feedback.md)."""
    return not name.startswith(("_", ".")) and not name.lower().endswith(".feedback.md")


def plan_stage(files, roster, dest):
    """Decide what staging would write, without writing anything.

    Each file is matched to the roster. A student with more than one file is flagged with all of them (the teacher
    picks one), never resolved by whichever file sorts last. A student whose work is already staged with different
    text is flagged rather than overwritten; the same text is reported as unchanged. Returns a dict with matched
    [(orig, out_name, text)], flagged [(orig, reason, text)], unchanged [(orig, out_name)] and missing [student]."""
    by_student, flagged, covered = {}, [], set()
    for f in files:
        text = f.read_text(encoding="utf-8-sig", errors="replace").strip()
        if not text:
            flagged.append((f.name, "file is empty", ""))
            continue
        student, reason = match_student(f.stem, roster)
        if not student:
            flagged.append((f.name, reason, text))
            continue
        covered.add(student["id"])
        by_student.setdefault(student["id"], (student, []))[1].append((f, text))

    matched, unchanged = [], []
    for student, items in by_student.values():
        out_name = f"{student['first']}_{student['last']}.txt"
        if len(items) > 1:
            names = ", ".join(f.name for f, _ in items)
            for f, text in items:
                flagged.append((f.name, f"more than one file for {out_name} ({names}); keep one and stage again", text))
            continue
        f, text = items[0]
        out = Path(dest) / out_name
        if out.exists():
            if out.read_text(encoding="utf-8", errors="replace").strip() == text:
                unchanged.append((f.name, out_name))
            else:
                flagged.append((f.name, f"{out_name} is already staged with different text; not replaced", text))
            continue
        matched.append((f.name, out_name, text))

    missing = [s for s in roster if s["id"] not in covered]
    return {"matched": matched, "flagged": flagged, "unchanged": unchanged, "missing": missing}


def stage(course, assignment, quarter, input_dir, year, commit):
    input_dir = Path(input_dir)
    if not input_dir.is_dir():
        sys.exit(f"Input folder not found: {input_dir}")

    files, skipped = [], []
    for f in sorted(input_dir.iterdir()):
        if f.suffix.lower() not in {".txt", ".md"} or f.name.startswith("."):
            continue
        if not is_submission_name(f.name):
            skipped.append(f.name)           # a report (_MISSING_..., _NEEDS_ATTENTION_...) or a .feedback.md draft
            continue
        files.append(f)
    if not files:
        sys.exit(f"No student .txt/.md files found in {input_dir}")

    try:
        roster = fetch_roster(course, quarter)
        roster_note = f"{len(roster)} students in {course} (live roster)."
    except RuntimeError as e:
        roster = []
        roster_note = f"WARNING: {e} Everything will be flagged for manual review."

    dest = staged_path(year, quarter, course, assignment)
    plan = plan_stage(files, roster, dest)
    matched, flagged, unchanged, missing = plan["matched"], plan["flagged"], plan["unchanged"], plan["missing"]

    # --- report ---
    print(f"\nCourse:      {course}")
    print(f"Assignment:  {assignment}")
    print(f"Quarter:     {quarter}")
    print(f"Roster:      {roster_note}")
    print(f"Destination: {dest}")
    print(f"\n{'DRY RUN - nothing written yet' if not commit else 'WRITING FILES'}")
    print("-" * 60)
    print(f"Matched cleanly:    {len(matched)}")
    for orig, out_name, _ in matched:
        print(f"   {orig}  ->  {out_name}")
    if unchanged:
        print(f"\nAlready staged, same text (left as is): {len(unchanged)}")
        for orig, out_name in unchanged:
            print(f"   {orig}  =  {out_name}")
    print(f"\nFlagged (need attention): {len(flagged)}")
    for name, reason, _ in flagged:
        print(f"   {name}  -  {reason}")
    if skipped:
        print(f"\nSkipped (reports and drafts, not student work): {len(skipped)}")
        for name in skipped:
            print(f"   {name}")
    print(f"\nOn roster but no submission found: {len(missing)}")
    for s in missing:
        print(f"   {s['first']} {s['last']}")
    print("-" * 60)

    if not commit:
        print("\nRun again with --commit to actually write these files.")
        return

    dest.mkdir(parents=True, exist_ok=True)
    for orig, out_name, text in matched:
        out = dest / out_name
        if out.exists():                     # appeared since planning: never replace a student's work
            flagged.append((orig, f"{out_name} appeared while staging; not replaced", text))
            continue
        out.write_text(text, encoding="utf-8")
    for name, reason, text in flagged:
        safe = re.sub(r"[\/:*?\"<>|]", "-", name)
        flag_path = dest / f"_NEEDS_ATTENTION_{safe}.txt"
        note = f"[Needs attention: {reason}]\n[Original file: {name}]\n\n{text}"
        flag_path.write_text(note, encoding="utf-8")
    missing_path = dest / "_MISSING_SUBMISSIONS.txt"
    if missing:
        missing_note = "\n".join(f"- {s['first']} {s['last']}" for s in missing)
        missing_path.write_text(
            f"On the roster for {course} but no submission found when this batch was staged "
            f"({dt.date.today().isoformat()}):\n\n{missing_note}\n",
            encoding="utf-8",
        )
    elif missing_path.exists():
        missing_path.unlink()                # an older list would name students who have since been staged

    print(f"\nDone. Folder ready for Phase A drafting:\n  {dest}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--course", required=True, help='Exact course name as Course Hub/the app shows it, e.g. "Computer Studies 10"')
    ap.add_argument("--assignment", required=True, help="Short assignment name/slug, used as the folder name")
    ap.add_argument("--quarter", required=True, help="Quarter number, e.g. 2")
    ap.add_argument("--input", required=True, help="Folder of collected .txt/.md files, one per student")
    ap.add_argument("--year", default=None, help="School year folder name, e.g. 2026-27 (default: current Course Hub school year, falls back to this calendar year)")
    ap.add_argument("--commit", action="store_true", help="Actually write the Assessment folder (default is dry-run)")
    args = ap.parse_args()

    year = args.year or str(dt.date.today().year)
    stage(args.course, args.assignment, args.quarter, args.input, year, args.commit)


if __name__ == "__main__":
    main()
