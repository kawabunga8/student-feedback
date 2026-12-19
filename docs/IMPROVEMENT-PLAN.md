# Improvement plan: Student Feedback app (2026-12-18)

This is a plan, not a set of changes. Nothing here has been done yet except where it says so. Each phase is its own branch,
its own tests and your go-ahead. The order matters: **build the safety net first, then audit, then tidy, then speed up.**

## What the app looks like today

| Measure | Now | Why it matters |
|---|---|---|
| `app.py` | 3,721 lines: web server, 28 page addresses, sessions, levels, drafting, posting checks | One mistake anywhere can break everything, and it is hard to see what a change touches |
| `ui/assignment.js` | 1,444 lines | Same problem, on the page side |
| Modules that take the shared browser lock themselves | 14 (Teams, OneNote, SharePoint, MySchool, Forms) | 14 copies of "wait for the browser, open it, give it back" that can each go wrong differently |
| Separate name-matching functions | at least 8 (`_norm`, `norm`, `norm_tokens` in 8 files) | "Lee, Sam" can match in one step and fail in the next. The Block B/C roster bug was this kind of problem |
| Test files | 75; 29 need a browser and need the app **and** Ollama stopped | So the full suite is rarely run while you're working. Today I could only run the tests that need neither |
| Bare `except Exception:` | 54, most in the Teams readers | Failures are swallowed silently instead of reported |
| Saved assignment records | 61, about 12 of them repeats (Scales 1 ×3, Design Ad ×3, Task 4 ×2, EarMaster weeks) | Easy to open the wrong one; the "duplicate Task 4" problem is still open |
| Draft randomness | drafts use temperature 0.4–0.8 (`feedback.py:687`) | The same work can get a noticeably different draft each time |
| Trial and spike scripts in `tools/` | 5 spikes or trials, some now copied into the app | Old copies drift out of step (today's quote check was in two places; now one) |

## Inefficiencies seen in real use this term

1. **Word attachments are read one student at a time by hand** (8 students on Task 3 alone). `attachment_collect.py`
   exists but didn't find them. Collection should pick up notebook page **and** attachments in one pass, and say which it used.
2. **Background drafts were hard to get back.** Delivered results only live in the job file, so I had to write scripts
   (`draft.py`, `deliver.py`) to read them. The page should show finished jobs and let you apply them again.
3. **The MySchool link is asked for at posting time** (Task 3 is waiting on it). It should be saved with the assignment
   when it is created, or found by title.
4. **Levels:** the counting rule gave no level to half of Task 3. On this branch, an optional rubric check (off by
   default) fills that gap, but on 25 students you had already approved it matched only 6 of your levels. Counting
   matched 15. It also leans low (17 of the 19 misses were lower than you) and sometimes quotes text printed on every
   student's page. So it stays an off-by-default helper until it agrees better. One fix to try: treat a sentence that
   appears on most students' pages as template text, not evidence.
5. **Repeat assignment records** come from re-importing. Import should offer to reopen the existing record.

## Phase 0: safety net (do this first, change no behaviour)

- **Let the tests run while the app is open.** Give `run_all.py` its own ports (for example 8865 and 11534). This one
  change means the whole suite can run before every commit instead of almost never.
- **A feature list.** Write down every feature you use (collect from OneNote, draft, review tick, nosub, Teams Return,
  MySchool save, Team assessment, level warning, …) in a table, with the test that covers it. Gaps become visible.
- **"Characterisation" tests for the gaps.** Before code is moved, add a test that records what it does now, using a
  made-up class that goes collect → draft → review → post (posting faked). If a later tidy-up changes the result, the
  test fails.
- **Coverage report.** Run the suite with `coverage.py` once to see which lines are never exercised. That is also how
  dead code is found.
- **A git tag before each phase** (for example `before-phase-1`), so any phase can be undone in one step.

## Phase 1: audit (read and report, no changes)

In this order, each ending in a short written report:

1. **Privacy:** check every tracked file for real student names or IDs (the repo is public). Confirm the Assessment
   folder, job files and caches are ignored. Re-check after each phase.
2. **Feature-to-test map:** from Phase 0, list features with no test.
3. **Dead code:** functions and files nothing calls (coverage report plus `vulture`), and spikes that the app replaced.
4. **Duplication:** name matching, browser-lock handling, JSON read/write, level names, prompt text.
5. **Error handling:** each of the 54 bare `except` lines is either narrowed or made to report what failed.
6. **Outward actions:** every place that can post, send or save outside the computer. Confirm each goes through the
   review gate and the exact-preview step. This is the most important list to keep correct.

## Phase 2: consolidate (one small change per commit, full suite after each)

- **One name matcher** (`names.py`) used everywhere, with a test table of real-world shapes ("Last, First", nicknames,
  accents, two-part surnames). All made up.
- **One browser-session helper** for the lock, sign-in wait and close, used by the 14 modules.
- **Split `app.py`** into sessions, drafting and levels, posting checks, and routes. Move code only, with no edits, so
  the tests prove nothing changed.
- **Retire spikes** that the app replaced, after the coverage report shows nothing uses them.

## Phase 3: consistent results

- **Drafts:** lower the temperature to 0 to 0.2 and keep the retry only for drafts that fail the checks. Compare old and
  new with `tools/draft_quality.py` on the made-up cases before switching.
- **Pin the model.** Record the model name and version on each draft (partly done in `basis`). Re-run the quality and
  agreement checks whenever the model changes.
- **Level agreement as a standing check.** Run `tools/level_agreement.py` on your approved levels each term. A change
  that makes agreement worse, or makes levels lean higher, is not merged.

## Phase 4: workflow speed-ups

In order of time saved: attachments in collection (1), the finished-jobs view (2), saving the MySchool link at creation
(3), and import reusing existing records (5).

## How we make sure nothing is lost

1. Tests come before changes (Phase 0), and every phase starts from a green full suite.
2. Each commit does one thing, and the full suite plus the coverage report run after it. Coverage must not drop.
3. A short hands-on check on a made-up class after each phase: collect, draft, review, and preview posting. Never post.
4. Risky behaviour changes ship switched off behind a setting until you've tried them (as the rubric-level checkbox does).
5. Each phase is tagged in git, so it can be rolled back. Nothing is pushed or opened as a pull request until you say so.
