#!/usr/bin/env python3
"""How often do the app's suggested levels agree with the levels the teacher actually approved?

    python3 tools/level_agreement.py ASSIGNMENT_ID [ASSIGNMENT_ID ...] [--model qwen2.5:14b] [--no-model] [--limit N]

For every student whose card was approved (the level in the approved snapshot, and the work as it was then), it compares
two suggestions with the teacher's level:
  count - the counting rule (answered prompts; empty labels don't count)
  rubric- the rubric judgement with quoted evidence (level_suggest), when the assignment has a Teams rubric
          (skipped with --no-model; this asks the local model twice or more per student, so it takes a while)

It prints how many are the same, one level off, further off, and whether the misses lean high or low. Per-student rows
are written to a CSV under ~/Desktop/Teaching/Assessment/level-trials, never in the repo. Nothing is posted or changed.
"""
import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import app             # noqa: E402
import level_suggest   # noqa: E402

OUT = Path.home() / "Desktop" / "Teaching" / "Assessment" / "level-trials"
LEVELS = level_suggest.LEVELS


def plain(level):
    """Proficient+ counts as Proficient here; anything that isn't one of the four levels is ""."""
    lv = str(level or "").strip().rstrip("+").strip()
    return lv if lv in LEVELS else ""


def _snapshot(field):
    """The approved snapshot inside a saved approval/posting record (stored as text), or {}."""
    try:
        rec = field if isinstance(field, dict) else json.loads(field) if str(field or "").startswith("{") else {}
        bound = rec.get("bound") or (rec.get("teams") or {}).get("bound") or (rec.get("myschool") or {}).get("bound")
        return json.loads(bound) if bound else {}
    except (ValueError, TypeError, AttributeError):
        return {}


def approved_rows(students):
    """[(name, work, teacher level)] for students with an approved or posted snapshot that holds a level and real work."""
    rows = []
    for st in students:
        snap = _snapshot(st.get("posting")) or _snapshot(st.get("approval"))
        level, work = plain(snap.get("level")), str(snap.get("work") or "")
        if level and app.substantive_work(work):
            rows.append((snap.get("name") or st.get("name") or "student", work, level))
    return rows


def distance(mine, theirs):
    return None if not (mine and theirs) else LEVELS.index(theirs) - LEVELS.index(mine)


def tally(pairs):
    """pairs: [(teacher, suggested)]. Counts of same / one off / further / no suggestion, and how many were too high or low."""
    t = {"compared": 0, "same": 0, "one_off": 0, "further": 0, "none": 0, "higher": 0, "lower": 0}
    for mine, theirs in pairs:
        t["compared"] += 1
        d = distance(mine, theirs)
        if d is None:
            t["none"] += 1
            continue
        t["same" if d == 0 else "one_off" if abs(d) == 1 else "further"] += 1
        if d:
            t["higher" if d > 0 else "lower"] += 1
    return t


def line(name, t):
    if not t["compared"]:
        return f"{name:7} nothing to compare"
    return (f"{name:7} {t['same']} of {t['compared']} the same, {t['one_off']} one level off, {t['further']} further off, "
            f"{t['none']} no level offered; misses: {t['higher']} higher, {t['lower']} lower")


def load(aid):
    rec = app.load_assignment_record(aid)
    session = (app.load_session(aid) or {}).get("session") or {}
    teams = rec.get("teams") or {}
    instructions = rec.get("instructions") or (teams.get("imported") or {}).get("instructions") or ""
    return rec, session.get("students") or [], instructions, rec.get("worksheet", ""), teams.get("rubric")


def run(a):
    if not a.no_model:
        level_suggest_local_only(a.model)
    out_rows, totals = [], {"count": [], "rubric": []}
    for aid in a.assignments:
        rec, students, instructions, worksheet, rubric = load(aid)
        rows = approved_rows(students)[: a.limit or None]
        print(f"\n{rec.get('title', aid)} ({aid}): {len(rows)} approved students with work and a level")
        for i, (name, work, mine) in enumerate(rows, 1):
            sig = app.submission_signal(work, instructions, worksheet)
            count = plain(app.SIGNAL_LEVEL.get(sig["state"], ""))
            judged = {"level": "", "criteria": []}
            if rubric and not a.no_model:
                print(f"  {i} of {len(rows)} ...", flush=True)
                judged = level_suggest.suggest(a.model, instructions, rubric, rec.get("grade", ""), app.work_for_model(work, worksheet), worksheet)
            totals["count"].append((mine, count))
            if rubric and not a.no_model:
                totals["rubric"].append((mine, judged["level"]))
            out_rows.append({"assignment": rec.get("title", aid), "student": name, "teacher": mine, "count": count,
                             "rubric": judged["level"], "evidence": " | ".join(f"{c['criterion']}: {c['level']} {c['quote'] or c['why']}" for c in judged["criteria"])})
    print()
    for k in ("count", "rubric"):
        if totals[k]:
            print(line(k, tally(totals[k])))
    if out_rows:
        OUT.mkdir(parents=True, exist_ok=True)
        path = OUT / f"agreement-{datetime.now():%Y%m%d-%H%M%S}.csv"
        with open(path, "w", newline="", encoding="utf-8") as h:
            w = csv.DictWriter(h, list(out_rows[0]))
            w.writeheader()
            w.writerows(out_rows)
        print(f"\nPer-student rows: {path}")


def level_suggest_local_only(model):
    import urllib.parse
    backend, name = app.fb.split_model(model)
    host = urllib.parse.urlparse(app.fb.BACKENDS[backend]["url"]).hostname
    if host not in ("localhost", "127.0.0.1", "::1") or "cloud" in name.lower():
        sys.exit("Stopped: this check only uses a model running on this computer.")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("assignments", nargs="+")
    ap.add_argument("--model", default=app.fb.DEFAULT_MODEL)
    ap.add_argument("--no-model", action="store_true", help="compare the counting rules only (fast)")
    ap.add_argument("--limit", type=int, default=0, help="at most this many students per assignment")
    run(ap.parse_args(argv))


if __name__ == "__main__":
    main()
