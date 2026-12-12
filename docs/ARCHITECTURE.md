# Architecture — assessment workflow

What the pieces are, where each one runs, how student work moves between
them, and the limits that decide where each step has to happen. Companion to
`WORKFLOW.md` (the plan and current status) and `TEAMS-ASSIGNMENT-SETUP.md`
(how to set up an assignment so this all runs cleanly). Last updated
2026-11-02.

## Design goal: local first

Shingo's goal (2026-10-30): the local LLM on the Mac runs most of the
process. Student work stays on the Mac wherever it can, and routine runs
don't need a Claude session. Claude builds and maintains the tooling and
handles what the local side can't. This document describes the system as it
is today and, under "Target", how it moves toward that goal.

## Current implementation status — 2026-11-02

Build small working prototypes, verify one real case, then refine. The dated logs below preserve earlier states; this summary is the current starting point.

| Capability | Built and verification scope |
|---|---|
| Assignment design, Course Hub context, saved sessions and approvals | Built; server rechecks approvals and edits invalidate review. Teacher chooses every level. |
| Background drafting and optional Teams rubric | Built. Real Qwen2.5 14B benchmark accepted 2/7 invented cases, neither first try; missing criterion names blocked five. Criterion-by-criterion reliability needs refinement. |
| Teams assignment/rubric reader | Wording/counts verified on Task 4 and Graphics Design Challenge; rubric descriptors verified on the latter only. Attachments are listed, not read. |
| Typed OneNote collection | One short typed page verified through the app, including save/reopen. Up to 40 pasted page addresses and roster matching are built and synthetic-tested; broader live collection is unverified. |
| Forms file import | One real English quiz export verified through parser and temporary upload UI: one response, 11 question blocks, score separate and no level assigned. Direct Forms web import and image/file answers are not built. |
| Per-student Teams statuses and Class overview | Built; the status read now includes the Returned tab. Posted marks are per destination and set by a verified post; the overview shows progress for Teams and MySchool separately. Live-checked on Task 2 (26 To return + Returned). |
| Teams posting (one student or the class) | One-session engine (`teams_batch.py`): reads the roster once, skips students already Returned, flags unmatched names, posts and Returns each approved student, and verifies from the Returned tab plus a read-back of the feedback Teams kept. **Verified live on 2026-11-03: 18 students, ICT 9 Q1 Task 2.** Not verified: what a Return sends the student, other assignment layouts. |
| MySchool saving (one student or the class) | One-session engine (`myschool_batch.py`): needs only the Assessment address, reads the assignment's own title/course/publication, matches students by name, previews each criterion and comment, saves per student and verifies by reopening. **Verified live on 2026-11-03: 18 students, single-criterion assignment, Graded status set.** Not verified: assignments with several criteria. |
| Image transcription and transcription benchmark | Built; synthetic-tested only. PNG/JPEG to a local Ollama vision model; teacher edits and roster-matches the text. Not automatic OneNote image capture. Each image preview is bound to the saved assignment open when it was chosen; a switch discards it (synthetic-tested). |

Mandatory review remains in place. Posting to Teams and MySchool is one student or the whole class from one dialog per destination; each write needs your one confirmation and that student's approval to be current at the moment of writing. Quality reports, raw exports, student work and staging folders must stay out of commits.

**Validation:** the 17-file Mac run had 586 passes and two UI failures; MySchool and Teams statuses passed separately (44/44 and 29/29), covering 591 checks across runs. This was not a clean combined pass. The newer overview/vision tests are recorded separately below; earlier cloud counts do not establish a Mac pass.

**Next milestone:** repeat the verified Teams-and-MySchool flow on a second assignment type (several criteria, a different Teams layout) and on a second class; read the work of the ten roster students with no submission; keep the model-consistency, broader-collection and image-transcription items open. Two assignments' live runs are the evidence so far: do not treat them as covering every layout.

## MySchool pilot addition (2026-11-01)

`myschool_post.py` and `ui/myschool.js` add an explicit one-student preview/Save path, queued as `myschool_inspect` and `myschool_save`. This supersedes the table's "posting not built" status for this narrowly scoped pilot only. `approved_for_posting(..., destination="myschool_pilot")` reuses server approval validation; other automated posting remains gated off. A subprocess uses the tools Python and shared Chrome lock. Before it edits or clicks Save it requests authorization from the parent, which locks and rechecks the saved review until read-back completes. Names/comments stay in Assessment sidecars, not the job journal. The preview fingerprint binds existing remote values, target student, publication state and the local approval. Preview claims are single-use. The initial single-criterion pilot now also accepts one teacher-selected level per criterion in page order; no assignment publication, batch posting or automatic resume/retry is provided. Live saving is still unverified.

## Overview

```mermaid
flowchart LR
  subgraph M365["Microsoft 365 (reached only through a browser)"]
    CN["Class Notebook<br/>OneNote on each class team's SharePoint site"]
    TA["Teams Assignments"]
  end
  MS["MySchool<br/>rcs.myschoolmanagement.com"]
  CL["Claude session<br/>Anthropic cloud"]
  GH[("GitHub<br/>kawabunga8/student-feedback (private)")]
  subgraph Mac["Shingo's Mac"]
    BP["Claude's browser pane<br/>(in the Claude desktop app)"]
    VM["Device-bridge shell<br/>Linux VM, connected folders only"]
    APP["student-feedback app<br/>127.0.0.1:8765"]
    OL["Ollama qwen2.5:14b<br/>localhost:11434"]
    CH["Course Hub<br/>localhost:3005"]
    AF[("Assessment folder<br/>~/Desktop/Teaching/Assessment")]
    REPO[("~/Repos-folder/student-feedback")]
  end
  CL --> BP
  CL --> VM
  BP --> CN
  BP --> TA
  BP --> MS
  BP --> APP
  APP --> OL
  APP --> CH
  APP --> AF
  VM --> REPO
  REPO --> GH
```

## Components

| Component | Runs where | Role | Holds student data? |
|---|---|---|---|
| `student-feedback` app (`app.py`) | Mac, `127.0.0.1:8765` | Web page for loading work, setting levels, drafting and exporting feedback | Yes, on the Mac only |
| `feedback.py` | Mac | Prompt, model call (Ollama or LM Studio), and batch CLI (`<name>.feedback.md` per student) | Yes, on the Mac only |
| `stage_submissions.py` | Mac | Phase A staging: matches collected files to the live class list and writes the Assessment folder | Yes |
| Ollama, `qwen2.5:14b` | Mac, `localhost:11434` | Local model engine (the default); nothing goes to a cloud model for drafting | Yes, on the Mac only |
| LM Studio (not installed) | Mac, `localhost:1234` (OpenAI-style API) | Optional second engine. The app still supports it; LM Studio and its MLX model were removed on 2026-10-31 after testing (see "Engine choice") | Only if reinstalled |
| Course Hub | Mac, `localhost:3005` (with Colima and a shared database) | Courses, quarter dates, class lists | Class lists |
| Assessment folder | `~/Desktop/Teaching/Assessment/<year>/<quarter>/<course>/<assignment>/` | Phase A output, Stage 3 review, Phase B input | Yes |
| Claude session (Cowork) | Anthropic's cloud, linked to the Mac | Runs Phase A and Phase B: reads submissions, drives the browser, runs scripts | Reads work and feedback while working |
| Device-bridge shell | A Linux VM on the Mac | Runs commands in folders connected to the session; edits this repo | Only what's in connected folders |
| Claude's browser pane | Inside the Claude desktop app on the Mac | Teams, OneNote, MySchool, and the feedback app | On screen |
| Claude in Chrome | Shingo's Chrome, through the extension | Alternative browser | On screen |
| Teams Assignments | Microsoft 365 | Assignments, submissions, feedback, Return | Yes |
| Class Notebook | OneNote, stored on each class team's SharePoint site | Main place students submit | Yes |
| MySchool | `rcs.myschoolmanagement.com` | Proficiency levels and comments | Yes |
| GitHub repo (private) | GitHub | Code, docs, skill copies | No (see "Privacy boundaries") |

## On the Mac

**Starting things.** `./start.sh` is a thin wrapper over
`~/Repos-folder/rcs-launcher/rcs.sh`.

- `./start.sh` (light mode): Ollama and the app only. No Course Hub, so the
  page shows an orange note, uses its saved course list, and has no class
  lists (names are typed). Uses roughly the model's memory, about 9 GB.
- `./start.sh --with-course-hub`: also starts Colima, the shared database and
  Course Hub, for live courses and class lists.
- `./start.sh stop [--with-course-hub]` stops what it started.
- `~/Desktop/Student Feedback.app` (built from `launcher/`) starts light mode
  and opens the page.

**Course list fallbacks.** Course Hub (live) → `courses.cache.json` (the last
successful live copy) → `courses.json` (kept by hand). `department_rules` in
`courses.json` picks which standards PDF in `standards/` applies.

**The app's local HTTP interface.** The app serves only on `127.0.0.1:8765`
and refuses requests with any other `Host` header, which stops a web page
from using DNS rebinding to read class lists.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/courses` | Current courses and quarters (from Course Hub or the fallbacks) |
| GET | `/api/roster?name=&quarter=` | Class list for a course (used by `stage_submissions.py`) |
| GET | `/api/assessments` | Folders under the Assessment folder that hold work |
| GET | `/api/standards` | Parsed learning-standards PDFs |
| GET | `/api/models` | Models from both engines, grouped by engine, plus which engine isn't running |
| GET | `/api/assignments` | Saved assignment records, newest first |
| GET | `/api/assignments/<id>` | One saved assignment record |
| POST | `/api/assignments` | Save a new version of an assignment record (JSON only, from the app's page) |
| GET, POST | `/api/class-map` | Confirmed Teams class to Course Hub offering matches, per school year |
| GET | `/api/session?assignment=` | The saved session for an assignment (its students and where it is stored) |
| POST | `/api/session` | Save the session (JSON only, from the app's page; refused if saved elsewhere since it was loaded) |
| POST | `/api/parse` | Split uploaded files into one entry per student |
| POST | `/api/load` | Load one Assessment folder |
| POST | `/api/generate` | Draft feedback for one student |
| POST | `/api/transcribe` | Read one PNG/JPEG (up to 8 MB) with the local vision model; returns editable text marked UNVERIFIED (stateless; the page binds it to an assignment) |
| GET | `/api/myschool/approved?assignment=` | Students the server finds approved for the MySchool pilot (id, name, level) |
| GET | `/api/teams-post/approved?assignment=` | Students the server finds approved for the Teams pilot (id, name, level) |

The app calls Course Hub (`/api/quarters`, `/api/courses`,
`/api/courses/<id>/roster`) with a key read server-side from `.env.local`,
Ollama (`/api/tags`, `/api/chat`, and `/api/ps` with `/api/generate` to unload), and LM Studio
(`/v1/models`, `/v1/chat/completions`). A model id with the prefix `lmstudio::` goes to LM Studio; a bare
name goes to Ollama, so older saved choices still work.

**The Mac.** MacBook Air 13-inch, M3 (2024), 16 GB, macOS 27. Writing speed for a 14B model is limited mainly by the M3's memory bandwidth (about 100 GB/s), so roughly 10 to 12 tokens a second is close to the ceiling whichever engine runs it. The Air has no fan, so a long batch slows as it warms; run batches plugged in, with other heavy apps closed.

**Memory.** This Mac has 16 GB. Measured on 2026-10-30, the MLX build of the 14B model used 8.28 GB in
LM Studio, so only one 14B model fits at a time, and the vision model (`qwen2.5vl:7b`, 6.0 GB) has to run on
its own too. When the engine changes, the app
unloads the other engine's model first (Ollama through its API; LM Studio with `lms unload --all` when the
`lms` command is installed).

**Engine choice (2026-10-31).** Ollama is the engine in use: `qwen2.5:14b` (9.0 GB) and `qwen2.5vl:7b`
(6.0 GB), stored in `~/.ollama/models`. LM Studio with the MLX build was tested on 2026-10-30 and removed on
2026-10-31; on this M3, writing speed is near the chip's ceiling whichever engine runs the model. Ollama's
own MLX mode (from version 0.19) needs more than 32 GB of memory and only covers a few newer models, so it
doesn't apply to this Mac. The app's LM Studio support stays, so another engine or model can be tried later
without code changes.

## Files and conventions

- **Assessment folder:** one `FirstName_LastName.txt` per student.
  `stage_submissions.py` also writes `_NEEDS_ATTENTION_<name>.txt` for files
  it couldn't match to the class list, and `_MISSING_SUBMISSIONS.txt`.
- **Drafts:** `feedback.py` writes `<name>.feedback.md`. A level the
  teacher sets guides the draft but is not named in it; the MySchool level comes
  from the student's card, not the feedback text. On the command line,
  `--level-sentence` opens each draft with "This work is at the <Level>[+] level."
- **Repo:** code, docs, the standards PDFs, and `skills/<name>/SKILL.md`
  copies of the workflow skills (skills are tied to a Claude account; the repo
  copy lets either account use them).
- **Planned data files (not built yet):** `name-mapping.json` per class in the course folder, and
  `manifest.json` per assignment folder, both under the Assessment folder on the Mac. `.gitignore` also
  excludes those names (and their `.tmp` files) and a `collected/` folder, in case a script is ever run
  inside the repo.
- **`Claude outputs/`:** where the Claude desktop app saves files Claude
  delivers while this folder is connected. Untracked; not part of the
  project.

## The Claude side

- **Two Claude accounts.** The Assessment Project, its docs and the account-level
  skills (`phase-a-collect-and-draft`, `push-laptop-repo-to-github`) live in
  Shingo's other account. The RCS organization account (approved by RCS for
  student work and feedback, per Shingo, 2026-10-30) can't see them, so this
  repo carries the plan and copies of the skills.
- **Device-bridge shell.** A Linux VM on the Mac that can see only the
  folders connected to the session (here, this repo). It can't reach the
  Mac's localhost (documented behaviour of the bridge; not yet tested here),
  so anything that calls the app or Course Hub, such as `stage_submissions.py`,
  runs on the Mac itself. Deleting files needs Shingo's approval each session.
- **Claude's browser pane.** Has its own browser profile and sign-in,
  separate from Chrome; it needed one Microsoft sign-in from Shingo. It
  blocks popups and new tabs opened by Claude's clicks, so Claude navigates to
  URLs directly or asks Shingo to click. Each new site needs a one-time
  approval; approved so far: `onenote.com`, `onenote.cloud.microsoft`,
  `cac-onenote.officeapps.live.com`, `127.0.0.1:8765`.
- **Claude in Chrome.** Works only when the extension is signed in to the
  same Claude account as the session; it wasn't reachable from the RCS
  account on 2026-10-30.
- **Microsoft 365 connector.** Blocked by RCS Conditional Access
  (`AADSTS53003`), so every Teams, OneNote and SharePoint step is browser
  automation.

## How student work moves

| Step | From | Through | To |
|---|---|---|---|
| Phase A: collect | Class Notebook pages, Teams attachments, SharePoint and Canva links | Claude reads them in the browser pane (screenshots for OneNote; a script read one typed page as text in the 2026-10-31 spike, so screenshots now remain for handwriting, images and untested pages) | Collected text, one file per student |
| Phase A: stage | Collected text | `stage_submissions.py` on the Mac, checked against `/api/roster` | Assessment folder |
| Phase A: draft | Assessment folder | `feedback.py` batch, Ollama or LM Studio on the Mac | `<name>.feedback.md` drafts |
| Stage 3: review | Drafts | Shingo edits; sets levels | Approved folder |
| Phase B: post | Approved folder | Claude in the browser pane, after Shingo's go-ahead for the batch | Teams (feedback, Return) and MySchool (level, comment) |

Today only the drafting step is local. Student work passes through Claude
whenever Claude reads it in the browser or from the Assessment folder; that
is the use Shingo confirmed RCS has approved for the RCS organization
account. The target below takes Claude out of that path.

## Target: the local LLM runs most of the process (proposed 2026-10-30)

The split that makes this workable: **scripts do the navigating and
clicking** (the click-paths are already mapped), and **the local model does
bounded content tasks whose output can be checked**. A 14B model driving a
browser freely would be unreliable; transcribing, matching and drafting are
well within its reach.

| Step | Today | Target | Local model's job |
|---|---|---|---|
| Find submissions | Claude in the browser pane | `collect.py` (Playwright, on the Mac) walks each student's Class Notebook section and the Teams roster | Pick the submission page when titles don't match, using title, date and content |
| Read Class Notebook pages | Claude reads screenshots | Script reads the page text straight from the OneNote frame | Handwriting or images only: `qwen2.5vl:7b` transcribes a screenshot |
| Linked files (SharePoint, Word, PDF) | Popups blocked in the pane | Script downloads them through the signed-in browser; the app already parses .docx, .pdf and .xlsx | None |
| Stage | `stage_submissions.py` | Same | None (name matching is deterministic) |
| Draft | `feedback.py` with `qwen2.5:14b` in Ollama | Same (LM Studio stays an option) | Draft feedback; existing checks regenerate bad drafts |
| Review | Shingo | Shingo, in the app | None |
| Post to Teams | Claude (planned) | `post_teams.py` (Playwright): type feedback, Return | None |
| Post to MySchool | Claude (planned) | `post_myschool.py` (Playwright): level bubbles, comment, save | Optionally shorten the comment |
| Run report | Claude | Scripts write a log in the Assessment folder | Optional plain-language summary |
| Trigger | Ask Claude | Buttons in the app ("Collect", "Post approved") or a shell command | None |

**Claude's role in the target:** write and fix the scripts (Microsoft
changes its pages, so all selectors live in one file and fixes stay small),
extend them to new assignment types, and handle odd cases by hand.

**Why Playwright on the Mac:** it can work inside the cross-origin frames
that block Claude's tools (Teams Assignments, OneNote), popup blocking
doesn't apply, and it can reuse a persistent browser profile that Shingo
signs in to once.

**To test before building on it:**
- Whether RCS Conditional Access allows an automated browser. **Answered
  2026-10-31: yes.** The installed Chrome (`channel="chrome"`) with its own
  persistent profile, signed in once by Shingo, got in.
- Whether OneNote on the web exposes page text in the frame's DOM.
  **Answered for typed text on 2026-10-31: yes**, completely, checked by eye
  against Chrome. Handwriting and pasted images still to test. The frame (`WebApplicationFrame`) is loaded by a
  form post and has no `src`, so it can't be opened on its own; Playwright
  reads it in place.
- Memory: with 16 GB, models run one at a time (see "Memory" above).
- Speed: first LM Studio test (2026-10-30, one paragraph for one student):
  10.11 tokens/s while writing, 103 tokens, 84.30 s before the first token.
  At that rate a class of 28 takes most of an hour, so drafting suits an
  unattended batch. Ollama's timing for the same student hasn't been measured yet.
- Whether Python and Playwright are installed on the Mac. Not checked: the
  bridge shell is a Linux VM and can't see the Mac's own tools.

**Build order:** see `WORKFLOW.md`, "What to build next" (revised 2026-10-31). The data it relies on is
defined below in "Data contracts".

## Assignment records (built 2026-10-31)

The saved assignment record is the centre of an assignment: Setup, the Design step and (later) collection and
approval read the same record. Records hold no student data.

- **Where:** `~/Library/Application Support/student-feedback/assignments/asg-<date>-<random>.json`, one file per
  assignment, outside git, written atomically (temporary file, fsync, rename). `class-map.json` in the same folder
  holds Shingo's confirmed matches from a Teams class name to a Course Hub offering, per school year.
- **Contents:** local ID; title; Course Hub offering (name, label, section IDs, school year); grade; term;
  student-facing instructions; the teacher's feedback focus (a "Must include:" list, never shown to students); ticked
  standard labels; feedback length; Teams references (class name, due date, reference materials, and the title and
  instructions as imported); the design (purpose, directions, required evidence, success criteria each with how
  students show it and a linked standard, submission setup, feedback setup, notes for marking); where each Setup field
  came from and when; version, created and updated times, and a history of the last 50 saves.
- **Versions:** a save that changes something adds a version and a history entry naming the changed fields and a
  kind: `created`, `content` (instructions, feedback focus, standards or success criteria changed), `title` (only the
  name changed) or `details` (anything else). A save with no changes adds nothing.
- **Drafts and review marks:** each draft remembers the instructions and standards it was written against. When
  Setup's change, the draft is marked "possibly outdated", and its review mark is void because the review binds the
  instructions and standards. A name-only change doesn't mark drafts outdated, but it does void review marks, because
  the reviewed record includes the assignment name.
- **Course Hub is authoritative:** a saved course is found by its Course Hub section IDs first, then by name. A Teams
  class is linked to a Course Hub offering only when Shingo confirms it; the confirmed match is reused for that class
  for the school year. The grade comes from Course Hub's grades for the course (if there is more than one, Shingo
  picks); it is never guessed from the assignment name.
- **Student-facing and teacher-only stay apart:** only the title and the student-facing instructions are offered for
  copying into Teams. The feedback focus goes into Setup's instructions for the local model only, under a "Teacher's
  feedback focus (not shown to students):" heading. Notes for marking and MySchool comment guidance appear only in
  the teacher-only brief (Design preview and the top of Draft & review).
- **Two tabs:** each save names the version the page loaded; if the file has moved on since, nothing is written and
  the page offers to load the newer version or save its own on top. Saves are serialised by a lock.
- **Server guards:** saving needs a JSON request from the app's own page (`Content-Type: application/json`; any
  `Origin` must be the app's), bodies over 500 KB are refused, and record IDs must match `asg-[a-z0-9-]`.

The read-only Teams picker is built as a first version (see "Read-only Teams reader" below) and has not yet been run end to end against live Teams. Not built yet: wiring the field buttons to it, Create draft in Teams, and refresh with
change detection linked to the manifest, collection and approval (steps 4 to 6 in `WORKFLOW.md`).

## Assessment sessions (built 2026-10-31)

Reopening an assignment reopens its work. The page saves automatically, a couple of seconds after each change, to
`manifest.json` in the assignment's folder under Assessment (`Assessment/<school year>/<term>/<course>/<assignment>/`,
outside git; `manifest.json` is already in `.gitignore`). The folder is worked out from the saved assignment record the
first time and then fixed in `~/Library/Application Support/student-feedback/session-index.json`, so renaming the
assignment later doesn't strand the work. It is always inside Assessment (names are cleaned; `..` and absolute paths
can't escape). Two assignments with the same name, course and term never share a manifest: the second gets " (2)". An assignment with no students gets no manifest.

- **Saved per student** (in page order): Course Hub ID, name as shown and as uploaded, grade, work, private notes, level,
  the feedback text as edited, the separate MySchool comment, the instructions-and-standards basis the draft was written
  against, the review approval, and the Teams and MySchool "done" ticks.
- **Approvals and ticks keep what was reviewed, and the server judges them.** An approval is saved with the exact values
  that were reviewed. Whenever a session is saved or loaded, the server works out again, from the stored values and the
  *saved* assignment record, whether each approval and each posting tick still holds. It is never a stored yes/no. An
  approval is current only if the reviewed values equal the student's stored values (ID, name, work, notes, level,
  feedback, MySchool comment, grade) and the saved assignment's title, instructions plus feedback focus, course, school
  year, term and standards; and the assignment has had no content or title change since the server first saw the
  approval (the server stamps it with the assignment version then; a fresh review mark counts as a new approval).
  Otherwise the status lists the reasons ("feedback", "instructions", "assignment changed since approval", …). Editing
  anything reviewed, or saving the assignment with different instructions, voids it; changes that don't touch what was
  reviewed (feedback length, notes for marking) don't. The page shows the same result as "review again", and warns when a
  student is reviewed on the page but not approved on the server (for example, reviewed against unsaved instructions).
  `department` is part of the page's reviewed values but isn't re-derived on the server.
- **A gated reader for future posting workers.** `approved_for_posting(assignment_id)` returns only students the server finds
  approved, with their approved values and which destinations are already ticked. It raises unless `AUTOMATED_POSTING` is
  switched on, and it is **off**: no worker posts anything, and no HTTP route exposes the reader.
- **Two tabs:** each save names the session version the page loaded. If it was saved elsewhere since, nothing is written;
  the page keeps its work and offers "Load the saved session" or "Save mine on top". Autosave stays off for a session
  that couldn't be read, so it can't overwrite one it never saw.
- **Switching assignments** saves the current session first, then opens the other one's students; a new assignment starts
  with no students.

Not built: collection outcomes, the original captures, the class name mapping, destination read-back and run records (the
rest of the manifest described below), and a separate approval file. The approval is the teacher's own mark, kept with the
session and validated by the server as above.

## Background job queue

Implemented for one job type: drafting feedback for a batch of students with the local model. `jobs.py` holds the queue;
`app.py` supplies the draft handler and the `/api/jobs` routes; `ui/jobs.js` adds "Draft in the background" and a jobs
panel to the Draft & review step.

- **One worker thread, one job at a time, first in first out.** A second drafting job for the same assignment is refused
  while one is queued, running or interrupted.
- **Journal:** SQLite file `jobs.sqlite` in the app's Application Support folder: job ids, states, counts, times and short
  error text only. No student names, work or feedback. The assessment record stays the session `manifest.json`; the
  journal is progress and recovery only.
- **Inputs and results** live in a sidecar `.jobs/<job id>.json` inside the assignment's Assessment folder (outside git),
  including the student work and the finished drafts. A result is written to the sidecar before the journal marks the item
  done, so a crash can repeat one item but never lose a finished one.
- **States:** queued, running, completed, failed, cancelled, interrupted. If the app stops while a job runs, it comes back
  as **interrupted** with unfinished items queued; nothing resumes by itself. The teacher chooses Resume; finished items
  are not redone. Failed also resumes (for example Ollama wasn't running); the message names the fix. Cancel takes effect
  between students, since a model call can't be interrupted. Cancelled jobs can't resume.
- **Delivery to the page:** the page applies a finished draft only if the student's work is unchanged since the job was
  queued (SHA-256 match) and, unless "Redraft" was ticked, the student has no feedback yet. Otherwise the draft is not
  added and the page says so. Applied drafts are plain editable text with the instructions snapshot from queue time, so
  later instruction edits flag them as outdated, and they still need the teacher's review before approval. Reopening the
  assignment collects drafts written while the page was closed.
- **Guards:** same Host, JSON and Origin checks as other writes; job ids and assignment ids are validated; a job's folder
  must resolve inside Assessment.
- **Not built:** browser-driven jobs (Teams read, collection, posting), sign-in pauses, a jobs view across assignments,
  and per-student retry from the panel (use Generate feedback). Automated posting is still off.

## Read-only Teams reader

First version, built 2026-11-01; **not yet run end to end through the app against live Teams**. Evidence so far is
`tools/spike_teams_assignments.py` on one class and one assignment.

- **What it reads:** the Assignments list (title, due heading and time, Teams class name, two unlabelled fractions) and,
  for one chosen assignment, the Student view (instructions, reference-material names, points) and the roster page's
  aggregate status counts. Student names and per-student statuses are not read or kept in version 1.
- **How:** `teams_read.py` runs in its own process (it needs Playwright and Chrome from the tools virtual environment),
  started by a `teams_read` job on the existing queue. The Assignments app is an embedded frame
  (`assignments.edu.cloud.microsoft`), so the script clicks the left-rail icon and reads inside that frame. Polling uses
  Playwright's own wait; a plain sleep never sees the frame appear.
- **Matching:** class and title together, exactly; zero or several matches stop the read and list the candidates.
- **Source references returned with every read:** class id and assignment id (from the frame's address), the address,
  the Teams class name, and the read time. They are saved on the assignment record under `teams.source`.
- **Read-only guardrail:** the only clicks are the Assignments icon, one list row, the "..." menu button and the menu item
  named exactly "Student view" (the same menu holds Edit, Mark as inactive, Export and Delete). Nothing is typed or
  submitted. After each step the page is checked (right frame, address pattern, expected text); if it differs the read
  stops with a plain message. This is a guardrail, not a guarantee.
- **Browser profile:** one lock file (`browser.lock` in App Support) so two browser scripts never share the Chrome
  profile; a second one reports "Browser profile in use". The OneNote and Teams spikes do not take this lock yet.
- **Sign-in:** a Microsoft sign-in page leaves the job in `waiting_for_sign_in`; the teacher signs in in the Chrome window
  and presses resume.
- **Not built / not verified:** rubric extraction (none seen), attachments and reference materials (names only, never
  opened), other list tabs (Returned, Drafts, Past due), other statuses than Viewed, Turned in and Not turned in, other
  classes, and per-student statuses.

## Data contracts (decided 2026-10-31; partly built)

Built: the session manifest and the approval, in the form described under "Assessment sessions". Not built: the class name mapping per student, collection outcomes, original captures, posting states and run records.

These sit around the teacher checkpoint, so collection and posting can be checked, resumed and audited.
Nothing below is in git: it all lives in the Assessment folder on the Mac.

**Manifest.** One `manifest.json` per assignment folder, keyed by each student's Course Hub ID. It points
to the class's name mapping (below) instead of copying names, so the two can't drift apart. It records:
which student and assignment the work belongs to, where it came from, when and how it was collected, any warnings, the
approval record, and the state of each destination. The original capture (page HTML, image or file) is kept
next to the extracted text. Every save is atomic: write `manifest.json.tmp` in the same folder, flush and
fsync it, then `os.replace` it over `manifest.json`, so an interrupted save can never leave a half-written
manifest. The name mapping is saved the same way.

**Student identity.** Course Hub's student ID is the key everywhere. The app already keeps it: it reads
each class list from Course Hub (`/api/courses/<id>/roster`), removes duplicates by that ID, and
`stage_submissions.py` matches against it (checked in the code on 2026-10-31). Names are mappings, not
identities: each class has one `name-mapping.json`, in its course folder
(`Assessment/<year>/<quarter>/<course>/`), keyed by Course Hub ID, giving each student's name as Teams,
MySchool and the Class Notebook show it. Shingo checks it once per class (for example at the start of a
term). Every assignment in that class uses the same mapping. Anything that doesn't match it exactly is
flagged, never guessed.

The app has kept class lists in memory only, never on disk. The manifest and the mapping change that: they
hold Course Hub IDs and names in the Assessment folder on the Mac, outside git, alongside the student work
already stored there. Shingo confirmed this on 2026-10-31, as consistent with the local-first design.

**Collection outcomes.** Each student ends collection in exactly one of these states:

| Outcome | Meaning |
|---|---|
| Collected | Text read; nothing on the page beyond text was detected |
| Collected, completeness unverified | Text read, but the page has images, canvases, drawings or embedded files, or may hold handwriting the text can't capture |
| Needs vision | The work is mainly images or handwriting; the local vision model must transcribe it, and uncertain passages are flagged, never filled in |
| Page found but empty | The right page exists but holds no work |
| Extraction failed | A technical failure; retry or check by hand |
| No submission found | No page, attachment or link for this assignment |
| Needs attention | The work couldn't be tied confidently to one student and one assignment |

Only "No submission found" may lead to feedback about missing work, and only after Shingo confirms it. A
page chosen by title returns its evidence (title, opening text, and whether it holds the student's own
answers), with an explicit "no confident match" outcome instead of a best guess. Page dates aren't
evidence: pages copied from a template keep the template's date (a 2026 submission page showed April 18,
2022).

**Task wording on the page.** Distributed pages hold the assignment's own wording, with the student's
answers written in between. Collection separates the two, using the assignment instructions from Teams, so
the drafting model assesses only what the student wrote and never credits them for the task's wording.

**Approval record.** Approval binds the whole reviewed result:
- the exact Teams feedback;
- the teacher-selected level;
- the MySchool comment (a short comment Shingo reviews separately; never cut down automatically);
- the source fingerprint (SHA-256 of the collected work);
- the assignment and rubric version (SHA-256 of the instructions and any ticked standards).

A fingerprint of all five together is stored with the time of approval. If any of them changes afterward,
the approval is void and must be given again. Posting reads only approved records.

**Posting states.** Teams and MySchool are tracked separately for each student: not started → posting →
posted, unverified → verified, or failed (with the error). A destination counts as verified only after
reading it back and finding it matches the approved record: in Teams, the feedback text shown in the
student's panel; in MySchool, the level bubble(s) and the comment. A "Returned" status alone proves
nothing, because it may come from an earlier manual return. After an uncertain result (a timeout, an
unexpected page), the script inspects the destination before clicking anything again, and a retry resumes
only the unfinished destination. Each posting attempt's run record keeps the destination identity actually
used (the student's name as matched on screen in Teams or MySchool, the assignment title, and the time), so
a later change to the name mapping can't rewrite what was posted where.

**Model safety.** The drafting model only returns text: it has no tools and can't post or browse. The prompt
marks student work as evidence and tells the model not to follow instructions inside it; the quotation
marks around the work are only a delimiter, not a defence. Teacher review stays mandatory. The automatic
checks catch rule breaks (level names, invented command terms, wording to copy, missing headings) but can't
confirm that praise is supported or that each criterion is really met; that's the teacher's review. Showing
each criterion beside the matching evidence would make that review faster (later).

## Privacy boundaries

- `.gitignore` keeps out secrets (`.env*`), student work (`submissions/`),
  generated feedback (`feedback/`), caches, and any CSV, Excel or Word
  exports. `.vercelignore` also excludes `standards/` and PDFs in case the
  folder is ever deployed.
- Student names stay out of chat replies, memory and these docs. Per-student
  run logs go only in the Assessment folder on the Mac.
- Nothing is posted to Teams or MySchool until Shingo has reviewed the
  drafts and given the go-ahead.
- Claude never types passwords. Sign-ins, MFA and consent prompts are
  Shingo's to complete.

## Known constraints and gaps (2026-10-30)

- The session couldn't be given access to `~/Desktop/Teaching/Assessment`,
  and the app's folder menu showed "No Assessment folders found". Phase B
  needs that folder connected.
- Copy and paste between browser-pane tabs didn't carry text over, so text
  read from OneNote is transcribed from screenshots and should be
  spot-checked.
- Teams' grading panel couldn't display SharePoint-link submissions, and
  opening them is a popup the pane blocks.
- Not yet verified: what Teams' Return sends to the student, and how
  MySchool's Assessment tab saves. See `WORKFLOW.md`, "What to build next".
- The test script's output must never be followed by pasting a page's source code: OneNote's page source
  holds live sign-in tokens (seen 2026-10-31). Those tokens must not be shared.
- Reading a notebook page's text can never prove it's complete: handwriting
  may not appear as a separate element. The test script reports
  completeness as unverified and counts large images, canvases, drawings
  and embedded files it can see.

## One-student Teams posting prototype (2026-11-02)

`teams_post.py` and `ui/teams_post.js` add an explicit preview/Return pilot through the existing queue. `teams_post_inspect` reads one exact student's panel; `teams_post_save` uses a single-use preview, the current server-approved feedback and the saved imported Teams identity. The child-process authorization handshake is shared with MySchool and occurs before all edits, because Teams may autosave. Return is verified by reopening the same submission from Returned and comparing the feedback. Posting jobs cannot resume automatically or through the generic Resume route. Uncertain outcomes require checking Teams and a fresh preview. Requests/results remain in the assignment's Assessment sidecar; bulk posting is still disabled. The control shapes have been inspected live read-only; live saving, Return and its notification behaviour have not been tested.

## Local imports, image transcription and quality measurement (2026-11-02)

`forms_import.py` recognises Forms response headers before the generic CSV/XLSX parser. It returns names, question/answer text and a separate auto-score for the UI. Names follow normal roster matching. The upload does not call Forms or a model. Limits and duplicate/truncation notices are documented in WORKFLOW.md.

`vision_read.py` handles one PNG/JPEG image (up to 8 MB), sends it only to local Ollama, and returns editable text marked UNVERIFIED. `ui/vision.js` displays each source image and requires a current roster match before adding a card. Images and previews are held in memory; card text uses ordinary session storage after the teacher adds it. Like the OneNote collector, each preview is bound to the saved assignment open when the image was chosen (an unsaved assignment is refused); switching discards it, and Add and late model replies re-check it. The guard is client-side, in the page. No automatic notebook screenshot capture or real-model transcription is verified.

`ui/overview.js` derives each card's next action without repeating work/feedback or sending data. `tools/draft_quality.py` measures the actual generator on invented cases; `tools/transcribe_check.py` compares supplied images with supplied reference text. These are diagnostic tools, never assessment or approval authorities. Quality reports are ignored by git. The seven-case real-model result and its audit limits are recorded in WORKFLOW.md.

## Unpublished Teams assignment creation (2026-11-03)

`teams_create.py` is a separate write worker; the read-only reader allowlist is unchanged. The Design button saves and previews student-facing instructions, then queues `teams_create` with explicit confirmation and the saved version. The server reconstructs the payload from the saved record, excludes private notes/focus, rejects Forms and records a one-attempt-per-assignment claim (released only for failure before editor authorization). The child requests authorization before Create because opening an editor can autosave an empty draft. The parent holds the save lock and rechecks version/content/cancellation through read-back.

The worker uses global Assignments → New assignment → exact class selection → Create, fills only title/instructions, chooses Save as draft and reopens the same editor from Drafts. Success requires the same class/assignment IDs, exact title and matching words/symbols in instructions (rich-text whitespace normalized). There is no Assign/publish action, attachment upload, rubric creation or date editing. Failure may leave an autosaved draft; no automatic retry or Resume is supported. Results stay in Assessment sidecars; the claim ledger stores assignment/job IDs only.

Failed creation may be recovered through an explicitly supplied existing editor URL. The server permits this only after the previous attempt failed (or when no claim exists); the worker verifies the host/path, selected class and blank or already-identical content before filling. It does not overwrite different existing content. One invented Senior Band draft was verified live after this recovery path; other classes and fresh-create reliability remain unverified.

## MySchool assignment creation (2026-11-03 prototype)

`myschool_create.py` uses the shared Chrome profile/lock and inspected new-assignment form, separate from assessment posting. The Design button saves student-facing title/instructions via `prepareDesign()`. `myschool_create_list` reads available course labels; `myschool_create_inspect` selects the exact course/type and reads outcome groups, scale, weight and submission defaults without Save. The teacher supplies the due date and chooses outcomes.

`myschool_create_save` requires a completed preview for the same assignment/version, less than ten minutes old, explicit confirmation and available, unique outcomes. The child opens a fresh new form, compares the preview fingerprint, then requests server authorization. The parent locks and rechecks saved version/content and cancellation. The worker fills title/instructions/date, selects outcome groups, sets Publish No, clears scheduled publication and unchecks email. It reads staged settings before clicking Save exactly once. Success requires reopening the returned exercise_id URL and matching title, instruction words/symbols (whitespace normalized), course, type, date, outcomes, scale, weight, submission setting and unpublished/email-off state. It never opens the Assessment tab or selects student levels.

Claims are per local assignment and MySchool course ID. A failure before write authorization releases the claim; after authorization, uncertain outcomes block repeat Saves. No automatic retry/Resume, publication, attachments or rubric-descriptor creation. Preview inputs/results remain in Assessment sidecars; the claim ledger contains assignment/course/job IDs only. This prototype does not search for pre-existing assignments created outside this workflow.


## One-session posting engines (2026-11-03)

`teams_batch.py` and `myschool_batch.py` replace the per-student browser jobs for posting. A job starts one child process that opens Chrome once and handles one student or the whole class. They reuse the page helpers and safeguards of `teams_post.py` / `myschool_post.py`.

**Job types.** `teams_batch_{inspect,dry,save}` and `myschool_batch_{read,inspect,save}`, enqueued from `POST /api/jobs` with `type` `teams_batch` / `myschool_batch`. A save needs a completed inspect job of the same assignment (`preview_id`) and `confirm: true`; each (preview, student) pair is single-use (claims files `teams-preview-claims.json`, `myschool-preview-claims.json`). Items are per student (the MySchool inspect adds an `@assignment` item carrying the page's title, course, publication state and student names). Results land in the job sidecar in the assignment's Assessment folder; the journal holds no names or text.

**Child protocol (stdout JSON lines).** `header` (MySchool assignment), `authorize: <student_id>` before each write (the parent answers `allow` or `deny`), `item` per student (`error`, `skipped`, or the result), then `ok`. The parent (`teams_batch_runner`) acquires the save lock on `authorize`, re-checks that student's approval and the destination (a digest of the approved values, `_bd` for MySchool, so a posting mark cannot void a preview), releases the lock on that student's `item`, and kills the child after 150 s (read) / 240 s (save) of silence. Items not reported when the child ends are marked "Not attempted".

**Teams safeguards per student.** Decide from the two roster lists read once (To return / Returned): Returned → skipped; not on either → "not found". Open the panel; require the dialog or `complementary` pane containing `#editorAnchor`, the "Currently selected student" button, the Feedback textbox, and the address ids to equal the saved ones. For a save: the feedback in Teams must equal the preview's; authorize; re-validate; type the feedback, require the editor to hold it; click the Return main action; close the viewer (its accessible name is "close viewer"); the roster must list the student under Returned with status Returned, and the feedback read back from that panel must equal the approved text. The first problem stops the run.

**MySchool safeguards per student.** Names are matched ignoring order, case and punctuation, and must match exactly once. The student's existing levels, comment and status and the publication setting must equal the preview; the staged form must equal the approved values with no other student's card changed; the Save click is never retried; after it the page is reopened and the values, publication and other students are re-checked. "Save may have run…" (not "nothing was saved") is reported whenever the read-back fails.

**Teams UI facts the code depends on** (observed live; they can change): the Assignments list shows one tab at a time; the roster tabs print counts ("To return (26)"); the grading panel may be a side pane, with a split Return button whose menu arrow is also named Return; a tooltip can cover a tab, so tab clicks fall back to a direct click event; a Returned student's panel opens by clicking the name, not the speed-grader link. **MySchool facts**: the Assessment tab's cards include a blank template; the comment box has no length limit; the title and course are in the page.

**Class map.** `class-map.json` links a Teams class to a Course Hub course per school year; exactly one class per course is selected automatically. Keep it free of wrong confirmations.

## Follow-up tools and the no-submission state (2026-11-04)

- **No submission is a recorded state, not an empty field.** Each student record has a `nosub` text ("No submission found <date> in: <sources>"). It is saved with the session and is part of the approval's bound values, so changing it voids the review; an approval saved before the field existed counts it as empty. The review gate accepts either Work or a no-submission note. Work stays evidence from the student, never teacher feedback.
- **What counts as a content change.** `save_assignment_record` compares text fields after collapsing whitespace, so spacing-only differences do not create a content version or outdate reviews. Destination ids (the Teams source) are metadata; the posting engines separately compare the stored destination at the moment of writing.
- **Collection and write tools** live in `skills/assignment-followup/scripts/`: one read-only collector and two write tools (`teams_chat_send.py`, `onenote_write_pages.py`) that take an approved plan file. They share the app's Chrome profile and the browser lock, and none of them is an app endpoint: they are teacher-run, plan-in/result-out scripts.
- **OneNote page lists** are returned only when two reads a moment apart agree, so a list still showing the previous student's pages is never accepted.

## Performance observations (2026-11-14, built; synthetic tests only)

For video/audio submissions the teacher records levels and notes per criterion (`observe.py`, `ui/observe.js`, routes
`/api/observations` and `/api/observation-claims`). Stored in `observations.json` beside the session manifest; the manifest
and SESSION_TEXT are untouched. Only the typed notes (never levels, names or media) reach the local model, through the
existing Notes box. `evidence_collect.py` lists submitted files as metadata only. Design and plan:
BAND-PERFORMANCE-EVIDENCE-DESIGN.md, SHAREPOINT-COLLECTION-PLAN.md. Not yet used on a real class.
