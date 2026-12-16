"""Staging and command-line drafting never give work to the wrong student, never overwrite work or drafts, and never
treat reports or drafts as student work. Invented names in a temporary HOME; no app, Course Hub, model or browser."""
import os, sys, tempfile
from pathlib import Path
from _common import APPDIR, guard
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
import stage_submissions as S, feedback as F
ok = []
def check(l, c, x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ") + l + (("  | " + str(x)[:200]) if x != "" else ""))

R = [{"id": 1, "first": "Adam", "last": "Ng"}, {"id": 2, "first": "Amy", "last": "Li"}, {"id": 3, "first": "Sarah", "last": "Smith"},
     {"id": 4, "first": "Mary Ann", "last": "De Vries"}, {"id": 5, "first": "Jo", "last": "Park"}]
m = lambda n: (S.match_student(n, R)[0] or {}).get("id")

# 1 matching is exact or flagged
check("1a 'First_Last' matches", m("Adam_Ng") == 1)
check("1b 'Last, First' matches", m("Park, Jo") == 5)
check("1c accents, case and multi-word names match", m("mary ann DE VRIES") == 4)
check("1d a surname inside a longer surname does not match (Alex Wong is not Adam Ng)", m("Alex_Wong") is None)
check("1e Alison Lim is not Amy Li", m("Alison Lim") is None)
check("1f a different first name with the same surname and initial does not match", m("Samuel Smith") is None)
check("1g a first-name-plus-initial file name is flagged, not guessed", m("Sarah_S") is None)
check("1h an unmatched name gives a reason", "no confident" in S.match_student("Zed Stranger", R)[1])
check("1i two roster students with the same name are refused", S.match_student("Adam Ng", R + [{"id": 9, "first": "Adam", "last": "Ng"}])[0] is None)
check("1j an empty name is flagged", S.match_student("", R)[0] is None)

# 2 staging plan
def folder(files):
    d = Path(tempfile.mkdtemp(dir=HOME))
    for n, t in files.items(): (d / n).write_text(t, encoding="utf-8")
    return d

inp = folder({"Adam_Ng.txt": "first version", "Adam Ng v2.txt": "x", "Ng, Adam.md": "second version", "Amy_Li.txt": "amy work",
              "Amy_Li.feedback.md": "a draft", "_MISSING_SUBMISSIONS.txt": "- Sarah Smith", "_NEEDS_ATTENTION_x.txt": "note",
              "Sarah_Smith.txt": "   "})
files = [f for f in sorted(inp.iterdir()) if S.is_submission_name(f.name)]
check("2a reports and drafts are not submissions", sorted(f.name for f in files) == ["Adam Ng v2.txt", "Adam_Ng.txt", "Amy_Li.txt", "Ng, Adam.md", "Sarah_Smith.txt"],
      [f.name for f in files])
dest = Path(HOME) / "dest"
p = S.plan_stage(files, R, dest)
fl = {n: r for n, r, _ in p["flagged"]}
check("2b two files for one student are both flagged, neither staged", "Adam_Ng.txt" in fl and "Ng, Adam.md" in fl and "more than one file" in fl["Adam_Ng.txt"]
      and not any(o == "Adam_Ng.txt" for _, o, _ in p["matched"]), p)
check("2c the student with two files still counts as having submitted", 1 not in [s["id"] for s in p["missing"]])
check("2d an unmatched name is flagged", "Adam Ng v2.txt" in fl)
check("2e an empty file is flagged and its student is missing", "Sarah_Smith.txt" in fl and 3 in [s["id"] for s in p["missing"]])
check("2f the clean file is matched", [(o, n) for o, n, _ in p["matched"]] == [("Amy_Li.txt", "Amy_Li.txt")], p["matched"])

dest.mkdir()
(dest / "Amy_Li.txt").write_text("amy work", encoding="utf-8")
p = S.plan_stage([inp / "Amy_Li.txt"], R, dest)
check("2g the same text already staged is reported unchanged", p["unchanged"] == [("Amy_Li.txt", "Amy_Li.txt")] and not p["matched"], p)
(dest / "Amy_Li.txt").write_text("edited earlier", encoding="utf-8")
p = S.plan_stage([inp / "Amy_Li.txt"], R, dest)
check("2h different text already staged is flagged, not replaced", p["flagged"] and "already staged" in p["flagged"][0][1] and not p["matched"], p)

# 3 a committed run writes nothing over existing work and keeps report names apart
S.fetch_roster = lambda course, quarter: R
S.staged_path = lambda *a: dest
inp2 = folder({"Amy_Li.txt": "new amy text", "Jo_Park.txt": "jo work", "Zed.txt": "z1", "Zed.md": "z2"})
(dest / "_MISSING_SUBMISSIONS.txt").write_text("stale", encoding="utf-8")
S.stage("ICT 9", "Task 1", "1", inp2, "2026-27", True)
check("3a existing work is kept", (dest / "Amy_Li.txt").read_text() == "edited earlier")
check("3b the new text goes to a needs-attention note", "new amy text" in (dest / "_NEEDS_ATTENTION_Amy_Li.txt.txt").read_text())
check("3c a new student is staged", (dest / "Jo_Park.txt").read_text() == "jo work")
check("3d a .txt and a .md with the same name get separate notes", (dest / "_NEEDS_ATTENTION_Zed.txt.txt").exists() and (dest / "_NEEDS_ATTENTION_Zed.md.txt").exists())
check("3e the missing list is rewritten for this run", "Adam Ng" in (dest / "_MISSING_SUBMISSIONS.txt").read_text())
inp3 = folder({f"{s['first']}_{s['last']}.txt": "w" for s in R})
for s in R: (dest / f"{s['first']}_{s['last']}.txt").unlink(missing_ok=True)
S.stage("ICT 9", "Task 1", "1", inp3, "2026-27", True)
check("3f a stale missing list is removed when nobody is missing", not (dest / "_MISSING_SUBMISSIONS.txt").exists())

# 4 feedback.py drafts only student work
d = folder({"Adam_Ng.txt": "w", "Amy_Li.md": "w", "Amy_Li.feedback.md": "draft", "_MISSING_SUBMISSIONS.txt": "x",
            "_NEEDS_ATTENTION_Zed.txt.txt": "x", ".hidden.txt": "x"})
check("4a reports, hidden files and drafts are not drafted", [f.name for f in F.submission_files(d)] == ["Adam_Ng.txt", "Amy_Li.md"], F.submission_files(d))

calls = []
F.pick_model = lambda *a: "stand-in"
F.describe = lambda m: m
F.generate = lambda *a, **k: calls.append(a[3]) or "new draft"
(d / "rubric.txt").write_text("Looking for: a claim", encoding="utf-8")
(d / "rubric.txt").rename(Path(HOME) / "rubric.txt")
sys.argv = ["feedback.py", str(d), "--rubric", str(Path(HOME) / "rubric.txt"), "--out", str(d)]
F.main()
check("4b an existing draft is kept, the other student is drafted", calls == ["Adam_Ng"] and (d / "Amy_Li.feedback.md").read_text() == "draft", calls)
F.main()
check("4c running again drafts nobody and never drafts a draft", calls == ["Adam_Ng"] and not (d / "Amy_Li.feedback.feedback.md").exists(), calls)
sys.argv.append("--overwrite"); F.main()
check("4d --overwrite redrafts both", sorted(calls[1:]) == ["Adam_Ng", "Amy_Li"] and "new draft" in (d / "Amy_Li.feedback.md").read_text(), calls)

print(f"\n{sum(ok)}/{len(ok)} passed"); sys.exit(0 if all(ok) else 1)
