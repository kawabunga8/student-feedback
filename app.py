#!/usr/bin/env python3
"""Local web UI for feedback.py. Run:  python3 app.py
Opens http://127.0.0.1:8765 - served only on this laptop, talks only to a local model (Ollama or LM Studio)."""
import base64
import csv
import difflib
import worksheet as ws_text
import html
import io
import json
import re
import secrets
import subprocess
import tempfile
import zipfile
import threading
from pathlib import Path
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import feedback as fb
import level_suggest
import class_patterns as cpat
import team_draft
from stage_submissions import base_course_name
import hashlib
import sys
import myschool_post
import myschool_create
import teams_post
import teams_create
import forms_create
import forms_setup
import vision_read    # handwriting / pictures: a local vision model reads one image, text only
import forms_import    # Microsoft Forms response exports (read-only, local file)
import csv_submissions  # Forms / SharePoint exports saved in an assignment's csv/ folder (read-only)
import contextlib
import onenote_class
import onenote_read    # one typed OneNote page; the browser part is started in its own process
import teams_read      # parsers and validators only; the browser part is started in its own process
import jobs
import observe        # teacher observations for performance evidence (video/audio): notes only, no media
import evidence_runner  # background 'Load evidence list from SharePoint' (metadata only)
import sharepoint_listing

HOST, PORT = "127.0.0.1", 8765
STANDARDS_DIR = Path(__file__).parent / "standards"  # drop learning-standards PDFs here
_cache = {}
_std_lock = threading.Lock()


NAME_LINE = re.compile(r"^\s*(?:student(?:\s+name)?|name)\s*[:\-\u2013]\s*(.+?)\s*$", re.I | re.M)
ID_LINE = re.compile(r"^\s*([A-Za-z]{1,2}\d{2,4})\b(?![.)])", re.M)  # e.g. "R002 ..." student codes, not "Q10." / "Q10)"
RULE_LINE = re.compile(r"^\s*(?:-{3,}|={3,}|_{3,})\s*$", re.M)


def _split_text(text, stem):
    """One document -> [(name, work)]. Splits on 'Name: X' lines, else on --- rules, else one student."""
    marks = list(NAME_LINE.finditer(text))
    if len(marks) >= 2:
        out = []
        for i, m in enumerate(marks):
            end = marks[i + 1].start() if i + 1 < len(marks) else len(text)
            out.append((m.group(1), text[m.end():end].strip()))
        return [(n, w) for n, w in out if w]
    ids = list(ID_LINE.finditer(text))
    lead = [l for l in text[:ids[0].start()].splitlines() if l.strip()] if ids else []
    if len(ids) >= 2 and len(lead) <= 1:  # more than a title line before the first code: numbered questions, not codes
        out = []
        for i, m in enumerate(ids):
            end = ids[i + 1].start() if i + 1 < len(ids) else len(text)
            out.append((m.group(1), text[m.end():end].strip()))
        return [(n, w) for n, w in out if w]
    blocks = [b.strip() for b in RULE_LINE.split(text) if b.strip()]
    if len(blocks) >= 2:
        return [(f"{stem} {i}", b) for i, b in enumerate(blocks, 1)]
    return [(stem, text.strip())] if text.strip() else []


def read_xlsx(raw):
    """Minimal .xlsx reader (stdlib only): {sheet name: [[cell text, ...], ...]}. Values only, no formulas."""
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          "pr": "http://schemas.openxmlformats.org/package/2006/relationships"}
    z = zipfile.ZipFile(io.BytesIO(raw))
    shared = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            shared.append("".join(t.text or "" for t in si.iter("{%s}t" % ns["m"])))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).findall("pr:Relationship", ns)}
    def col(ref):
        n = 0
        for ch in re.match(r"[A-Z]+", ref).group():
            n = n * 26 + ord(ch) - 64
        return n - 1
    out = {}
    for sh in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", ns):
        target = rels[sh.get("{%s}id" % ns["r"])].lstrip("/")
        root = ET.fromstring(z.read(target if target.startswith("xl/") else "xl/" + target))
        rows = []
        for row in root.iter("{%s}row" % ns["m"]):
            cells = {}
            for c in row.findall("m:c", ns):
                t, v = c.get("t"), c.find("m:v", ns)
                if t == "s" and v is not None:
                    val = shared[int(v.text)]
                elif t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % ns["m"]))
                elif v is not None:
                    val = v.text or ""
                    if t is None and re.fullmatch(r"-?\d+\.0+", val):
                        val = val.split(".")[0]
                else:
                    val = ""
                cells[col(c.get("r"))] = val.strip()
            if cells:
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
        out[sh.get("name")] = rows
    return out


def rows_to_students(rows, stem):
    """Header row + one row per student -> [(name, work)]. Name column = a header with 'name'/'student'."""
    if len(rows) < 2:
        return []
    head = rows[0]
    name_i = next((i for i, h in enumerate(head) if re.search(r"name|student", h, re.I)), 0)
    # whole-heading match only, so questions like "Who is your target market?" are kept
    skip = re.compile(r"\s*(?:e-?mail(?: address)?|timestamp|id|(?:total )?(?:score|points?|marks?)|grade(?: level)?"
                      r"|submitted(?: at| on| date)?|date submitted)\s*", re.I)
    work_i = [i for i, h in enumerate(head) if i != name_i and not skip.fullmatch(h)]
    out = []
    for n, r in enumerate(rows[1:], 1):
        r = r + [""] * (len(head) - len(r))
        parts = [(head[i], r[i].strip()) for i in work_i if r[i].strip()]
        if not parts:
            continue
        work = parts[0][1] if len(parts) == 1 else "\n\n".join(f"{h}: {v}" for h, v in parts)
        out.append((r[name_i].strip() or f"{stem} {n}", work))
    return out


def teams_export(rows):
    """Recognise a Teams 'Assignment Data' export (Full Name / Assignments / Status columns).
    Returns only what the page needs: no emails, no feedback text."""
    for hi, row in enumerate(rows):
        low = [c.strip().lower() for c in row]
        if "full name" in low and "status" in low and "assignments" in low:
            ix = {h: low.index(h) for h in ("full name", "first name", "last name", "assignments", "due date", "status", "feedback") if h in low}
            title = next((c for r in rows[:hi] for c in r if c.strip()), "")
            studs, assigns, dues = [], {}, set()
            for r in rows[hi + 1:]:
                get = lambda k: r[ix[k]].strip() if k in ix and ix[k] < len(r) else ""
                name = get("full name") or (get("first name") + " " + get("last name")).strip()
                if not name:
                    continue
                first, last = get("first name"), get("last name")
                if not (first and last):
                    parts = name.split()
                    first, last = parts[0], " ".join(parts[1:])
                studs.append({"name": name, "first": first, "last": last, "status": get("status") or "Unknown",
                              "has_feedback": bool(get("feedback"))})
                assigns[get("assignments")] = assigns.get(get("assignments"), 0) + 1
                if get("due date"):
                    dues.add(get("due date"))
            due = ""
            for d in dues:
                due = (datetime(1899, 12, 30) + timedelta(days=int(float(d)))).strftime("%Y-%m-%d") if re.fullmatch(r"\d+(\.\d+)?", d) else d
            return {"title": title, "assignment": max(assigns, key=assigns.get) if assigns else "", "due": due, "students": studs}
    return None


def parse_upload(filename, raw, mode):
    ext = Path(filename).suffix.lower()
    stem = Path(filename).stem
    if ext == ".csv":
        rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig", "replace"))))
        forms = forms_import.forms_students(rows)
        if forms is not None:
            return {"forms": forms}
        return rows_to_students(rows, stem)
    if ext == ".xlsx":
        sheets = read_xlsx(raw)
        for rows in sheets.values():
            teams = teams_export(rows)
            if teams:
                return {"teams": teams}
        first = next(iter(sheets.values()), [])
        first = [r for r in first if any(c.strip() for c in r)]
        forms = forms_import.forms_students(first)
        if forms is not None:
            return {"forms": forms}
        return rows_to_students(first, stem)
    if ext == ".docx":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read("word/document.xml").decode("utf-8", "replace")
        xml = re.sub(r"</w:p>", "\n", xml)
        text = html.unescape(re.sub(r"<[^>]+>", "", xml))
        return _split_text(text, stem) if mode != "whole" else [(stem, text.strip())]
    if ext == ".pdf":
        with tempfile.NamedTemporaryFile(suffix=".pdf") as t:
            t.write(raw)
            t.flush()
            text = subprocess.run(["pdftotext", t.name, "-"], capture_output=True, text=True).stdout
        if mode == "page":
            return [(f"{stem} p{i}", p.strip()) for i, p in enumerate(text.split("\f"), 1) if p.strip()]
        return _split_text(text, stem) if mode != "whole" else [(stem, text.strip())]
    text = raw.decode("utf-8-sig", "replace")
    return _split_text(text, stem) if mode != "whole" else [(stem, text.strip())]


# Saved assignment records and the Teams class -> Course Hub mapping. Outside this repo, next to the automation
# Chrome profile. They hold assignment details only, never student work.
APP_DATA = Path.home() / "Library" / "Application Support" / "student-feedback"
try:                                                # job journal, saved assignments and the Chrome sign-in live here: owner only
    APP_DATA.mkdir(parents=True, exist_ok=True); APP_DATA.chmod(0o700)
except OSError:
    pass
ASSIGNMENTS_DIR = APP_DATA / "assignments"
CLASS_MAP = APP_DATA / "class-map.json"
ASG_ID = re.compile(r"asg-[a-z0-9-]{6,48}")
RECORD_KEYS = ("id", "title", "course", "grade", "term", "teams", "instructions", "worksheet", "focus", "standards", "length", "design", "sources")


def _atomic_write_json(path, data):
    """Write JSON so an interrupted save can never leave a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def list_assignment_records():
    out = []
    for p in ASSIGNMENTS_DIR.glob("asg-*.json"):
        r = _read_json(p, None)
        if isinstance(r, dict) and r.get("id"):
            out.append({"id": r["id"], "title": r.get("title", ""), "course": (r.get("course") or {}).get("label", ""),
                        "version": r.get("version", 0), "updated": r.get("updated", ""), "archived": bool(r.get("archived")),
                        "teamsClass": (r.get("teams") or {}).get("className", "") if isinstance(r.get("teams"), dict) else ""})
    return sorted(out, key=lambda r: r["updated"], reverse=True)


def _errtext(e):
    """A ValueError here is a sentence written for the teacher; anything else keeps its type name for diagnosis."""
    return str(e) if isinstance(e, ValueError) else f"{type(e).__name__}: {e}"


def load_assignment_record(aid):
    if not ASG_ID.fullmatch(aid or ""):
        raise ValueError("bad assignment id")
    r = _read_json(ASSIGNMENTS_DIR / f"{aid}.json", None)
    if not isinstance(r, dict):
        raise FileNotFoundError(aid)
    return r


def _criteria_of(r):
    return [c.get("text", "") for c in ((r.get("design") or {}).get("criteria") or []) if isinstance(c, dict)]


class VersionConflict(Exception):
    """The record was saved somewhere else (another tab or window) after the page loaded it."""
    def __init__(self, current):
        super().__init__("saved elsewhere")
        self.current = current


_save_lock = threading.Lock()   # one save at a time, so two requests can't interleave a read and a write


def save_assignment_record(rec, base_version=None):
    """Save a new version of an assignment record. The history notes what changed, and whether the change can
    make existing drafts and review marks outdated (instructions, standards or success criteria).
    An update must name the version the page loaded (base_version). If the saved file has moved on since,
    nothing is written and VersionConflict carries the current record."""
    with _save_lock:
        return _save_assignment_record(rec, base_version)


def _save_assignment_record(rec, base_version):
    rec = {k: rec[k] for k in RECORD_KEYS if k in rec}
    aid = rec.get("id") or f"asg-{datetime.now().strftime('%Y%m%d')}-{secrets.token_hex(4)}"
    if not ASG_ID.fullmatch(aid):
        raise ValueError("bad assignment id")
    old = _read_json(ASSIGNMENTS_DIR / f"{aid}.json", None)
    old = old if isinstance(old, dict) else None
    if old and base_version != old.get("version"):
        raise VersionConflict(old)
    squash = lambda v: " ".join(v.split()) if isinstance(v, str) else v     # spacing and line breaks alone are not a change of wording
    same = lambda k: json.dumps(squash((old or {}).get(k)), sort_keys=True) == json.dumps(squash(rec.get(k)), sort_keys=True)
    changed = [k for k in RECORD_KEYS if k not in ("id", "sources") and not same(k)] if old else ["created"]
    if old and not changed:
        return old
    content = bool(old) and (any(k in changed for k in ("instructions", "worksheet", "focus", "standards")) or _criteria_of(old) != _criteria_of(rec))
    kind = "created" if not old else "content" if content else "title" if changed == ["title"] else "details"
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    version = (old or {}).get("version", 0) + 1
    history = ((old or {}).get("history") or [])[-49:] + [{"version": version, "at": now, "changed": changed, "kind": kind}]
    rec.update(id=aid, version=version, created=(old or {}).get("created", now), updated=now, history=history)
    if old and old.get("archived"):
        rec["archived"] = True                      # archiving is filing, not content: a save must not quietly un-archive
    _atomic_write_json(ASSIGNMENTS_DIR / f"{aid}.json", rec)
    return rec


def set_assignment_archived(aid, archived):
    """File an assignment away (or bring it back). Only hides it from the picker: nothing is deleted, and the version,
    history and updated time are left alone, so drafts and review marks are not treated as outdated."""
    if not ASG_ID.fullmatch(aid or ""):
        raise ValueError("bad assignment id")
    with _save_lock:
        r = _read_json(ASSIGNMENTS_DIR / f"{aid}.json", None)
        if not isinstance(r, dict):
            raise FileNotFoundError(aid)
        if bool(r.get("archived")) != bool(archived):
            if archived:
                r["archived"] = True
            else:
                r.pop("archived", None)
            _atomic_write_json(ASSIGNMENTS_DIR / f"{aid}.json", r)
        return {"id": aid, "archived": bool(archived)}


def save_class_mapping(p):
    """Shingo's confirmed link from a Teams class name to a Course Hub offering, per school year."""
    year, cls, course = str(p.get("schoolYear", "")).strip(), str(p.get("className", "")).strip(), p.get("course")
    if not year or not cls or not isinstance(course, dict) or not course.get("name"):
        raise ValueError("schoolYear, className and course are required")
    with _save_lock:
        m = _read_json(CLASS_MAP, {})
        m.setdefault(year, {})[cls] = {"name": course["name"], "label": course.get("label", ""),
                                       "sectionIds": course.get("sectionIds") or [],
                                       "confirmed": datetime.now().astimezone().isoformat(timespec="seconds")}
        _atomic_write_json(CLASS_MAP, m)
        return m


ASSESSMENT = Path.home() / "Desktop" / "Teaching" / "Assessment"   # Assessment/<year>/<quarter>/<course>/<assignment>/FirstName_LastName.txt
# Folders holding videos the teacher downloaded (<root>/<student folder>/.../<file>). Played only inside this app's own page,
# from this Mac, through /api/local-media; nothing is uploaded. Extra folders: STUDENT_FEEDBACK_MEDIA (":"-separated).
MEDIA_ROOTS = [Path.home() / "Desktop" / "Teaching" / "Scales-1-videos"] + \
              [Path(p).expanduser() for p in os.environ.get("STUDENT_FEEDBACK_MEDIA", "").split(":") if p.strip()]
MEDIA_TYPES = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/mp4", ".webm": "video/webm"}  # .mov as mp4: browsers play H.264 that way


def _squash(s):
    return re.sub(r"\s+", " ", str(s)).strip().lower()


def local_media_path(student_name, file_name):
    """The downloaded copy of one student's video, or None. Only a plain file name under a student folder inside a media root."""
    fn = str(file_name)
    if not fn or fn != os.path.basename(fn) or fn.startswith(".") or Path(fn).suffix.lower() not in MEDIA_TYPES:
        return None
    want = _squash(student_name)
    if not want:
        return None
    for root in MEDIA_ROOTS:
        try:
            rroot = root.resolve()
            for sd in rroot.iterdir():
                if sd.is_dir() and _squash(sd.name) == want:
                    for p in sd.rglob(fn):
                        rp = p.resolve()
                        if rp.is_file() and rroot in rp.parents:
                            return rp
        except OSError:
            continue
    return None


SESSION_INDEX = APP_DATA / "session-index.json"        # assignment id -> its folder under Assessment (bookkeeping only)
SESSION_TEXT = ("student_id", "name", "orig", "grade", "work", "notes", "level", "feedback", "myschool_comment", "basis", "nosub")
_FS_BAD = re.compile(r'[\x00-\x1f/\\:*?"<>|]')


def _folder_part(value, fallback):
    s = re.sub(r"\s+", " ", _FS_BAD.sub(" ", str(value or ""))).strip(" .")[:80]
    return s or fallback


def session_folder(aid, rec):
    """The assignment's folder under Assessment, fixed the first time a session is saved (so renaming the assignment
    later never strands the work). Always inside Assessment."""
    index = _read_json(SESSION_INDEX, {})
    rel = index.get(aid)
    if not rel:
        course = rec.get("course") or {}
        rel = "/".join([_folder_part(course.get("schoolYear"), "unsorted"), _folder_part(rec.get("term"), "no term"),
                        _course_part(course), _folder_part(rec.get("title"), aid)])
        taken = {v.lower() for k, v in index.items() if k != aid}

        def other_owner(r):      # another assignment already uses this folder (by index, or by the manifest inside it)
            m = _read_json(ASSESSMENT / r / "manifest.json", None)
            return r.lower() in taken or (isinstance(m, dict) and (m.get("assignment") or {}).get("id") not in (None, aid))
        base, n = rel, 1
        while other_owner(rel):  # two assignments with the same name, course and term must never share a manifest
            n += 1
            rel = f"{base} ({n})"
    root = ASSESSMENT.resolve()
    d = (root / rel).resolve()
    if d == root or not d.is_relative_to(root):
        raise ValueError("bad session folder")
    return rel, d


def load_session(aid):
    """The saved assessment session for an assignment: {path, session} (session is None if there isn't one yet)."""
    rec = load_assignment_record(aid)
    rel, d = session_folder(aid, rec)
    s = _read_json(d / "manifest.json", None)
    s = s if isinstance(s, dict) else None
    return {"path": rel, "session": s, "status": session_status(s, rec) if s else None, "folderCheck": folder_check(rec, rel)}


def _course_part(course, old=False):
    """The course level of an Assessment path: the course without the app's quarter suffix, since the term is the level
    above ("ICT 9", not "ICT 9 (Q1)"). old=True gives the form used before 2026-11-14, which folder_check still accepts."""
    name = course.get("label") or course.get("name")
    return _folder_part(name if old else base_course_name(name), "no course")


def _wanted_parent(rec, old=False):
    course = rec.get("course") or {}
    return "/".join([_folder_part(course.get("schoolYear"), "unsorted"), _folder_part(rec.get("term"), "no term"),
                     _course_part(course, old)])


def folder_check(rec, rel):
    """None when the folder sits under the assignment's own year/term/course; else {have, want}. The folder is fixed when the
    session is first saved, so a record whose course or term changed later would otherwise keep its old class's folder unseen.
    Folders named the old way (course with its quarter suffix) still count as in place."""
    have, want = "/".join(rel.split("/")[:3]), _wanted_parent(rec)
    ok = {want.casefold(), _wanted_parent(rec, old=True).casefold()}
    return None if have.casefold() in ok else {"have": have, "want": want}


def move_session(aid):
    """Move the assignment's whole folder (session and .jobs sidecars) under its own year/term/course and update the
    bookkeeping. Refused while a job is active or when the target already exists."""
    with _save_lock:
        rec = load_assignment_record(aid)
        rel, d = session_folder(aid, rec)
        chk = folder_check(rec, rel)
        if not chk:
            return {"moved": False, "path": rel}
        if QUEUE is not None and QUEUE.active_for(aid):
            raise ValueError("A job for this assignment is still running. Wait for it to finish, then move the folder.")
        new_rel = chk["want"] + "/" + rel.split("/")[-1]
        _, nd = session_folder_for(new_rel)
        if nd.exists():
            raise ValueError("The folder “" + new_rel + "” already exists. Nothing was moved.")
        if not d.exists():
            raise FileNotFoundError("The saved folder is missing.")
        nd.parent.mkdir(parents=True, exist_ok=True)
        d.rename(nd)
        index = _read_json(SESSION_INDEX, {}); index[aid] = new_rel
        _atomic_write_json(SESSION_INDEX, index)
        if QUEUE is not None:
            QUEUE.relocate(aid, new_rel)
        return {"moved": True, "path": new_rel, "from": rel}


def session_folder_for(rel):
    root = ASSESSMENT.resolve(); d = (root / rel).resolve()
    if d == root or not d.is_relative_to(root):
        raise ValueError("bad session folder")
    return rel, d


def _clean_snapshot(x):
    """An approval or posting tick: {bound, at}. `bound` is the exact reviewed values as JSON, kept so that
    whether the record is still approved is worked out from the stored fields every time it is opened."""
    if isinstance(x, dict) and isinstance(x.get("bound"), str) and len(x["bound"]) <= 400_000:
        return {"bound": x["bound"], "at": str(x.get("at") or x.get("reviewed_at") or "")[:40]}
    return None


def _clean_student(s):
    if not isinstance(s, dict):
        return None
    st = {k: str(s.get(k) or "")[:200_000] for k in SESSION_TEXT}
    if not (st["name"].strip() or st["work"].strip() or st["feedback"].strip()):
        return None
    st["approval"] = _clean_snapshot(s.get("approval"))
    post = s.get("posting") if isinstance(s.get("posting"), dict) else {}
    st["posting"] = {k: _clean_snapshot(post.get(k)) for k in ("teams", "myschool")}
    return st


AUTOMATED_POSTING = False   # Bulk posting stays disabled. The one-student MySchool pilot requires its own preview + explicit Save.
FOCUS_HEAD = "Teacher's feedback focus (not shown to students):"   # same text as ui/assignment.js


def compose_rubric(instructions, focus):
    """What Setup's instructions box holds for a saved assignment (mirrors composeRubric in ui/assignment.js)."""
    instructions = (instructions or "").strip()
    focus = [f.strip() for f in (focus or []) if isinstance(f, str) and f.strip()]
    if not focus:
        return instructions
    return (instructions + "\n\n" if instructions else "") + FOCUS_HEAD + "\nMust include:\n" + "\n".join("- " + f for f in focus)


def check_reviewed(bound, st, rec, stamp):
    """Is a review approval (or a posting tick) still valid? Judged by the server alone, from what is stored now:
    the student's saved values and the saved assignment record. `bound` is the exact reviewed values the page saved
    with it. `stamp` is {assignment_version, first_seen}, set by the server when it first saw this approval.
    Returns {current, reasons}; never stored as a yes/no."""
    try:
        b = json.loads(bound)
    except (TypeError, ValueError):
        b = None
    if not isinstance(b, dict):
        return {"current": False, "reasons": ["unreadable approval"]}
    course = rec.get("course") or {}
    want = {k: st.get(k, "") for k in ("student_id", "name", "work", "notes", "level", "feedback", "myschool_comment", "nosub")}
    want.update(grade=st.get("grade") or rec.get("grade", ""), assignment=rec.get("title", ""),
                course=course.get("label", ""), school_year=course.get("schoolYear", ""), quarter=rec.get("term", ""))
    reasons = [k for k, v in want.items() if (b.get(k) or "") != (v or "")]     # an approval saved before a field existed counts that field as empty
    if " ".join(str(b.get("instructions", "")).split()) != " ".join(compose_rubric(rec.get("instructions"), rec.get("focus")).split()):
        reasons.append("instructions")
    labels = [x.get("label") for x in (b.get("standards") or []) if isinstance(x, dict)]
    if labels != list(rec.get("standards") or []):
        reasons.append("standards")
    # The Teams rubric: whether it was used for drafting, and which one. Approvals saved before this existed count as "not used".
    rb = b.get("rubric") if isinstance(b.get("rubric"), dict) else {}
    t = rec.get("teams") or {}
    now = rubric_of(rec) if t.get("useRubric") else None
    if bool(rb.get("use")) != bool(now):
        reasons.append("Teams rubric setting")
    elif now and rb.get("canon") != rubric_canon(now):
        reasons.append("Teams rubric")
    since = int((stamp or {}).get("assignment_version") or 0)
    if any(h.get("version", 0) > since and h.get("kind") in ("content", "title") for h in (rec.get("history") or [])):
        reasons.append("assignment changed since approval")
    return {"current": not reasons, "reasons": reasons}


def session_status(session, rec):
    """Server-side validity of every approval and posting tick in a session, worked out fresh from the stored values."""
    out, approved = [], 0
    for st in session.get("students", []):
        one = {"student_id": st.get("student_id", ""), "approval": None, "posting": {}}
        ap = st.get("approval")
        if ap:
            one["approval"] = check_reviewed(ap["bound"], st, rec, ap.get("stamp"))
            approved += one["approval"]["current"]
        for k, t in (st.get("posting") or {}).items():
            if t:
                one["posting"][k] = check_reviewed(t["bound"], st, rec, t.get("stamp"))
        out.append(one)
    return {"students": out, "approved": approved, "assignment_version": rec.get("version", 0)}


def approved_for_posting(aid, *, destination=None):
    """The only way a posting worker may read what to post: students whose approval the server finds current, with the
    approved values and which destinations are already ticked. Bulk posting stays disabled; the explicit
    one-student MySchool pilot has its own preview/confirmation guard."""
    if not AUTOMATED_POSTING and destination not in ("myschool_pilot", "teams_pilot"):
        raise PermissionError("Automated posting is disabled.")
    rec = load_assignment_record(aid)
    _, d = session_folder(aid, rec)
    session = _read_json(d / "manifest.json", None)
    if not isinstance(session, dict):
        return []
    status = session_status(session, rec)["students"]
    return [{"student_id": st["student_id"], "name": st["name"], "level": st["level"], "feedback": st["feedback"],
             "myschool_comment": st["myschool_comment"],
             "ticked": {k: bool(t and status[i]["posting"].get(k, {}).get("current")) for k, t in st["posting"].items()}}
            for i, st in enumerate(session.get("students", [])) if status[i]["approval"] and status[i]["approval"]["current"]]


class SessionConflict(Exception):
    def __init__(self, current):
        super().__init__("session saved elsewhere")
        self.current = current


def save_session(aid, students, base_version):
    """Save the whole session (student work, drafts, levels, notes, comments, review approvals, posting ticks) to
    manifest.json in the assignment's Assessment folder. Atomic, and refused if it was saved elsewhere since this
    page loaded it (base_version)."""
    if not isinstance(students, list) or len(students) > 400:
        raise ValueError("students must be a list of at most 400")
    with _save_lock:
        rec = load_assignment_record(aid)
        rel, d = session_folder(aid, rec)
        old = _read_json(d / "manifest.json", None)
        old = old if isinstance(old, dict) else None
        if old and (old.get("assignment") or {}).get("id") not in (None, aid):
            raise ValueError("this folder holds another assignment's session")
        if base_version != (old or {}).get("version"):
            raise SessionConflict(old or {"version": 0})
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        before = {(o.get("student_id") or o.get("name")): o for o in (old or {}).get("students", [])}
        students = [c for c in map(_clean_student, students) if c]
        for st in students:     # stamp each approval and tick with the assignment version the server first saw it at
            was = before.get(st["student_id"] or st["name"]) or {}
            for holder, prior in ((st, was), (st["posting"], was.get("posting") or {})):
                for key in (("approval",) if holder is st else ("teams", "myschool")):
                    snap, old_snap = holder.get(key), (prior or {}).get(key)
                    if snap:
                        same = old_snap and old_snap.get("bound") == snap["bound"] and old_snap.get("at") == snap["at"]   # a fresh mark has a new time
                        snap["stamp"] = old_snap["stamp"] if same and old_snap.get("stamp") else {"assignment_version": rec.get("version", 0), "first_seen": now}
        session = {"format": 1, "assignment": {"id": aid, "title": rec.get("title", ""), "version": rec.get("version", 0)},
                   "students": students, "version": (old or {}).get("version", 0) + 1,
                   "created": (old or {}).get("created", now), "updated": now}
        _atomic_write_json(d / "manifest.json", session)
        idx = _read_json(SESSION_INDEX, {})
        if idx.get(aid) != rel:
            idx[aid] = rel
            _atomic_write_json(SESSION_INDEX, idx)
        return {"path": rel, "session": session, "status": session_status(session, rec)}


# Lines that are only an auto-generated title/date/time header, not anything a student wrote.
NO_CONTENT_LINE = re.compile(
    r"^\s*([A-Za-z][\w \-']{0,60}\s*[\u2013\u2014-]\s*(week of|wk of).*"          # "EarMaster Reflection - Week of Nov 23"
    r"|(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2},?\s*\d{0,4}"
    r"|(january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},\s*\d{4}"  # OneNote page date
    r"|\d{1,2}:\d{2}\s*(am|pm)?)\s*$",
    re.I,
)

# The blank EarMaster reflection template students see before they fill it in: an "About this reflection" consent
# blurb, then a yes/no research-consent question, then seven numbered prompts. None of this is a student's own
# words, so none of it may ever be treated as their answer. Matched as one block so wording drift in one prompt
# doesn't silently let the rest of the unfilled template through. A real answer typed right after a numbered
# prompt (on the next line, before the next numbered prompt) survives, because .*? here is non-greedy up to the
# fixed next-prompt anchor, not up to the whole rest of the document.
REFLECTION_TEMPLATE_BLOCK = re.compile(
    r"about\s+this\s+reflection.*?"
    r"may\s+i\s+use\s+your\s+reflection\s+for\s+my\s+project\?\s*type\s+yes\s+or\s+no\s*:?"
    r"(\s*\n?\s*(yes|no)\b[.!]?)?"
    r".*?before\s+you\s+practi[sz]e\s*\n?"
    r"1\.\s*open\s+earmaster.*?what\s+do\s+you\s+notice\?\s*\n?"
    r"2\.\s*set\s+one\s+goal.*?in\s+our\s+music\.\s*\n?"
    r".*?at\s+the\s+end\s+of\s+the\s+week\s*\n?"
    r"3\.\s*what\s+did\s+you\s+practise.*?choose\s+yourself\?\s*\n?"
    r"4\.\s*did\s+you\s+keep\s+practising.*?why\s+or\s+why\s+not\?\s*\n?"
    r"5\.\s*what\s+changed.*?how\s+the\s+rhythm\s+felt\.\s*\n?"
    r"6\.\s*did\s+anything\s+besides.*?device\?\s*\n?"
    r"7\.\s*where\s+to\s+next\?\s*what\s+will\s+you\s+work\s+on\s+next\s+week\?",
    re.I | re.S,
)

# A bare consent answer on its own line - a real answer to "Type YES or NO", but not reflection content on its own.
CONSENT_ANSWER_LINE = re.compile(r"^\s*(yes|no)[.!]?\s*$", re.I)


# Template-agnostic pass, for reflection pages whose prompts differ from the exact Nov 23 wording above (a new week's
# page may have eight prompts, new headings, or reworded questions). It only removes lines that look like the
# teacher's own prompts, and anything it does not recognise stays as content: a page it cannot read is treated as
# answered, never as blank. ui/workspace.js (blankTemplate) mirrors these rules; tests/test_blank_reflection.py and
# tests/test_blank_reflection.js keep the two in step.
CONSENT_BLOCK = re.compile(r"about\s+this\s+reflection\b.*?type\s+yes\s+or\s+no\s*:?[^\n]*", re.I | re.S)
HEADING_LINE = re.compile(
    r"^\s*(before\s+you\s+practi[sz]e|after\s+you\s+practi[sz]e|during\s+the\s+week|at\s+the\s+end\s+of\s+the\s+week"
    r"|look(ing)?\s+back(\s+at\s+last\s+week)?)\s*:?\s*$", re.I)
NUMBERED_PROMPT = re.compile(r"^\s*\d{1,2}[.)]\s*([A-Za-z].*)$")      # "1. What…" and "1.What…" ("1.5 hours" is not a prompt)
# "1. The moment — Describe one specific moment…": a short label, a dash, then the prompt itself.
LABELLED_PROMPT = re.compile(r"^([A-Za-z][\w &'\u2019/]{0,40}?)\s+[\u2013\u2014-]\s+(\S.*)$")
# A page title such as "Christmas Vibes Reflection" (the EarMaster title with "Week of" is matched by NO_CONTENT_LINE).
TITLE_LINE = re.compile(r"^\s*[A-Za-z][\w &'\u2019\-]{0,60}\s+reflection\s*:?\s*$", re.I)
QUESTION_START = re.compile(r"^(what|which|why|how|did|do|does|where|when|who|is|are|can|could|will|would|have|has)\b", re.I)
IMPERATIVE_START = re.compile(r"^(set|compare|write|list|describe|choose|pick|explain|name|think|look|open|record|add|tell|share|reflect|rate)\b", re.I)
ADDRESSES_READER = re.compile(r"\b(you|your|our|this week|next week|last week)\b", re.I)


def _prompt_body(body):
    if len(body.split()) < 4:
        return False
    if QUESTION_START.match(body):
        return "?" in body
    return bool(IMPERATIVE_START.match(body)) and bool(ADDRESSES_READER.search(body))


def _labelled_prompt_body(rest):
    """After "Label — ": an instruction or question to the reader, or a lead-in sentence followed by a question to them
    ("You performed live… What was different…? Did it change how you played?")."""
    if _prompt_body(rest):
        return True
    asks = [s for s in re.split(r"(?<=[.?!])\s+", rest) if QUESTION_START.match(s) and s.rstrip().endswith("?")]
    return bool(asks) and bool(ADDRESSES_READER.search(rest))


def looks_like_prompt(line):
    """A numbered line that reads like the teacher's question or instruction, not a student's numbered answer."""
    m = NUMBERED_PROMPT.match(line)
    if not m:
        return False
    body = m.group(1).strip()
    if _prompt_body(body):
        return True
    lab = LABELLED_PROMPT.match(body)
    return bool(lab) and len(lab.group(1).split()) <= 5 and _labelled_prompt_body(lab.group(2).strip())


def substantive_work(work):
    """True only if `work` has real student-written reflection content left over once the blank template (header,
    consent blurb, the yes/no consent question itself, the section headings and the numbered prompts) is stripped
    out. A OneNote page a student opened but never answered can still contain some or all of that template text
    verbatim - that is not a submission, and must never be drafted on as if it were, even if it includes a YES/NO
    consent answer."""
    text = REFLECTION_TEMPLATE_BLOCK.sub("", str(work or ""))
    text = CONSENT_BLOCK.sub("", text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    lines = [ln for ln in lines if not NO_CONTENT_LINE.match(ln) and not CONSENT_ANSWER_LINE.match(ln)
             and not HEADING_LINE.match(ln) and not TITLE_LINE.match(ln) and not looks_like_prompt(ln)]
    return bool(lines)


# How much of a page is the assignment's own instruction text, and how much the student added. Instruction lines are
# matched loosely (case, bullets, numbering and punctuation ignored), so a page copied from the template still matches.
SIGNAL_NONE_WORDS = 8          # fewer added words than this: nothing was answered
SIGNAL_MOST = 0.5              # more than this share of the prompts answered counts as "most"
SIGNAL_ALL = 0.9               # at least this share of the prompts answered counts as "all"; every one is "complete"
SIGNAL_SUBSTANTIAL_WORDS = 20  # average words per answer that counts as substantial
EMPTY_LABEL = re.compile(r"^\s*[A-Za-z][\w '&/()\-]{0,30}:\s*$")   # "Client:", "Photos:", "Must have:" with nothing after it
SIGNAL_COMMENT = ("Your {task} is incomplete: the page still has only the instructions and no answers yet. "
                  "Please message me on Teams so we can find a time to catch up.")
_NUM_LEAD = re.compile(r"^\s*(?:[-*\u2022]+|\d{1,2}[.)])\s*")


def _sig_norm(line):
    return re.sub(r"[^a-z0-9 ]+", "", _NUM_LEAD.sub("", str(line)).lower().replace("\u2013", " ").replace("\u2014", " ")).strip()


# Worksheet pages mark each answer space ("Your answer:"). The assignment instructions usually don't repeat the worksheet's
# questions, so on such a page the spaces themselves are what gets counted.
ANSWER_SLOT = re.compile(r"^\s*(your answer|my answer|your writing space)\b\s*:?[\s_]*(.*)$", re.I)
SHEET_LINE = re.compile(r"^\s*(\d{1,2}[.)]\s|(objection\s*\d*|extension|biblical connection|exit ticket|thought experiment|"
                        r"syllogism fill-in|your explanation must)\b|examining the logic\s*$)", re.I)


def answer_slots(work, questions=False):
    """One entry per answer space on a worksheet page: (marker, the student's words), empty when nothing follows it.
    Text after a marker is the answer until the next line that reads like the worksheet's own."""
    slots, current, printed = [], None, ""
    for ln in (x.strip() for x in str(work or "").splitlines()):
        if not ln:
            continue
        m = ANSWER_SLOT.match(ln)
        if m:
            current = [m.group(1).lower(), m.group(2).strip(), printed]
            slots.append(current)
        elif current is not None:
            if SHEET_LINE.match(ln):
                current, printed = None, ln
            else:
                current[1] = (current[1] + " " + ln).strip()
        else:
            printed = ln
    return [tuple(s) if questions else tuple(s[:2]) for s in slots]


def work_for_model(work, worksheet=""):
    """On a worksheet page, only what the student typed (with the question each answer belongs to), so printed text
    can't be praised as theirs. Any other page is returned unchanged."""
    found = ws_text.read(worksheet, work)
    if found and (found["spaces"] or found["extra"]):
        return ws_text.for_model(found)
    slots = answer_slots(work, questions=True)
    if len(slots) < 2:
        return work
    done = [(q, t) for _, t, q in slots if re.search(r"[A-Za-z0-9]", t)]
    blank = [q for _, t, q in slots if not re.search(r"[A-Za-z0-9]", t)]
    out = [f"This is a worksheet. The student filled in {len(done)} of {len(slots)} answer spaces. Only the lines starting "
           "\"Student wrote:\" are the student's own words. Question lines are the teacher's: never credit the student with "
           "anything that appears only in a question."]
    out += [f"Question (teacher's): {q}\nStudent wrote: {t}" for q, t in done]
    if blank:
        out.append("Left blank (not answered):\n" + "\n".join(f"- {q}" for q in blank))
    return "\n\n".join(out)


def slot_signal(slots):
    """submission_signal for a worksheet page. Multiple-choice letters count as answered but not towards length."""
    answered = [(k, t) for k, t in slots if re.search(r"[A-Za-z0-9]", t)]
    written = [len(t.split()) for k, t in answered if k != "my answer"]
    share = len(answered) / len(slots)
    avg = sum(written) / len(written) if written else 0
    state = ("none" if not answered else
             "substantial" if share >= 1 and avg >= SIGNAL_SUBSTANTIAL_WORDS else
             "complete" if share >= 1 else
             "all" if share >= SIGNAL_ALL else
             "most" if share > SIGNAL_MOST else "some")
    return {"state": state, "prompts": len(slots), "answered": len(answered),
            "added_words": sum(len(t.split()) for _, t in answered), "overlap": 0.0}


def submission_signal(work, instructions, worksheet=""):
    """Compare a student's page with the assignment's instructions. Returns
    {"state": "unknown"|"none"|"some"|"most"|"all"|"complete"|"substantial", "prompts", "answered", "added_words", "overlap"}.
    "none": the page is the instructions (plus at most a few words). "most": more than half of the prompts have an answer.
    "all": at least 90% have one. "complete": every prompt has one. "substantial": every prompt has an answer of real length. "some": a little was answered. "unknown": the page
    doesn't resemble the instructions, so no default is offered (the teacher decides)."""
    ins_lines = [ln.strip() for ln in str(instructions or "").splitlines() if ln.strip()]
    ins_norm = [(n, ln) for ln in ins_lines for n in [_sig_norm(ln)] if len(n) >= 6]
    out = {"state": "unknown", "prompts": 0, "answered": 0, "added_words": 0, "overlap": 0.0}
    raw = str(work or "")
    found = ws_text.read(worksheet, raw) if raw.strip() else None
    if found and found["spaces"]:                          # the pasted blank worksheet settles what the student typed
        sig = slot_signal([("my answer" if s["choice"] else "your answer", s["answer"]) for s in found["spaces"]])
        if sig["state"] == "none" and found["extra"]:
            sig["state"] = "some"                          # typed only in a table or elsewhere: not blank
        return sig
    slots = answer_slots(raw)
    if len(slots) >= 2:
        return slot_signal(slots)
    work = CONSENT_BLOCK.sub("", REFLECTION_TEMPLATE_BLOCK.sub("", raw))
    wlines = [ln.strip() for ln in work.splitlines() if ln.strip()]
    if raw.strip() and not wlines:                         # only the known blank template was on the page
        out["state"] = "none"
        return out
    if not ins_norm or not wlines:
        return out
    prompts = sum(1 for ln in ins_lines if re.match(r"^\s*\d{1,2}[.)]\s+\S", ln)) or sum(1 for ln in ins_lines if ln.rstrip().endswith("?"))
    kinds, words_inst, words_add, segs, cur = [], 0, 0, [], 0
    for ln in wlines:
        n = _sig_norm(ln)
        if EMPTY_LABEL.match(ln) and not any(n == ni for ni, _ in ins_norm):
            # A bare label the student added ("Client:", "Photos:") with nothing after it is skipped: its word doesn't
            # count towards an answer, and it doesn't split one answer into two. (Labels from the instructions are left alone.)
            continue
        hit = None
        for ni, _ in ins_norm:
            if n == ni or difflib.SequenceMatcher(None, n, ni).ratio() >= 0.85:
                hit = ""
                break
            if len(ni) >= 15 and n.startswith(ni):          # the student typed an answer on the prompt's own line
                hit = n[len(ni):].strip()
                break
        if hit is None and (NO_CONTENT_LINE.match(ln) or CONSENT_ANSWER_LINE.match(ln) or HEADING_LINE.match(ln)):
            hit = ""
        if hit is None:
            added = len(ln.split()); words_add += added; cur += added
        else:
            words_inst += max(1, len(n.split()) - len(hit.split()))
            if hit:
                added = len(hit.split()); words_add += added; cur += added
            if cur >= 3:
                segs.append(cur)
            cur = 0
    if cur >= 3:
        segs.append(cur)
    overlap = words_inst / max(1, words_inst + words_add)
    out.update(prompts=prompts, answered=min(len(segs), prompts), added_words=words_add, overlap=round(overlap, 2))
    if not words_inst:
        return out                                         # none of the instructions are on the page: the student's own words, so no default
    if words_add < SIGNAL_NONE_WORDS or not segs:
        out["state"] = "none"
        return out
    if not prompts:
        return out                                         # nothing to count against: no default, the teacher decides
    share = out["answered"] / prompts
    avg = sum(segs) / len(segs)
    out["state"] = ("substantial" if share >= 1 and avg >= SIGNAL_SUBSTANTIAL_WORDS else
                    "complete" if share >= 1 else
                    "all" if share >= SIGNAL_ALL else
                    "most" if share > SIGNAL_MOST else "some")
    return out


# The level a draft offers from counting answered prompts, and the highest the level warning allows. (A cap at Developing was
# tried on 2026-12-18 and agreed less with the teacher's approved levels: 6 of 25 the same against 15 of 25, see level_agreement.)
SIGNAL_LEVEL = {"none": "Emerging", "most": "Developing", "all": "Proficient", "complete": "Proficient+",
                "substantial": "Extending"}
def rubric_level(p):
    """The rubric judgement for a draft request that asks for it ({"level", "criteria"}), or None when it wasn't asked for.
    It needs the Teams rubric (use_rubric), since that is where the per-criterion level descriptions come from."""
    if not (p.get("ai_level") and p.get("use_rubric")):
        return None
    work = work_for_model(p.get("work", ""), p.get("worksheet", ""))
    return level_suggest.suggest(p["model"], p.get("rubric", ""), rubric_for(p), p.get("grade", ""), work, p.get("worksheet", ""))


def draft_result(p):
    """draft_for plus what the page's own text says about the submission: {"feedback", "signal", "level"}, and "level_from"
    ("count" or "rubric") with the rubric judgement's per-criterion evidence when it was asked for. A page that is only the
    instructions gets the 'incomplete' comment without asking the model; the level is always a default the teacher can change."""
    sig = submission_signal(p.get("work", ""), p.get("rubric", ""), p.get("worksheet", ""))
    task = (p.get("title") or p.get("assignment") or "").strip() or "assignment"
    if sig["state"] == "none" and str(p.get("work", "")).strip():
        return {"feedback": SIGNAL_COMMENT.format(task=task), "signal": sig, "level": SIGNAL_LEVEL["none"], "level_from": "count"}
    out = {"feedback": draft_for(p), "signal": sig, "level": SIGNAL_LEVEL.get(sig["state"], ""), "level_from": "count"}
    judged = rubric_level(p)
    if judged is not None:
        out["level_criteria"] = judged["criteria"]
        if judged["level"]:
            out.update(level=judged["level"], level_from="rubric")
    return out


def level_check(p):
    """For each {key, work}: the highest level the page's answered spaces support under SIGNAL_LEVEL, so the page can warn about a
    level set earlier (an older draft, a hand edit). "max" is "" when the page can't be judged; "some" answered caps at Emerging."""
    out = {}
    for s in (p.get("students") or [])[:100]:
        sig = submission_signal(s.get("work", ""), p.get("rubric", ""), p.get("worksheet", ""))
        top = "Emerging" if sig["state"] == "some" else SIGNAL_LEVEL.get(sig["state"], "")
        out[str(s.get("key", ""))] = {"max": top, "state": sig["state"], "answered": sig["answered"], "prompts": sig["prompts"]}
    return {"results": out}


def draft_for(p):
    """One draft of feedback, from the same request the page sends to /api/generate. Used by that route and by the
    background drafting job, so both write feedback the same way."""
    if not substantive_work(p.get("work", "")):
        raise ValueError("There is no submission to draft feedback from (only a blank or header-only page was found). "
                          "Mark it as no-submission instead of drafting.")
    rubric = p.get("rubric", "").strip()
    picked = [x["text"] for x in load_standards().get(p.get("doc"), []) if x["id"] in p.get("standards", [])]
    if picked:
        rubric = (rubric + "\n\n" if rubric else "") + "Learning standards (RCS 2026-27):\n\n" + "\n\n".join(picked)
    if not rubric:
        raise ValueError("Add an assignment description or choose learning standards.")
    assessment = rubric_for(p) if p.get("use_rubric") else None
    return fb.generate(p["model"], rubric, p.get("grade", ""), p.get("label", "student"), work_for_model(p["work"], p.get("worksheet", "")), p.get("notes", ""), p.get("level", ""),
                       p.get("term", ""), p.get("length", fb.DEFAULT_LENGTH), p.get("title", ""), assessment=assessment,
                       closing=term_is_closing(p.get("term", "")))


def draft_team_for(p):
    """One draft comment for a group project, from a transcript of the team's video and the assignment's criteria. Same drafter
    and rules as draft_for (criteria, rubric, retries); the transcript is the only evidence and no student is named."""
    return team_draft.tidy(draft_for(team_draft.team_request(p)))


def criteria_check_for(p):
    """One student's criteria checklist (which of the teacher's "Looking for" criteria the work already meets), for the
    optional class patterns report. It uses the same rubric text and local model as drafting, but writes no feedback
    and saves nothing. The reply holds criteria only, never the work."""
    criteria = fb.rubric_criteria(p.get("rubric", ""))
    if not criteria:
        raise ValueError('Add a "Looking for:" line (or a bulleted list under it) to the assignment description first: the class report counts those criteria.')
    work = str(p.get("work", ""))
    if not work.strip():
        raise ValueError("There is no work to check.")
    done, missing, _unfinished = fb.work_checklist(p["model"], criteria, work)
    return {"criteria": criteria, "done": done, "missing": missing, "checked": bool(done or missing)}


def class_patterns_for(p):
    """Counts per criterion from per-student done / missing lists. No names or work text are accepted or returned."""
    criteria = [str(c) for c in (p.get("criteria") or [])][:50]
    rows = [{"done": [str(c) for c in (r.get("done") or [])], "missing": [str(c) for c in (r.get("missing") or [])]}
            for r in (p.get("rows") or [])[:500] if isinstance(r, dict)]
    summary = cpat.summarize(rows, criteria)
    return {"summary": summary, "markdown": cpat.render_markdown(summary, str(p.get("title", ""))[:120])}


def _observation_folder(aid):
    """The assignment's saved-session folder, only if it already exists (observations live beside the session)."""
    rec = load_assignment_record(aid)
    rel, d = session_folder(aid, rec)
    if not d.is_dir():
        raise ValueError("Save the assessment session first (open the assignment and add its students), then record observations.")
    return rec, d


def _evidence_view(d):
    """Evidence metadata saved by evidence_collect (name, kind, size, link): links kept only if https on SharePoint."""
    raw = _read_json(d / "evidence.json", {})
    stu = raw.get("students") if isinstance(raw, dict) and isinstance(raw.get("students"), dict) else {}
    out = {}
    for sid, v in list(stu.items())[:500]:
        items = []
        for i in ((v or {}).get("items") or [])[:200]:
            if not isinstance(i, dict):
                continue
            u = urllib.parse.urlsplit(str(i.get("url") or ""))
            url = u.geturl() if u.scheme == "https" and u.hostname and u.hostname.endswith(".sharepoint.com") and not u.username else ""
            nm = str(i.get("name", ""))[:200]
            items.append({"name": nm, "kind": str(i.get("kind", "other"))[:12],
                          "bytes": int(i.get("bytes") or 0), "url": url,
                          "local": str(i.get("kind", "")) == "video" and local_media_path((v or {}).get("name", ""), nm) is not None})
        out[str(sid)[:120]] = items
    return out


def observations_view(aid):
    rec, d = _observation_folder(aid)
    store = observe.load_store(d)
    crit = _criteria_of(rec)
    return {"version": store["version"], "students": store["students"],
            "criteria": [{"id": str(i), "text": t} for i, t in enumerate(crit)],
            "notes": {k: observe.to_notes(v, crit) for k, v in store["students"].items()},
            "evidence": _evidence_view(d), "levels": list(observe.LEVELS)}


def observations_save(aid, students, base_version):
    rec, d = _observation_folder(aid)
    observe.save_store(d, students, base_version)
    return observations_view(aid)


def observation_claims(p):
    """Sentences of a draft that share nothing with the teacher's notes (a prompt to look again, not a verdict)."""
    rec, d = _observation_folder(str(p.get("assignment", "")))
    store = observe.load_store(d)
    key = str(p.get("key", ""))[:120]
    return {"unsupported": observe.claim_check(str(p.get("draft", ""))[:20000], store["students"].get(key) or {})[:20]}


EVIDENCE = evidence_runner.Runner()


def evidence_listing_start(body):
    """Start the read-only SharePoint listing for an assignment's class team. Needs a saved session (evidence.json lives
    beside it). The site address must be an https sharepoint.com team site."""
    aid = str(body.get("assignment", ""))
    rec, d = _observation_folder(aid)
    try:
        sharepoint_listing.check_site_url(str(body.get("site", "")))
    except teams_read.ReadError as e:
        raise ValueError(str(e))
    course = (rec.get("course") or {}).get("name", "")
    m = re.search(r"\d", str(rec.get("term") or ""))
    quarter = m.group(0) if m else ""
    return EVIDENCE.start(aid, str(body.get("site", "")).strip(), d, str(rec.get("title") or ""), lambda: roster_for(course, quarter))


def term_is_closing(term_label, today=None):
    """End-of-term wording (no next steps) once the chosen term is within a week of its last day. The date comes from Course Hub's
    quarter list (or its saved copy); an unknown term or date means normal wording."""
    try:
        quarters = course_data().get("quarters", [])
    except Exception:
        return False
    q = next((q for q in quarters if str(q.get("label", "")).strip() == str(term_label or "").strip()), None)
    return bool(q) and fb.is_closing(q.get("end", ""), today)


def rubric_sha(r):
    return hashlib.sha256(json.dumps(r, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def rubric_canon(r):
    """One canonical text for a rubric (title, then criterion|level|descriptor per line). ui/assignment.js builds the same
    string, so an approval can record exactly which rubric a draft was reviewed against."""
    return "\n".join([r["title"]] + [f"{c['name']}|{l['level']}|{l['descriptor']}" for c in r["criteria"] for l in c["levels"]]) if r else ""


def rubric_of(rec):
    """The Teams rubric saved in an assignment record, only if it was actually read and still validates; else None."""
    t = rec.get("teams") or {}
    r = t.get("rubric")
    if t.get("rubricState") != "read" or not isinstance(r, dict):
        return None
    ok, _ = teams_read.validate_rubric({"title": r.get("title"), "criteria": [
        {"name": c.get("name"), "heading": c.get("name"), "levels": c.get("levels")} for c in (r.get("criteria") or []) if isinstance(c, dict)]})
    return ok


def saved_rubric(aid):
    """The Teams rubric saved with an assignment (see rubric_of). It comes from the saved record, never from the page,
    so what the model gets is what the teacher saw and saved."""
    try:
        return rubric_of(load_assignment_record(aid))
    except (FileNotFoundError, ValueError):
        return None


def rubric_for(p):
    """The Teams rubric for a draft request that asks for it (use_rubric). Refuses clearly rather than quietly drafting
    without it, and refuses if the saved rubric changed after a background job was queued."""
    r = saved_rubric(str(p.get("assignment", "")))
    if r is None:
        raise ValueError("This assignment has no saved Teams rubric that was read. Read it from Teams and save the assignment, or turn off “Use the Teams rubric”.")
    if p.get("rubric_sha") and p["rubric_sha"] != rubric_sha(r):
        raise ValueError("The saved Teams rubric changed after this job was queued. Cancel it and queue it again.")
    return r


JOB_ID = re.compile(r"job-\d{8}-\d{6}-[0-9a-f]{6}")
JOB_SETTINGS = ("model", "rubric", "doc", "standards", "grade", "term", "length", "title", "use_rubric", "worksheet", "ai_level")
QUEUE = None


def _run_draft_job(queue, job):
    """Drafts feedback one student at a time. Finished drafts are saved as they complete (so a restart never loses one),
    and nothing here posts anywhere."""
    side = queue.request_of(job)
    req, items = side["request"], {i["idx"]: i for i in side["items"]}
    while not queue.cancel_requested(job["id"]):
        nxt = queue.next_item(job["id"])
        if not nxt:
            return
        it = items[nxt["idx"]]
        p = {**req["settings"], "work": it["work"], "notes": it.get("notes", ""), "level": it.get("level", ""),
             "grade": it.get("grade") or req["settings"].get("grade", ""), "label": it.get("label") or "student",
             "assignment": job["assignment"]}
        try:
            queue.item_finished(job, nxt["idx"], nxt["key"], "done", result=draft_result(p))
        except (urllib.error.URLError, ConnectionError):
            engine, _ = fb.split_model(p.get("model", ""))
            raise jobs.JobFailed(fb.unreachable(engine))
        except RuntimeError as e:        # the engine answered with its own error (e.g. couldn't load the model): stop, keep the rest queued
            raise jobs.JobFailed(str(e))
        except Exception as e:           # a problem with this student only: record it and carry on
            queue.item_finished(job, nxt["idx"], nxt["key"], "failed", error=_errtext(e))


TEAMS_FOLDER = "@teams"      # pseudo-folder for Teams read jobs (kept under App Support, outside Assessment and git)
TEAMS_JOB_KEY = "teams"      # the job list key for these jobs (not an assignment id)
TOOLS_PYTHON = Path.home() / ".venvs" / "student-feedback-tools" / "bin" / "python"


def teams_runner(op, cls="", title="", students=False):
    """Run teams_read.py in its own process (it needs Playwright, which lives in the tools venv, and a Chrome window)
    and return its JSON answer. Tests replace this function."""
    if os.environ.get("SF_FORBID_BROWSER"):      # set by the tests: they must never reach Teams
        return {"ok": False, "kind": "setup", "error": "Browser use is switched off (SF_FORBID_BROWSER is set)."}
    py = str(TOOLS_PYTHON) if TOOLS_PYTHON.exists() else sys.executable
    cmd = [py, str(HERE / "teams_read.py"), op] + (["--class", cls, "--title", title] if op == "read" else []) + (["--students"] if students and op == "read" else [])
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        return {"ok": False, "kind": "error", "error": "Reading Teams took longer than 15 minutes and was stopped."}
    last = next((l for l in reversed((r.stdout or "").strip().splitlines()) if l.startswith("{")), "")
    try:
        return json.loads(last)
    except ValueError:
        return {"ok": False, "kind": "setup" if r.returncode == 3 else "error",
                "error": "The Teams reader gave no answer. " + ((r.stderr or "").strip()[-300:] or f"Exit code {r.returncode}.")}


def _run_teams_job(queue, job):
    """One Teams read (the list, or one assignment). Read-only. A sign-in page leaves the job waiting for the teacher."""
    side = queue.request_of(job)
    req = side["request"]
    nxt = queue.next_item(job["id"])
    if not nxt:
        return
    out = TEAMS_RUNNER(req["op"], req.get("class", ""), req.get("title", ""))
    kind = out.get("kind", "")
    if out.get("ok"):
        queue.item_finished(job, nxt["idx"], nxt["key"], "done", result={"teams": out})
    elif kind == "sign_in":
        raise jobs.NeedsSignIn(out.get("error", "Sign in to Microsoft in the Chrome window, then resume."))
    elif kind in ("busy", "setup", "blocked"):
        raise jobs.JobFailed(out.get("error", "The Teams reader couldn't start."))
    else:                                  # the page differed, nothing matched, or something else: record why, keep the details
        queue.item_finished(job, nxt["idx"], nxt["key"], "failed", error=str(out.get("error", "Failed"))[:300], result={"teams": out})


def enqueue_teams_job(body):
    if QUEUE is None:
        raise RuntimeError("The job worker isn't running.")
    op, cls, title = str(body.get("op", "")), str(body.get("class", "")).strip()[:200], str(body.get("title", "")).strip()[:300]
    if op not in ("list", "read"):
        raise ValueError("op must be list or read")
    if op == "read" and not (cls and title):
        raise ValueError("read needs the Teams class and the assignment title")
    if any(j["state"] in ("queued", "running", "waiting_for_sign_in") for j in QUEUE.list_for(TEAMS_JOB_KEY, 20) if j["type"] == "teams_read"):
        raise ValueError("A Teams read is already queued, running or waiting for you to sign in.")
    return QUEUE.enqueue("teams_read", TEAMS_JOB_KEY, TEAMS_FOLDER, {"op": op, "class": cls, "title": title},
                         [{"key": op, "work_sha": ""}])


TEAMS_RUNNER = teams_runner


def _teams_status_rows(rows):
    """Roster rows -> the shape the page already uses for a Teams status export (name, first, last, status)."""
    out = []
    for r in rows:
        name = r["name"].strip()
        if "," in name:
            last, first = [x.strip() for x in name.split(",", 1)]
        else:
            parts = name.split()
            first, last = parts[0], " ".join(parts[1:])
        out.append({"name": name, "first": first, "last": last, "status": r["status"], "has_feedback": False})
    return out


def _run_teams_students_job(queue, job):
    """Read the class's per-student Teams statuses for one assignment (read-only). Names go to this assignment's own
    Assessment folder (the job sidecar), never to the journal. Only a roster whose rows add up to the page's own count is
    returned; anything else fails with the reason."""
    req = queue.request_of(job)["request"]
    nxt = queue.next_item(job["id"])
    if not nxt:
        return
    out = TEAMS_STUDENTS_RUNNER(req["class"], req["title"])
    kind = out.get("kind", "")
    if out.get("ok"):
        rs = out.get("roster_students") or {}
        if not rs.get("complete"):
            queue.item_finished(job, nxt["idx"], nxt["key"], "failed", error="The roster wasn't read completely, so no student statuses were kept: " + str(rs.get("why", "unknown reason"))[:200])
        else:
            queue.item_finished(job, nxt["idx"], nxt["key"], "done", result={"teams_students": {
                "read_at": out.get("read_at"), "source": out.get("source"), "title": (out.get("list_row") or {}).get("title", ""),
                "due": (out.get("student_view") or {}).get("due", ""), "students": _teams_status_rows(rs["students"])}})
    elif kind == "sign_in":
        raise jobs.NeedsSignIn(out.get("error", "Sign in to Microsoft in the Chrome window, then resume."))
    elif kind in ("busy", "setup", "blocked"):
        raise jobs.JobFailed(out.get("error", "The Teams reader couldn't start."))
    else:
        queue.item_finished(job, nxt["idx"], nxt["key"], "failed", error=str(out.get("error", "Failed"))[:300])


def enqueue_teams_students_job(body):
    if QUEUE is None:
        raise RuntimeError("The job worker isn't running.")
    aid = str(body.get("assignment", ""))
    rec = load_assignment_record(aid)            # student names are kept with a saved assignment
    rel, _ = session_folder(aid, rec)
    cls, title = str(body.get("class", "")).strip()[:200], str(body.get("title", "")).strip()[:300]
    if not (cls and title):
        raise ValueError("The Teams class and assignment title are needed. Read this assignment from Teams first.")
    if any(j["state"] in ("queued", "running", "waiting_for_sign_in") for j in QUEUE.list_for(aid, 20) if j["type"] == "teams_students"):
        raise ValueError("A Teams status read for this assignment is already queued, running or waiting for you to sign in.")
    return QUEUE.enqueue("teams_students", aid, rel, {"class": cls, "title": title}, [{"key": "students", "work_sha": ""}])


TEAMS_STUDENTS_RUNNER = lambda cls, title: teams_runner("read", cls, title, students=True)

def read_worksheet_link(link):
    """The text of the blank worksheet page at a OneNote link (typically in the Content Library), for the teacher to check
    in Setup. Same read-only, one-page reader as notebook collection; nothing is saved here."""
    found = re.search(r"https://\S+", str(link or ""))          # OneNote's "copy link" often pastes two links
    if not found:
        raise ValueError("Paste the web address of the page (it starts with https://).")
    url = found.group(0)
    try:
        onenote_read.check_url(url)
    except onenote_read.T.ReadError as e:
        raise ValueError(str(e))
    res = onenote_runner(url, 40)
    text = ((res.get("page") or {}).get("text") or "").strip()
    if not res.get("ok") or not text:
        raise ValueError((res.get("error") or "No text was found on that page.") + " You can paste the worksheet into the box instead.")
    return {"text": text}


def onenote_runner(url, wait=60):
    """Run onenote_read.py in its own process (same reasons as teams_runner) and return its JSON answer. Tests replace
    this function. The answer holds student work: it is written only to the job's sidecar, never printed or logged."""
    if os.environ.get("SF_FORBID_BROWSER"):      # set by the tests: they must never reach OneNote
        return {"ok": False, "kind": "setup", "error": "Browser use is switched off (SF_FORBID_BROWSER is set)."}
    py = str(TOOLS_PYTHON) if TOOLS_PYTHON.exists() else sys.executable
    try:
        r = subprocess.run([py, str(HERE / "onenote_read.py"), "collect", "--url", url, "--wait", str(wait)],
                           capture_output=True, text=True, timeout=900)
    except subprocess.TimeoutExpired:
        return {"ok": False, "kind": "error", "error": "Reading the OneNote page took longer than 15 minutes and was stopped."}
    last = next((l for l in reversed((r.stdout or "").strip().splitlines()) if l.startswith("{")), "")
    try:
        return json.loads(last)
    except ValueError:      # stderr could hold page text in a crash trace, so it is not copied into the message
        return {"ok": False, "kind": "setup" if r.returncode == 3 else "error",
                "error": f"The OneNote reader gave no answer (exit code {r.returncode})."}


def _run_onenote_job(queue, job):
    """Read OneNote pages one at a time (read-only), in order. A sign-in page leaves the job waiting for the teacher; a
    page that differs fails only its own item. Cancel takes effect between pages. Page text goes to the sidecar in the
    assignment's own Assessment folder."""
    req = queue.request_of(job)["request"]
    urls = req.get("urls") or [req["url"]]
    while not queue.cancel_requested(job["id"]):
        nxt = queue.next_item(job["id"])
        if not nxt:
            return
        k = 0 if nxt["key"] == "collect" else int(nxt["key"][1:]) - 1
        out = ONENOTE_RUNNER(urls[k])
        kind = out.get("kind", "")
        if out.get("ok"):
            queue.item_finished(job, nxt["idx"], nxt["key"], "done", result={"collect": out})
        elif kind == "sign_in":
            raise jobs.NeedsSignIn(out.get("error", "Sign in to Microsoft in the Chrome window, then resume."))
        elif kind in ("busy", "setup", "blocked"):
            raise jobs.JobFailed(out.get("error", "The OneNote reader couldn't start."))
        else:
            queue.item_finished(job, nxt["idx"], nxt["key"], "failed", error=str(out.get("error", "Failed"))[:300],
                                result={"collect": {k_: out[k_] for k_ in ("kind", "error", "log") if k_ in out}})


def enqueue_onenote_job(body):
    if QUEUE is None:
        raise RuntimeError("The job worker isn't running.")
    aid = str(body.get("assignment", ""))
    rec = load_assignment_record(aid)            # student work is stored with an assignment, so it must be saved first
    rel, _ = session_folder(aid, rec)
    raw = body.get("urls")
    many = isinstance(raw, list)
    urls = [str(u).strip() for u in raw] if many else [str(body.get("url", "")).strip()]
    urls = list(dict.fromkeys(u for u in urls if u)) if many else urls
    if not urls or len(urls) > 40:
        raise ValueError("Give between 1 and 40 page addresses.")
    try:
        for u in urls:
            onenote_read.check_url(u)
    except teams_read.ReadError as e:
        raise ValueError(str(e))
    if any(j["state"] in ("queued", "running", "waiting_for_sign_in") for j in QUEUE.list_for(aid, 20) if j["type"] == "onenote_read"):
        raise ValueError("A OneNote read for this assignment is already queued, running or waiting for you to sign in.")
    if many and len(urls) > 1:
        return QUEUE.enqueue("onenote_read", aid, rel, {"urls": [onenote_read.read_only(u) for u in urls]},
                             [{"key": f"p{i + 1}", "work_sha": ""} for i in range(len(urls))])
    return QUEUE.enqueue("onenote_read", aid, rel, {"url": onenote_read.read_only(urls[0])}, [{"key": "collect", "work_sha": ""}])


ONENOTE_RUNNER = onenote_runner


def browser_collection_runner(req, item, script, label, acknowledge=False):
    """Run a read-only collection worker in one Chrome session. item(msg) is called per student.
    Returns {} on success or {'kind', 'error'}. Tests replace this function. Page text is passed to item() only."""
    if os.environ.get("SF_FORBID_BROWSER"):
        return {"kind": "setup", "error": "Browser use is switched off (SF_FORBID_BROWSER is set)."}
    py = str(TOOLS_PYTHON) if TOOLS_PYTHON.exists() else sys.executable
    proc = subprocess.Popen([py, str(HERE / script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    timer = {"t": None}
    def arm():
        if timer["t"]:
            timer["t"].cancel()
        timer["t"] = threading.Timer(900, proc.kill); timer["t"].daemon = True; timer["t"].start()
    try:
        arm()
        proc.stdin.write(json.dumps({**req, **({"acknowledge": True} if acknowledge else {})}) + "\n"); proc.stdin.flush()
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            arm()
            if "item" in msg:
                try:
                    item(msg["item"])
                except jobs.JobCancelled:
                    if acknowledge:
                        proc.stdin.write('stop\n'); proc.stdin.flush()
                        try:
                            proc.wait(timeout=30)  # allow panel/context cleanup; the child cannot start another student
                        except subprocess.TimeoutExpired:
                            proc.kill()
                    raise
                if acknowledge:
                    proc.stdin.write('continue\n'); proc.stdin.flush()
            elif "ok" in msg:
                return {} if msg["ok"] else {"kind": msg.get("kind", "error"), "error": msg.get("error", "The class reader failed.")}
        return {"kind": "error", "error": "The " + label + " reader stopped without finishing."}
    finally:
        if timer["t"]:
            timer["t"].cancel()
        if proc.poll() is None:
            proc.kill()
        proc.wait(); proc.stdin.close(); proc.stdout.close()


def enqueue_attachment_job(body):
    """Collect only confirmed Course Hub identities, bound to the saved Teams destination."""
    if QUEUE is None:
        raise RuntimeError('The job worker is not running.')
    aid = str(body.get('assignment',''))
    rec = load_assignment_record(aid)
    destination = teams_destination(rec)
    roster = roster_for((rec.get('course') or {}).get('name',''), str(rec.get('term','')).replace('Q',''))
    by_id = {str(s['id']):s for s in roster}
    wanted = body.get('students')
    if not isinstance(wanted,list) or not 1 <= len(wanted) <= 60:
        raise ValueError('Choose between 1 and 60 matched students.')
    students,seen = [],set()
    for entry in wanted:
        sid = str(entry.get('student_id','')) if isinstance(entry,dict) else ''
        if sid not in by_id or sid in seen:
            raise ValueError('Every student must match the saved course roster exactly once.')
        seen.add(sid); s=by_id[sid]
        if not s.get('first') or not s.get('last') or sum(1 for other in roster if (other.get('first','').strip().casefold(), other.get('last','').strip().casefold()) == (s['first'].strip().casefold(), s['last'].strip().casefold())) != 1:
            raise ValueError('The roster name is missing or shared by more than one student. Verify this student in Teams manually.')
        students.append({'student_id':sid,'name':(s['first']+' '+s['last']).strip(),'target_name':s['last']+', '+s['first']})
    if any(j['state'] in ('queued','running','waiting_for_sign_in') for j in QUEUE.list_for(aid,50) if j['type']=='attachment_collect'):
        raise ValueError('An attachment collection is already active. Reopen its results or stop it first.')
    reuse = str(body.get('reuse_job',''))
    if reuse:
        previous = QUEUE.get(reuse)
        if previous['assignment'] != aid or previous['type'] != 'attachment_collect' or previous['state'] in ('queued','running','waiting_for_sign_in'):
            raise ValueError('Only a finished attachment collection for this assignment can be reused.')
        side = QUEUE.request_of(previous)
        if {k:side['request'].get(k) for k in destination} != destination:
            raise ValueError('The saved Teams destination changed. Collect again without reusing results.')
        results=side.get('results',{})
        for st in students:
            old=(results.get(st['student_id']) or {}).get('attachments') or {}
            if old.get('source') == destination['source'] and old.get('student_id') == st['student_id']:
                st['previous']=old.get('attachments') or []
                st['previous_submission']=old.get('submission_id')
    rel,_ = session_folder(aid,rec)
    return QUEUE.enqueue('attachment_collect',aid,rel,{**destination,'students':students},[{'key':s['student_id'],'work_sha':''} for s in students])


def _run_attachment_job(queue, job):
    req = queue.request_of(job)['request']
    if teams_destination(load_assignment_record(job['assignment'])) != {k:req[k] for k in ('class','title','source')}:
        raise jobs.JobFailed('The Teams destination changed. Start a new collection.')
    claimed = {}
    while not queue.cancel_requested(job['id']):
        nxt=queue.next_item(job['id'])
        if not nxt:break
        claimed[nxt['key']]=nxt['idx']
    if not claimed:return
    def item(msg):
        sid=msg.get('student_id')
        if sid not in claimed:return
        idx=claimed.pop(sid)
        if msg.get('error'):
            queue.item_finished(job,idx,sid,'failed',error='The attachment panel could not be verified. Open Teams to check this student.',result={'attachments':msg})
        elif msg.get('source') == req['source']:
            queue.item_finished(job,idx,sid,'done',result={'attachments':msg})
        else:
            queue.item_finished(job,idx,sid,'failed',error='The collected assignment identity did not match.')
        if queue.cancel_requested(job['id']):
            raise jobs.JobCancelled('Collection stopped after the current student. Finished results remain available.')
    run={**req,'students':[s for s in req['students'] if s['student_id'] in claimed]}
    err=ATTACHMENT_RUNNER(run,item)
    if err.get('kind')=='sign_in':raise jobs.NeedsSignIn('Sign in to Microsoft in the app Chrome window, then resume collection.')
    if err:raise jobs.JobFailed(err.get('error','Attachment collection could not finish.'))
    for sid,idx in claimed.items():
        queue.item_finished(job,idx,sid,'failed',error='No collection result was returned. Retry this student; no missing-work conclusion was made.')


ATTACHMENT_RUNNER = lambda req,item: browser_collection_runner(req,item,'attachment_collect.py','Attachment',acknowledge=True)


def onenote_class_runner(req, item):
    return browser_collection_runner(req, item, 'onenote_class.py', 'OneNote class')


ONENOTE_CLASS_RUNNER = onenote_class_runner


def _run_onenote_class_job(queue, job):
    """One browser session for every student still queued: titles are tried per student; each student is recorded as it
    finishes (found -> done with the page text in the sidecar; not found -> failed with how many titles were tried)."""
    req = queue.request_of(job)["request"]
    students = {s["key"]: s["name"] for s in req["students"]}
    claimed = {}
    while not queue.cancel_requested(job["id"]):
        nxt = queue.next_item(job["id"])
        if not nxt:
            break
        claimed[nxt["key"]] = nxt["idx"]
    if not claimed:
        return
    def item(msg):
        key = msg.get("key")
        if key not in claimed:
            return
        if msg.get("found"):
            out = dict(msg["page"]); out.update({"ok": True, "title": msg["title"], "tried": msg["tried"]})
            queue.item_finished(job, claimed.pop(key), key, "done", result={"collect": out})
        else:
            how = ("a matching page is listed but it is empty or couldn't be read (open it in OneNote)" if msg.get("unread") == "unreadable" else
                   "a matching page is listed but it didn't pass the identity check (open it in OneNote)" if msg.get("unread") == "mismatch" else
                   f"no matching page among the {len(msg.get('pages') or [])} listed") if msg.get("listed") else f"no page found ({msg.get('tried', 0)} titles tried)"
            if msg.get("why"):
                how += " (" + "; ".join(msg["why"]) + ")"
            queue.item_finished(job, claimed.pop(key), key, "failed", error=f"{students.get(key, key)}: {how}",
                                result={"collect": {"kind": "not_found", "tried": msg.get("tried", 0), "pages": msg.get("pages") or [], "unread": msg.get("unread") or "", "why": msg.get("why") or []}})
    run = {"base": req["base"], "titles": req["titles"], "sections": req["sections"],
           "students": [{"key": k, "name": students[k]} for k in claimed]}
    err = ONENOTE_CLASS_RUNNER(run, item)
    if err.get("kind") == "sign_in":
        raise jobs.NeedsSignIn(err.get("error", "Sign in to Microsoft in the Chrome window, then resume."))
    if err:
        raise jobs.JobFailed(err.get("error", "The OneNote class reader couldn't finish."))


def enqueue_onenote_class_job(body):
    """body: assignment, base (any page address of the class notebook), titles [page titles to try], sections, students [{name}]."""
    if QUEUE is None:
        raise RuntimeError("The job worker isn't running.")
    aid = str(body.get("assignment", ""))
    rec = load_assignment_record(aid)
    rel, _ = session_folder(aid, rec)
    base = str(body.get("base", "")).strip()
    try:
        onenote_read.check_url(base)
        onenote_class.page_url(base, "A B", "Homework", "T")       # the address must carry a notebook id
    except teams_read.ReadError as e:
        raise ValueError(str(e))
    titles = [" ".join(str(t).split())[:120] for t in (body.get("titles") or []) if str(t).strip()][:40]
    if not titles:
        titles = onenote_class.candidate_titles(rec.get("title", ""))[:40]     # from the saved assignment title
    sections = [" ".join(str(s).split())[:60] for s in (body.get("sections") or ["Homework"]) if str(s).strip()][:4]
    names = list(dict.fromkeys(" ".join(str((s or {}).get("name", "")).split()) for s in (body.get("students") or []) if isinstance(s, dict)))
    names = [n for n in names if n][:60]
    if not (titles and sections and names):
        raise ValueError("Give at least one page title, one section and one student.")
    if any(j["state"] in ("queued", "running", "waiting_for_sign_in") for j in QUEUE.list_for(aid, 20) if j["type"] in ("onenote_read", "onenote_class")):
        raise ValueError("A OneNote read for this assignment is already queued, running or waiting for you to sign in.")
    students = [{"key": f"s{i + 1}", "name": n} for i, n in enumerate(names)]
    return QUEUE.enqueue("onenote_class", aid, rel, {"base": onenote_read.read_only(base), "titles": titles, "sections": sections, "students": students},
                         [{"key": s["key"], "work_sha": ""} for s in students])


def csv_submission(rec):
    """True when the saved design says students submit through Microsoft Forms and/or SharePoint (work arrives as a table)."""
    return (((rec.get("design") or {}).get("submission") or {}).get("type")) in csv_submissions.TYPES


def csv_folder(aid, create=False):
    """The assignment's fixed folder for Forms / SharePoint exports: <its Assessment folder>/csv. create=True makes it and
    pins the Assessment folder in the session index, so renaming the assignment later never moves it."""
    rec = load_assignment_record(aid)
    with _save_lock:
        rel, d = session_folder(aid, rec)
        f = d / csv_submissions.FOLDER
        if create:
            f.mkdir(parents=True, exist_ok=True)
            idx = _read_json(SESSION_INDEX, {})
            if idx.get(aid) != rel:
                idx[aid] = rel
                _atomic_write_json(SESSION_INDEX, idx)
    return rec, rel, f


def csv_folder_view(aid, create=False):
    rec, rel, f = csv_folder(aid, create)
    return {"path": str(f), "rel": rel + "/" + csv_submissions.FOLDER, "exists": f.is_dir(), "submission": csv_submission(rec),
            "files": csv_submissions.listing(f)}


def open_csv_folder(aid):
    """Make the folder if needed and show it in Finder (this Mac only)."""
    v = csv_folder_view(aid, create=True)
    if not os.environ.get("SF_FORBID_BROWSER") and sys.platform == "darwin":
        subprocess.run(["open", v["path"]], check=False, timeout=10)
        v["opened"] = True
    return v


def _run_csv_collect_job(queue, job):
    """The rows were read and matched when the job was queued (the files are local); this records one result per student,
    in the same shape the OneNote class reader gives, so the Collect dialog shows and imports them the same way."""
    side = queue.request_of(job)
    entries = {e["key"]: e for e in side["request"]["entries"]}
    notes = side["request"].get("notes") or []
    while not queue.cancel_requested(job["id"]):
        nxt = queue.next_item(job["id"])
        if not nxt:
            break
        e = entries.get(nxt["key"])
        if not e:
            queue.item_finished(job, nxt["idx"], nxt["key"], "failed", error="This row is missing from the job.")
            continue
        queue.item_finished(job, nxt["idx"], nxt["key"], "done", result={"collect": {
            "kind": "csv", "source": {"student_hint": e["name"], "typed_name": e["typed_name"], "files": e["sources"]},
            "page": {"text": e["work"], "chars": len(e["work"])}, "match": e["match"], "reason": e["reason"],
            "points": e["points"], "file_notes": notes, "non_text_counts": {}}})


def enqueue_csv_collect_job(body):
    """body: assignment, students [{id, first, last}] (the class list the page has loaded). Reads every .csv/.xlsx in the
    assignment's csv folder now, matches rows to that class list, and queues one item per student."""
    if QUEUE is None:
        raise RuntimeError("The job worker isn't running.")
    aid = str(body.get("assignment", ""))
    rec, rel, folder = csv_folder(aid, create=True)
    roster = [{"id": str(s.get("id", "")), "first": " ".join(str(s.get("first", "")).split()), "last": " ".join(str(s.get("last", "")).split())}
              for s in (body.get("students") or []) if isinstance(s, dict) and str(s.get("id", "")).strip()][:200]
    if not roster:
        raise ValueError("Load the Course Hub class list first: rows are matched to it.")
    if not csv_submissions.folder_files(folder):
        raise ValueError(f"There is no .csv or .xlsx file in this assignment's CSV folder yet ({folder}). Download the Forms "
                         "or SharePoint responses and save the file there, then read the folder again.")
    if any(j["state"] in ("queued", "running") for j in QUEUE.list_for(aid, 20) if j["type"] == "csv_collect"):
        raise ValueError("The CSV folder for this assignment is already being read.")
    got = csv_submissions.read_folder(folder, roster, read_xlsx)
    notes = got["notes"] + [f"{f['name']}: {n}" for f in got["files"] for n in f["notes"]]
    if not got["entries"]:
        raise ValueError("No student answers were found in the CSV folder." + (" " + " ".join(notes) if notes else ""))
    entries = [{**e, "key": f"r{i + 1}"} for i, e in enumerate(got["entries"])]
    files = [{k: f[k] for k in ("name", "source", "students")} for f in got["files"]]
    return QUEUE.enqueue("csv_collect", aid, rel, {"entries": entries, "notes": notes[:40], "files": files},
                         [{"key": e["key"], "work_sha": e["sha"]} for e in entries])


def myschool_approved(aid, student_id):
    rows = [s for s in approved_for_posting(aid, destination="myschool_pilot") if s["student_id"] == student_id]
    if len(rows) != 1:
        raise ValueError("Save and review this student first. The server must find exactly one current approval.")
    st = rows[0]
    myschool_post.level_code(st["level"])
    if not st["myschool_comment"].strip():
        raise ValueError("Review a separate MySchool comment before posting.")
    return st


def _run_myschool_job(queue, job):
    req = queue.request_of(job)["request"]
    nxt = queue.next_item(job["id"])
    if not nxt:
        return
    def current():
        st = myschool_approved(job["assignment"], req["student_id"])
        if myschool_post.digest(st) != req["approval_sha"]:
            raise myschool_post.PilotError("The reviewed values changed. Create a fresh preview; nothing was saved.")
        if queue.get(job["id"]).get("cancel"):
            raise myschool_post.PilotError("The job was cancelled before Save.")
        return st
    @contextlib.contextmanager
    def authorize():
        with _save_lock:
            current()
            yield
    try:
        current()
        out = MYSCHOOL_RUNNER(req, authorize)
        if req["op"] == "inspect":
            out.update(approval_sha=req["approval_sha"], student_id=req["student_id"],
                       target_name=req["target_name"], title=req["title"], course=req["course"], url=req["url"],
                       codes=req["codes"], comment=req["comment"], mark_graded=req["mark_graded"])
        queue.item_finished(job, nxt["idx"], nxt["key"], "done", result={"myschool":out})
    except Exception as e:
        # Only our fixed messages enter the journal. No browser exceptions or page text.
        safe = str(e) if isinstance(e, (myschool_post.PilotError, ValueError)) else "MySchool pilot failed. Check MySchool before retrying a save."
        queue.item_finished(job, nxt["idx"], nxt["key"], "failed", error=safe[:300])


def _run_myschool_read_job(queue, job):
    req = queue.request_of(job)["request"]
    nxt = queue.next_item(job["id"])
    if not nxt:
        return
    try:
        out = MYSCHOOL_RUNNER(req, contextlib.nullcontext)
        queue.item_finished(job, nxt["idx"], nxt["key"], "done", result={"myschool": out})
    except Exception as e:
        safe = str(e) if isinstance(e, (myschool_post.PilotError, ValueError)) else "MySchool could not be read. Check the address and try again."
        queue.item_finished(job, nxt["idx"], nxt["key"], "failed", error=safe[:300])


def myschool_runner(req, authorize):
    return browser_pilot_runner(req, authorize, 'myschool_post.py', myschool_post.PilotError, 'MySchool')


def browser_pilot_runner(req, authorize, script, error_type, label, write_timeout=40, on_progress=None):
    """Use the tools Python. The child asks permission immediately before edits/Save;
    the parent holds the approval lock until read-back finishes. No page data is logged."""
    if os.environ.get("SF_FORBID_BROWSER"):
        raise error_type("Browser use is switched off for tests.")
    py = str(TOOLS_PYTHON) if TOOLS_PYTHON.exists() else sys.executable
    proc = subprocess.Popen([py, str(HERE / script)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    timer = threading.Timer(180, proc.kill); timer.daemon = True; timer.start()
    gate = None
    try:
        proc.stdin.write(json.dumps(req) + "\n"); proc.stdin.flush()
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("authorize") is True:
                if gate is not None:
                    raise error_type("Repeated posting authorization refused.")
                candidate = authorize(); candidate.__enter__(); gate = candidate
                timer.cancel(); timer = threading.Timer(write_timeout, proc.kill); timer.daemon = True; timer.start()
                proc.stdin.write("allow\n"); proc.stdin.flush()
            elif "progress" in msg and on_progress is not None:
                on_progress(msg["progress"])
            elif "ok" in msg:
                if not msg["ok"]:
                    raise error_type(msg.get("error", label + " pilot failed."))
                return msg["result"]
        raise error_type(label + " did not return a verified result. Check the destination before retrying.")
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        if gate is not None:
            gate.__exit__(None, None, None)
        proc.stdin.close(); proc.stdout.close()


MYSCHOOL_RUNNER = myschool_runner


def enqueue_myschool_job(body):
    if QUEUE is None:
        raise ValueError("The job worker is not running.")
    aid = str(body.get("assignment", ""))
    rec = load_assignment_record(aid)
    rel, _ = session_folder(aid, rec)
    op = body.get("op")
    if op == "read":     # just the address: read MySchool's own title and course for it (nothing is changed)
        req = {"op": "read", "url": myschool_post.canonical_url(body.get("url", ""))}
        with _save_lock:
            if any(j["type"].startswith("myschool_") and j["state"] in ("queued", "running", "waiting_for_sign_in") for j in QUEUE.list_for(aid)):
                raise ValueError("A MySchool job is already active for this assignment.")
            return QUEUE.enqueue("myschool_read", aid, rel, req, [{"key": "myschool", "work_sha": ""}])
    if op not in ("inspect", "save"):
        raise ValueError("Choose preview or save.")
    if op == "inspect":
        sid = str(body.get("student_id", ""))
        st = myschool_approved(aid, sid)
        req = {"op":op, "student_id":sid, "approval_sha":myschool_post.digest(st),
               "url":myschool_post.canonical_url(body.get("url", "")), "title":str(body.get("title", "")).strip(),
               "course":str(body.get("course", "")).strip(), "target_name":str(body.get("target_name", "")).strip(),
               "codes":(myschool_post.parse_codes(body["codes"]) if body.get("codes") else [myschool_post.level_code(st["level"])]),
               "comment":st["myschool_comment"],
               "mark_graded":body.get("mark_graded") is True}
        if not all(req[k] for k in ("title", "course", "target_name")):
            raise ValueError("Enter the exact MySchool title, course and student name.")
    else:
        if body.get("confirm") is not True:
            raise ValueError("Confirm the exact destination, level and comment before saving.")
        pid = str(body.get("preview_id", ""))
        if not JOB_ID.fullmatch(pid):
            raise ValueError("Create a fresh MySchool preview first.")
        preview_job = QUEUE.get(pid, with_results=True)
        if preview_job["type"] != "myschool_inspect" or preview_job["assignment"] != aid or preview_job["state"] != "completed":
            raise ValueError("The preview does not belong to this assignment or did not complete.")
        preview = next((d["myschool"] for d in preview_job.get("drafts",[]) if "myschool" in d), None)
        if not preview or time.time() - preview["read_at"] > 600:
            raise ValueError("The preview expired. Read MySchool again.")
        st = myschool_approved(aid, preview["student_id"])
        if myschool_post.digest(st) != preview["approval_sha"]:
            raise ValueError("The approval changed. Create a fresh preview.")
        req = {k:preview[k] for k in ("student_id", "approval_sha", "url", "title", "course", "target_name", "codes", "comment", "mark_graded")}
        req.update(op="save", preview=preview)
    with _save_lock:
        if any(j["type"].startswith("myschool_") and j["state"] in ("queued","running","waiting_for_sign_in") for j in QUEUE.list_for(aid)):
            raise ValueError("A MySchool pilot job is already active for this assignment.")
        if op == "save":
            claims_path = APP_DATA / "myschool-preview-claims.json"
            claims = _read_json(claims_path, {})
            if pid in claims:
                raise ValueError("This preview was already used for Save. Check its job result or create a fresh preview.")
            claims[pid] = datetime.now().astimezone().isoformat(timespec="seconds")
            _atomic_write_json(claims_path, claims)
        return QUEUE.enqueue("myschool_"+op, aid, rel, req, [{"key":"myschool", "work_sha":""}])


def teams_approved(aid, sid):
    rows = [s for s in approved_for_posting(aid, destination='teams_pilot') if s['student_id'] == sid]
    if len(rows) != 1 or not rows[0]['feedback'].strip():
        raise ValueError('Choose one saved, reviewed student with feedback.')
    return rows[0]


def teams_destination(rec):
    t = rec.get('teams') or {}
    source = t.get('source') or {}
    if not t.get('className') or not t.get('title') or any(not re.fullmatch(r'[0-9a-f-]{36}', source.get(k, '')) for k in ('class_id', 'assignment_id')):
        raise ValueError('Read this assignment from Teams and save it before using the posting pilot.')
    return {'class':t['className'], 'title':t['title'], 'source':{k:source[k] for k in ('class_id','assignment_id')}}


# After the authorization the Teams step types the feedback, clicks Return and then reopens the roster to read it back. That
# takes longer than the MySchool step (the first real post ran about 55 s), so it gets more time before the child is killed.
TEAMS_POST_RUNNER = lambda req, authorize: browser_pilot_runner(req, authorize, 'teams_post.py', teams_post.PilotError, 'Teams', write_timeout=150)


def _run_teams_post_job(queue, job):
    req = queue.request_of(job)['request']; nxt = queue.next_item(job['id'])
    if not nxt:
        return
    def current():
        st = teams_approved(job['assignment'], req['student_id'])
        if teams_post.digest(st) != req['approval_sha'] or teams_destination(load_assignment_record(job['assignment'])) != req['destination']:
            raise teams_post.PilotError('The approval or Teams destination changed. Create a fresh preview.')
        if queue.cancel_requested(job['id']):
            raise teams_post.PilotError('The job was cancelled before posting.')
    @contextlib.contextmanager
    def authorize():
        with _save_lock:
            current()
            yield
    try:
        current(); out = TEAMS_POST_RUNNER(req, authorize)
        if req['op'] == 'inspect':
            out.update({k:req[k] for k in ('student_id','approval_sha','destination','class','title','source','target_name','feedback')})
        queue.item_finished(job, nxt['idx'], nxt['key'], 'done', result={'teams_post':out})
    except Exception as e:
        message = str(e) if isinstance(e, (teams_post.PilotError, ValueError)) else 'Teams pilot stopped. Check Teams before retrying.'
        queue.item_finished(job, nxt['idx'], nxt['key'], 'failed', error=message[:300])


def _bd(st):
    """What a MySchool preview is bound to: the student's approved values, not their posting ticks (a Teams post must not void it)."""
    return myschool_post.digest({k: st.get(k, '') for k in ('student_id', 'name', 'level', 'feedback', 'myschool_comment')})


def _not_attempted(why, reported):
    """What to tell for a student the run never reached. If an earlier student was already reported, the run's own error text is about
    THAT student (it may say a post 'may have run'), so it is not repeated here as if it were about this one."""
    if any(k != '@assignment' for k in reported):
        return 'Not attempted: the run stopped at an earlier student. Nothing was done for this one; check that earlier student first.'
    return why or 'Not attempted: the run stopped before this student.'


def _run_myschool_batch_job(queue, job):
    """One Chrome session for one student or the whole class on MySchool (myschool_batch.py). Mirrors the Teams batch: each student is
    judged on their own and a save needs that student's approval to be current at the moment of writing."""
    aid = job['assignment']
    req = queue.request_of(job)['request']
    by = {s['student_id']: s for s in req['students']}
    idx = {i['key']: i['idx'] for i in job['items']}
    reported = set()
    def current(sid):
        rows = [r for r in approved_for_posting(aid, destination='myschool_pilot') if r['student_id'] == sid]
        if len(rows) != 1 or _bd(rows[0]) != by[sid]['approval_sha']:
            raise myschool_post.PilotError('The approval changed. Nothing was saved. Read MySchool again.')
        if queue.cancel_requested(job['id']):
            raise myschool_post.PilotError('The job was cancelled before saving. Nothing was saved.')
    def header(h):
        if '@assignment' in idx and '@assignment' not in reported:
            reported.add('@assignment')
            queue.item_finished(job, idx['@assignment'], '@assignment', 'done', result={'myschool_batch': h})
    def item(it):
        sid = it['student_id']
        if sid in reported or sid not in idx:
            return
        reported.add(sid)
        if it.get('error'):
            return queue.item_finished(job, idx[sid], sid, 'failed', error=it['error'][:300])
        out = dict(it); out['approval_sha'] = by[sid]['approval_sha']
        queue.item_finished(job, idx[sid], sid, 'done', result={'myschool_batch': out})
    why = MYSCHOOL_BATCH_RUNNER(req, current, item, job['id'], queue, header)
    for key, i in idx.items():
        if key not in reported:
            queue.item_finished(job, i, key, 'failed', error=_not_attempted(why, reported)[:300])


def enqueue_myschool_batch_job(body):
    """op: read (the assignment's own title/course and its students), inspect (preview the selected students) or save.
    Only the MySchool address is required; the title and course are read from the page. A save needs a completed inspect job."""
    if QUEUE is None:
        raise ValueError('The job worker is not running.')
    aid = str(body.get('assignment', '')); rec = load_assignment_record(aid); rel, _ = session_folder(aid, rec)
    op = body.get('op')
    if op not in ('read', 'inspect', 'save'):
        raise ValueError('Choose read, preview or save.')
    url = myschool_post.canonical_url(body.get('url', ''))
    title, course = str(body.get('title', '')).strip()[:300], str(body.get('course', '')).strip()[:200]
    graded = body.get('mark_graded') is True
    pid, entries = '', []
    def approved_row(sid):
        rows = [r for r in approved_for_posting(aid, destination='myschool_pilot') if r['student_id'] == sid]
        if len(rows) != 1:
            raise ValueError('Review and save every selected student first. The server must find a current approval for each.')
        if not rows[0]['myschool_comment'].strip():
            raise ValueError('A selected student has no MySchool comment. Review one first.')
        return rows[0]
    if op == 'read':
        req = {'mode': 'read', 'url': url, 'students': []}
        items = [{'key': '@assignment', 'work_sha': ''}]
    elif op == 'inspect':
        for x in [x for x in (body.get('students') or []) if isinstance(x, dict)][:60]:
            sid = str(x.get('student_id', '')); st = approved_row(sid)
            typed = str(x.get('levels', '')).strip()
            codes = myschool_post.parse_codes(typed) if typed else [myschool_post.level_code(st['level'])]
            entries.append({'student_id': sid, 'wanted': [st['name']], 'codes': codes, 'comment': st['myschool_comment'], 'approval_sha': _bd(st)})
        if not entries:
            raise ValueError('Choose at least one student.')
        req = {'mode': 'inspect', 'url': url, 'title': title, 'course': course, 'mark_graded': graded, 'students': entries}
        items = [{'key': '@assignment', 'work_sha': ''}] + [{'key': e['student_id'], 'work_sha': ''} for e in entries]
    else:
        if body.get('confirm') is not True:
            raise ValueError('Confirm the exact assignment, students, levels and comments before saving.')
        pid = str(body.get('preview_id', ''))
        if not JOB_ID.fullmatch(pid):
            raise ValueError('Read MySchool for these students first.')
        pj = QUEUE.get(pid, with_results=True)
        if pj['assignment'] != aid or pj['type'] != 'myschool_batch_inspect' or pj['state'] != 'completed':
            raise ValueError('This is not a completed MySchool preview for this assignment.')
        prev_req = QUEUE.request_of(pj)['request']
        if prev_req['url'] != url:
            raise ValueError('The MySchool address changed since the preview. Read MySchool again.')
        previews = {d['key']: d['myschool_batch'] for d in pj.get('drafts', []) if 'myschool_batch' in d}
        for x in [x for x in (body.get('students') or []) if isinstance(x, dict)][:60]:
            sid = str(x.get('student_id', '')); pv = previews.get(sid)
            if not pv or 'desired' not in pv:
                raise ValueError('A student has no usable preview. Read MySchool again.')
            if time.time() - pv['read_at'] > 900:
                raise ValueError('The MySchool preview expired. Read MySchool again.')
            st = approved_row(sid)
            if pv['approval_sha'] != _bd(st):
                raise ValueError('An approval changed since the preview. Read MySchool again.')
            entries.append({'student_id': sid, 'comment': st['myschool_comment'], 'approval_sha': pv['approval_sha'], 'preview': pv})
        if not entries:
            raise ValueError('Choose at least one student.')
        req = {'mode': 'save', 'url': url, 'mark_graded': bool(prev_req.get('mark_graded')), 'students': entries}
        items = [{'key': e['student_id'], 'work_sha': ''} for e in entries]
    with _save_lock:
        if any(j['type'].startswith(('myschool_', 'teams_post_', 'teams_batch_')) and j['state'] in ('queued', 'running', 'waiting_for_sign_in') for j in QUEUE.list_for(aid)):
            raise ValueError('A posting job is already active for this assignment.')
        if op == 'save':
            path = APP_DATA / 'myschool-preview-claims.json'; claims = _read_json(path, {})
            keys = [pid + ':' + e['student_id'] for e in entries]
            if any(k in claims for k in keys):
                raise ValueError('A preview was already used for saving. Read MySchool again.')
            for k in keys:
                claims[k] = datetime.now().astimezone().isoformat(timespec='seconds')
            _atomic_write_json(path, claims)
        return QUEUE.enqueue('myschool_batch_' + op, aid, rel, req, items)


def _run_teams_batch_job(queue, job):
    """One Chrome session for one student or the whole class (teams_batch.py). Each student is judged on their own: a read-only
    preview, a dry run, or a post that needs that student's approval to be current at the moment of writing."""
    aid = job['assignment']
    req = queue.request_of(job)['request']
    by = {s['student_id']: s for s in req['students']}
    idx = {i['key']: i['idx'] for i in job['items']}
    mode, reported = req['mode'], set()
    def current(sid):
        st = teams_approved(aid, sid)
        if teams_post.digest(st) != by[sid]['approval_sha'] or teams_destination(load_assignment_record(aid)) != req['destination']:
            raise teams_post.PilotError('The approval or Teams destination changed. Nothing was posted. Read Teams again.')
        if queue.cancel_requested(job['id']):
            raise teams_post.PilotError('The job was cancelled before posting. Nothing was posted.')
    def item(it):
        sid = it['student_id']
        if sid in reported or sid not in idx:
            return
        reported.add(sid)
        if it.get('error'):
            return queue.item_finished(job, idx[sid], sid, 'failed', error=it['error'][:300])
        out = {k: v for k, v in it.items() if k != 'student_id'}
        out.update(student_id=sid, approval_sha=by[sid]['approval_sha'], destination=req['destination'], target_name=by[sid]['target_name'], feedback=by[sid]['feedback'])
        queue.item_finished(job, idx[sid], sid, 'done', result={'teams_batch': out})
    final = TEAMS_BATCH_RUNNER(req, current, item, job['id'], queue)
    why = final if isinstance(final, str) else ''
    for sid, i in idx.items():                           # anything not reported was not attempted (an earlier problem, or the run ended)
        if sid not in reported:
            queue.item_finished(job, i, sid, 'failed', error=_not_attempted(why, reported)[:300])


def teams_batch_runner(req, current, item, jid, queue, script='teams_batch.py', header=None):
    """Run teams_batch.py in the tools Python. For a post the child asks permission once per student; the parent re-checks that
    student's approval under the save lock and holds the lock until the child reports that student. Returns an error text or ''."""
    if os.environ.get('SF_FORBID_BROWSER'):
        return 'Browser use is switched off for tests.'
    py = str(TOOLS_PYTHON) if TOOLS_PYTHON.exists() else sys.executable
    proc = subprocess.Popen([py, str(HERE / script)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    quiet = 240 if req['mode'] == 'save' else 150
    state = {'timer': None}
    def arm():
        if state['timer']:
            state['timer'].cancel()
        state['timer'] = threading.Timer(quiet, proc.kill); state['timer'].daemon = True; state['timer'].start()
    held, error = False, ''
    try:
        arm()
        proc.stdin.write(json.dumps({k: v for k, v in req.items() if k != 'destination'}) + '\n'); proc.stdin.flush()
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            arm()
            if 'authorize' in msg:
                _save_lock.acquire(); held = True
                try:
                    current(msg['authorize']); proc.stdin.write('allow\n')
                except Exception:
                    proc.stdin.write('deny\n')
                proc.stdin.flush()
            elif 'header' in msg:
                if header:
                    header(msg['header'])
            elif 'item' in msg:
                item(msg['item'])
                if held:
                    _save_lock.release(); held = False
            elif 'ok' in msg:
                if not msg['ok']:
                    error = msg.get('error', 'Teams batch failed.')
                return error
        return 'Teams did not finish. Check Teams before retrying.'
    finally:
        if state['timer']:
            state['timer'].cancel()
        if held:
            _save_lock.release()
        if proc.poll() is None:
            proc.kill()
        proc.wait(); proc.stdin.close(); proc.stdout.close()


TEAMS_BATCH_RUNNER = teams_batch_runner
MYSCHOOL_BATCH_RUNNER = lambda req, current, item, jid, queue, header: teams_batch_runner(req, current, item, jid, queue, script='myschool_batch.py', header=header)


def enqueue_teams_batch_job(body):
    """op: inspect (read-only preview), dry (opens each panel and checks Return, changes nothing) or save (post + Return).
    students: [{student_id, target_name}]. A save needs a completed inspect job (preview_id) and the teacher's confirmation."""
    if QUEUE is None:
        raise ValueError('The job worker is not running.')
    aid = str(body.get('assignment', '')); rec = load_assignment_record(aid)
    destination = teams_destination(rec); rel, _ = session_folder(aid, rec)
    op = body.get('op')
    if op not in ('inspect', 'dry', 'save'):
        raise ValueError('Choose preview, dry run or post.')
    asked = [x for x in (body.get('students') or []) if isinstance(x, dict)][:60]
    if not asked:
        raise ValueError('Choose at least one student.')
    entries, pid = [], ''
    if op == 'save':
        if body.get('confirm') is not True:
            raise ValueError('Confirm the exact students and feedback before Return.')
        pid = str(body.get('preview_id', ''))
        if not JOB_ID.fullmatch(pid):
            raise ValueError('Read Teams for these students first.')
        pj = QUEUE.get(pid, with_results=True)
        if pj['assignment'] != aid or pj['type'] != 'teams_batch_inspect' or pj['state'] != 'completed':
            raise ValueError('This is not a completed Teams preview for this assignment.')
        previews = {d['key']: d['teams_batch'] for d in pj.get('drafts', []) if 'teams_batch' in d}
        for x in asked:
            sid = str(x.get('student_id', ''))
            pv = previews.get(sid)
            if not pv or 'existing' not in pv or pv.get('skipped'):
                raise ValueError('A student has no usable preview. Read Teams again.')
            if time.time() - pv['read_at'] > 900:
                raise ValueError('The Teams preview expired. Read Teams again.')
            st = teams_approved(aid, sid)
            if pv['approval_sha'] != teams_post.digest(st) or pv['destination'] != destination:
                raise ValueError('An approval or the Teams destination changed. Read Teams again.')
            entries.append({'student_id': sid, 'target_name': pv['target_name'], 'feedback': st['feedback'], 'approval_sha': pv['approval_sha'], 'preview_existing': pv['existing']})
    else:
        for x in asked:
            sid = str(x.get('student_id', '')); name = str(x.get('target_name', '')).strip()
            if not name:
                raise ValueError('Every student needs the name Teams shows.')
            st = teams_approved(aid, sid)
            entries.append({'student_id': sid, 'target_name': name, 'feedback': st['feedback'], 'approval_sha': teams_post.digest(st), 'preview_existing': ''})
    req = {'mode': op, 'class': destination['class'], 'title': destination['title'], 'source': destination['source'], 'destination': destination, 'students': entries}
    with _save_lock:
        if any(j['type'].startswith(('teams_post_', 'teams_batch_')) and j['state'] in ('queued', 'running', 'waiting_for_sign_in') for j in QUEUE.list_for(aid)):
            raise ValueError('A Teams posting job is already active for this assignment.')
        if op == 'save':
            path = APP_DATA / 'teams-preview-claims.json'; claims = _read_json(path, {})
            keys = [pid + ':' + e['student_id'] for e in entries]
            if any(k in claims for k in keys):
                raise ValueError('A preview was already used for posting. Read Teams again.')
            for k in keys:
                claims[k] = True
            _atomic_write_json(path, claims)
        return QUEUE.enqueue('teams_batch_' + op, aid, rel, req, [{'key': e['student_id'], 'work_sha': ''} for e in entries])


TEAMS_CHAT_RUNNER = lambda req, current, item, jid, queue: teams_batch_runner(req, current, item, jid, queue, script='teams_chat.py')
CHAT_KINDS = ('marks', 'incomplete')   # "marks posted in MSM" / "assignment is not complete"


def _chat_sha(text):
    return hashlib.sha256(' '.join(str(text).split()).encode('utf-8')).hexdigest()


def _run_teams_chat_job(queue, job):
    """One Chrome session for the chat messages (teams_chat.py). Inspect only checks each chat can be opened to exactly that person; a
    send needs that student to still be a reviewed student and the message to be the one previewed, at the moment of sending."""
    aid = job['assignment']
    req = queue.request_of(job)['request']
    by = {s['student_id']: s for s in req['students']}
    idx = {i['key']: i['idx'] for i in job['items']}
    reported = set()
    def current(sid):
        if by[sid]['kind'] == 'marks':
            teams_approved(aid, sid)     # "not complete" goes to students with no review; the class list was checked when the job was queued
        if _chat_sha(by[sid]['message']) != by[sid]['message_sha']:
            raise teams_post.PilotError('The message changed. Nothing was sent. Preview again.')
        if queue.cancel_requested(job['id']):
            raise teams_post.PilotError('The job was cancelled before sending. Nothing was sent.')
    def item(it):
        sid = it['student_id']
        if sid in reported or sid not in idx:
            return
        reported.add(sid)
        if it.get('error'):
            return queue.item_finished(job, idx[sid], sid, 'failed', error=it['error'][:300])
        out = {k: v for k, v in it.items() if k != 'student_id'}
        out.update(student_id=sid, kind=by[sid]['kind'], target_name=by[sid]['target_name'], message_sha=by[sid]['message_sha'])
        queue.item_finished(job, idx[sid], sid, 'done', result={'teams_chat': out})
    final = TEAMS_CHAT_RUNNER(req, current, item, job['id'], queue)
    why = final if isinstance(final, str) else ''
    for sid, i in idx.items():
        if sid not in reported:
            queue.item_finished(job, i, sid, 'failed', error=_not_attempted(why, reported)[:300])


def enqueue_teams_chat_job(body):
    """op: inspect (opens each chat, types and sends nothing) or send. students: [{student_id, target_name, kind, message}].
    kind is 'marks' (marks are posted in MySchool) or 'incomplete' (the assignment is not complete). A send needs the teacher's confirmation."""
    if QUEUE is None:
        raise ValueError('The job worker is not running.')
    aid = str(body.get('assignment', '')); rec = load_assignment_record(aid); rel, _ = session_folder(aid, rec)
    op = body.get('op')
    if op not in ('inspect', 'send'):
        raise ValueError('Choose preview or send.')
    asked = [x for x in (body.get('students') or []) if isinstance(x, dict)][:60]
    if not asked:
        raise ValueError('Choose at least one student.')
    entries, seen, roster_ids = [], set(), None
    for x in asked:
        sid = str(x.get('student_id', '')); name = str(x.get('target_name', '')).strip(); kind = str(x.get('kind', ''))
        text = ' '.join(str(x.get('message', '')).split())
        if sid in seen:
            raise ValueError('A student is listed twice.')
        seen.add(sid)
        if kind not in CHAT_KINDS:
            raise ValueError('Choose a message type for every student.')
        if not name:
            raise ValueError('Every student needs the name Teams shows.')
        if not text or len(text) > 1500:
            raise ValueError('Every message needs text, up to 1500 characters.')
        try:
            teams_approved(aid, sid)    # "marks posted" goes only to reviewed students
        except ValueError:
            if kind != 'incomplete':
                raise
            # "not complete" also goes to students who never submitted: they have no review, so they must be on this course's class list
            if roster_ids is None:
                roster_ids = {str(s['id']) for s in roster_for((rec.get('course') or {}).get('name', ''), str(rec.get('term', '')).replace('Q', ''))}
            if sid not in roster_ids:
                raise ValueError('Choose a reviewed student, or a student on this course\'s class list.') from None
        entries.append({'student_id': sid, 'target_name': name, 'kind': kind, 'message': text, 'message_sha': _chat_sha(text)})
    # A send needs only the teacher's confirmation of the exact students and messages (shown in the app). The browser run checks each
    # chat's recipient right before typing and stops at the first problem; the separate "inspect" preview is optional.
    if op == 'send' and body.get('confirm') is not True:
        raise ValueError('Confirm the exact students and messages before sending.')
    req = {'mode': op, 'students': entries}
    with _save_lock:
        if any(j['type'].startswith(('teams_post_', 'teams_batch_', 'teams_chat_')) and j['state'] in ('queued', 'running', 'waiting_for_sign_in') for j in QUEUE.list_for(aid)):
            raise ValueError('A Teams job is already active for this assignment.')
        return QUEUE.enqueue('teams_chat_' + op, aid, rel, req, [{'key': e['student_id'], 'work_sha': ''} for e in entries])


def enqueue_teams_post_job(body):
    if QUEUE is None:
        raise ValueError('The job worker is not running.')
    aid = str(body.get('assignment', '')); rec = load_assignment_record(aid)
    destination = teams_destination(rec); rel, _ = session_folder(aid, rec)
    op = body.get('op')
    if op == 'inspect':
        st = teams_approved(aid, str(body.get('student_id', '')))
        name = str(body.get('target_name', '')).strip()
        if not name:
            raise ValueError('Confirm the exact Teams roster name before previewing.')
        req = dict(destination, op=op, destination=destination, student_id=st['student_id'], approval_sha=teams_post.digest(st), target_name=name, feedback=st['feedback'])
    elif op == 'save':
        if body.get('confirm') is not True:
            raise ValueError('Confirm the exact student and feedback before Return.')
        pid = str(body.get('preview_id', ''))
        if not JOB_ID.fullmatch(pid):
            raise ValueError('Create a fresh Teams preview first.')
        job = QUEUE.get(pid, with_results=True)
        if job['assignment'] != aid or job['type'] != 'teams_post_inspect' or job['state'] != 'completed':
            raise ValueError('This is not a completed preview for this assignment.')
        preview = next((d['teams_post'] for d in job.get('drafts', []) if 'teams_post' in d), None)
        if not preview or time.time() - preview['read_at'] > 600:
            raise ValueError('The Teams preview expired. Read it again.')
        st = teams_approved(aid, preview['student_id'])
        if preview['approval_sha'] != teams_post.digest(st) or preview['destination'] != destination:
            raise ValueError('The approval or Teams destination changed. Create a fresh preview.')
        req = {k:preview[k] for k in ('student_id','approval_sha','destination','class','title','source','target_name','feedback')}
        req.update(op=op, preview=preview)
    else:
        raise ValueError('Choose preview or post.')
    with _save_lock:
        if any(j['type'].startswith('teams_post_') and j['state'] in ('queued','running','waiting_for_sign_in') for j in QUEUE.list_for(aid)):
            raise ValueError('A Teams posting pilot job is already active.')
        if op == 'save':
            path = APP_DATA / 'teams-preview-claims.json'; claims = _read_json(path, {})
            if pid in claims:
                raise ValueError('This preview was already used. Check Teams or make a fresh preview.')
            claims[pid] = True; _atomic_write_json(path, claims)
        return QUEUE.enqueue('teams_post_' + op, aid, rel, req, [{'key':'teams_post','work_sha':''}])


TEAMS_CREATE_RUNNER = lambda req, authorize: browser_pilot_runner(req, authorize, 'teams_create.py', teams_create.DraftError, 'Teams draft')


def enqueue_teams_create_job(body):
    if QUEUE is None:
        raise ValueError('The job worker is not running.')
    aid = str(body.get('assignment', ''))
    with _save_lock:
        rec = load_assignment_record(aid)
        if body.get('confirm') is not True or body.get('version') != rec.get('version'):
            raise ValueError('Review the current saved assignment and confirm draft creation first.')
        if ((rec.get('teams') or {}).get('source') or {}).get('assignment_id'):
            raise ValueError('This record already refers to a Teams assignment. Start a new assignment to create a new draft.')
        req = teams_create.payload(rec)
        recovery = str(body.get('recovery_url') or '').strip()
        if recovery:
            teams_create.editor_id(recovery)
            req['recovery_url'] = recovery.split('?')[0].split('#')[0]
        req['version'] = rec['version']
        claims_path = APP_DATA / 'teams-draft-claims.json'
        claims = _read_json(claims_path, {})
        if aid in claims:
            previous = QUEUE.get(claims[aid])
            failed = previous['state'] in ('failed', 'cancelled', 'interrupted') or any(i['state'] == 'failed' for i in previous.get('items', []))
            if not recovery or not failed or previous['state'] in ('running','queued'):
                raise ValueError('Draft creation was already requested. Check Teams Drafts; to recover a failed attempt, paste its existing empty draft URL rather than create a duplicate.')
        rel, _ = session_folder(aid, rec)
        job = QUEUE.enqueue('teams_create', aid, rel, req, [{'key':'teams_create', 'work_sha':''}])
        claims[aid] = job['id']; _atomic_write_json(claims_path, claims)
        return job


def _run_teams_create_job(queue, job):
    authorized = [False]
    req = queue.request_of(job)['request']; nxt = queue.next_item(job['id'])
    if not nxt:
        return
    @contextlib.contextmanager
    def authorize():
        with _save_lock:
            rec = load_assignment_record(job['assignment'])
            if (queue.cancel_requested(job['id']) or rec['version'] != req['version'] or
                    teams_create.payload(rec) != {k:req[k] for k in ('class', 'title', 'instructions')}):
                raise teams_create.DraftError('Saved assignment changed or creation was cancelled. No editor was requested.')
            authorized[0] = True
            yield
    try:
        out = TEAMS_CREATE_RUNNER(req, authorize)
        if out.get('verified') is not True or out.get('unpublished') is not True:
            raise teams_create.DraftError('No verified unpublished draft was returned. Check Teams Drafts.')
        queue.item_finished(job, nxt['idx'], nxt['key'], 'done', result={'teams_create':out})
    except Exception as e:
        if not authorized[0]:
            with _save_lock:
                path = APP_DATA / 'teams-draft-claims.json'; claims = _read_json(path, {})
                if claims.get(job['assignment']) == job['id']:
                    del claims[job['assignment']]; _atomic_write_json(path, claims)
        message = str(e) if isinstance(e, (ValueError, teams_create.DraftError)) else 'Draft creation stopped. Check Teams Drafts before retrying.'
        queue.item_finished(job, nxt['idx'], nxt['key'], 'failed', error=message[:300])


# Which SF pages (tabs, windows or browsers) have which assignment open. Each page reports its random tab id and the
# assignment it shows every few seconds; one not heard from for PRESENCE_TTL seconds is gone. In memory only.
PRESENCE, PRESENCE_TTL, _presence_lock = {}, 30, threading.Lock()
_TAB_ID = re.compile(r"[A-Za-z0-9]{8,40}")


def presence(tab, assignment, leaving=False, now=None):
    """Record that page `tab` shows `assignment` (or has closed), and return how many other pages show the same one."""
    if not _TAB_ID.fullmatch(str(tab or "")):
        raise ValueError("Bad tab id.")
    assignment = str(assignment or "")[:80]
    now = time.time() if now is None else now
    with _presence_lock:
        for t in [t for t, (_, seen) in PRESENCE.items() if now - seen > PRESENCE_TTL]:
            del PRESENCE[t]
        PRESENCE.pop(tab, None)
        if not leaving and assignment:
            PRESENCE[tab] = (assignment, now)
        return sum(1 for t, (a, _) in PRESENCE.items() if t != tab and a == assignment) if assignment and not leaving else 0


FORMS_CREATE_RUNNER = lambda req, authorize, progress: browser_pilot_runner(req, authorize, 'forms_create.py', forms_create.FormsError, 'Microsoft Form', write_timeout=600, on_progress=progress)
FORMS_CLAIMS = 'forms-create-claims.json'          # per assignment: the job that made (or is making) its Form, and that Form's id


def _forms_claim(aid, **changes):
    path = APP_DATA / FORMS_CLAIMS; claims = _read_json(path, {})
    if changes.get('drop'):
        claims.pop(aid, None)
    else:
        claims[aid] = {**claims.get(aid, {}), **changes}
    _atomic_write_json(path, claims)


def enqueue_forms_create_job(body):
    """Build the assignment's Microsoft Form from its saved Design (forms_setup.plan). One Form per assignment: a second
    one is refused while the first is being made, or once a Form exists, unless the teacher asks again (again: true)."""
    if QUEUE is None:
        raise ValueError('The job worker is not running.')
    aid = str(body.get('assignment', ''))
    with _save_lock:
        rec = load_assignment_record(aid)
        if body.get('confirm') is not True or body.get('version') != rec.get('version'):
            raise ValueError('Save the assignment and confirm making the Form first.')
        req = forms_setup.plan(rec)
        if str(((rec.get('design') or {}).get('form') or {}).get('link') or '').strip():
            raise ValueError('This assignment already has a Form link. Clear it in Submission setup to make a new Form.')
        if any(j['type'] == 'forms_create' and j['state'] in ('queued', 'running', 'waiting_for_sign_in') for j in QUEUE.list_for(aid)):
            raise ValueError('The Form is already being made.')
        claim = _read_json(APP_DATA / FORMS_CLAIMS, {}).get(aid) or {}
        if claim.get('form_id') and body.get('again') is not True:
            raise ValueError('SF already made a Form for this assignment: https://forms.cloud.microsoft/Pages/DesignPageV2.aspx?subpage=design&id='
                             + claim['form_id'] + ' . Use that Form, or delete it in Forms (My forms) and make a new one.')
        req['version'] = rec['version']
        rel, _ = session_folder(aid, rec)
        job = QUEUE.enqueue('forms_create', aid, rel, req, [{'key': 'forms_create', 'work_sha': ''}])
        _forms_claim(aid, job=job['id'], form_id='')
        return job


def _run_forms_create_job(queue, job):
    req = queue.request_of(job)['request']; nxt = queue.next_item(job['id'])
    if not nxt:
        return
    aid = job['assignment']; made = ['']
    @contextlib.contextmanager
    def authorize():
        # Checked just before the Form is made; not held while it is built (that takes minutes and would block saving).
        with _save_lock:
            rec = load_assignment_record(aid)
            plan = {k: req[k] for k in ('title', 'questions')}
            try:
                same = rec['version'] == req['version'] and forms_setup.plan(rec) == plan
            except forms_setup.FormPlanError:
                same = False
            if queue.cancel_requested(job['id']) or not same:
                raise forms_create.FormsError('The saved assignment changed or making the Form was cancelled. No Form was made.')
        yield
    def progress(d):
        fid = str((d or {}).get('form_id') or '')
        if re.fullmatch(r'[A-Za-z0-9_-]{20,200}', fid):
            made[0] = fid
            with _save_lock:
                _forms_claim(aid, job=job['id'], form_id=fid)
    try:
        out = FORMS_CREATE_RUNNER({k: req[k] for k in ('title', 'questions')}, authorize, progress)
        if out.get('verified') is not True or forms_setup.response_link(out.get('form_id')) != out.get('link'):
            raise forms_create.FormsError('No checked Form was returned. Check My forms in Microsoft Forms.')
        with _save_lock:
            _forms_claim(aid, job=job['id'], form_id=out['form_id'], link=out['link'], edit_url=out.get('edit_url', ''))
        queue.item_finished(job, nxt['idx'], nxt['key'], 'done', result={'forms_create': out})
    except Exception as e:
        if not made[0]:
            with _save_lock:
                if (_read_json(APP_DATA / FORMS_CLAIMS, {}).get(aid) or {}).get('job') == job['id']:
                    _forms_claim(aid, drop=True)                  # nothing was made: the teacher may simply try again
        message = str(e) if isinstance(e, (ValueError, forms_create.FormsError)) else 'Making the Form stopped. Check My forms in Microsoft Forms before trying again.'
        queue.item_finished(job, nxt['idx'], nxt['key'], 'failed', error=message[:400])


MYSCHOOL_CREATE_RUNNER = lambda req, authorize: browser_pilot_runner(req, authorize, 'myschool_create.py', myschool_post.PilotError, 'MySchool assignment', write_timeout=120)


def enqueue_myschool_create_job(body):
    if QUEUE is None:
        raise ValueError('The job worker is not running.')
    aid = str(body.get('assignment', ''))
    with _save_lock:
        rec = load_assignment_record(aid); op = body.get('op')
        req = dict(myschool_create.payload(rec), op=op, version=rec['version'])
        if body.get('version') != rec['version']:
            raise ValueError('The saved assignment changed. Review a fresh preview.')
        rel, _ = session_folder(aid, rec)
        if op == 'list':
            pass
        elif op == 'inspect':
            req.update(course=body.get('course'), kind=body.get('kind'), due=body.get('due'))
            myschool_create.validate_choices(req)
        elif op == 'verify':
            previous=QUEUE.get(str(body.get('previous_id','')))
            if previous['assignment']!=aid or previous['type']!='myschool_create_save' or previous['state'] in ('queued','running'):
                raise ValueError('Choose a finished Save attempt for this assignment.')
            prior=QUEUE.request_of(previous)['request']
            if prior['version']!=rec['version'] or any(prior[k]!=req[k] for k in ('title','instructions')):
                raise ValueError('Saved content changed. Check the existing MySchool assignment manually.')
            req={**prior,'op':'verify'}
        elif op == 'save':
            if body.get('confirm') is not True:
                raise ValueError('Confirm saving an unpublished assignment first.')
            preview_job = QUEUE.get(str(body.get('preview_id','')), with_results=True)
            if preview_job['assignment'] != aid or preview_job['type'] != 'myschool_create_inspect' or preview_job['state'] != 'completed':
                raise ValueError('Use a completed preview for this assignment.')
            prev = next((d['myschool_create'] for d in preview_job.get('drafts',[]) if 'myschool_create' in d),None)
            saved_request = QUEUE.request_of(preview_job)['request']
            if (not prev or time.time()-prev['read_at']>600 or saved_request['version']!=rec['version'] or
                any(saved_request[k]!=req[k] for k in ('title','instructions'))):
                raise ValueError('The preview expired or the assignment changed. Read a fresh preview.')
            req.update({k:saved_request[k] for k in ('course','kind','due')})
            outcomes=body.get('outcomes')
            if not isinstance(outcomes,list) or not outcomes or len(outcomes)>12 or not all(isinstance(x,str) for x in outcomes) or len(set(outcomes))!=len(outcomes) or any(x not in prev['available_outcomes'] for x in outcomes):
                raise ValueError('Choose one or more available learning outcomes, without duplicates.')
            req.update(preview=prev,outcomes=outcomes)
            path=APP_DATA/'myschool-assignment-claims.json';claims=_read_json(path,{})
            claim=aid+':'+prev['course_id']
            if claim in claims:
                raise ValueError('Save was already requested for this course. Check MySchool and the previous receipt before any retry.')
            # The same title in the same MySchool course, saved from ANOTHER assignment record, is almost certainly the same
            # assignment created twice (for example one record that was filled from the wrong Teams assignment). Refuse it.
            for other_claim, other_job in claims.items():
                if other_claim.split(':')[0] == aid or other_claim.split(':')[-1] != prev['course_id']:
                    continue
                try:
                    other_req = QUEUE.request_of(QUEUE.get(str(other_job)))['request']
                except Exception:
                    continue
                if ' '.join(str(other_req.get('title', '')).lower().split()) == ' '.join(req['title'].lower().split()):
                    raise ValueError('“' + req['title'] + '” was already saved to this MySchool course from another assignment record. '
                                     'Check MySchool before saving again: a second Save would create a duplicate.')
        else:
            raise ValueError('Choose list, preview or save.')
        if any(j['type'].startswith('myschool_create_') and j['state'] in ('queued','running') for j in QUEUE.list_for(aid)):
            raise ValueError('A MySchool assignment job is already active.')
        job=QUEUE.enqueue('myschool_create_'+op,aid,rel,req,[{'key':'myschool_create','work_sha':''}])
        if op=='save':
            claims[claim]=job['id'];_atomic_write_json(path,claims)
        return job


def _run_myschool_create_job(queue,job):
    authorized=[False]
    req=queue.request_of(job)['request'];nxt=queue.next_item(job['id'])
    if not nxt:return
    @contextlib.contextmanager
    def authorize():
        with _save_lock:
            rec=load_assignment_record(job['assignment'])
            if (queue.cancel_requested(job['id']) or rec['version']!=req['version'] or
                myschool_create.payload(rec)!={k:req[k] for k in ('title','instructions')}):
                raise myschool_post.PilotError('The saved assignment changed or the job was cancelled. Nothing was saved.')
            authorized[0]=True
            yield
    try:
        out=MYSCHOOL_CREATE_RUNNER(req,authorize)
        if req['op'] in ('save','verify') and (not out.get('verified') or not out.get('unpublished') or out.get('email') is not False):
            raise myschool_post.PilotError('No verified unpublished result was returned. Check MySchool before retrying.')
        queue.item_finished(job,nxt['idx'],nxt['key'],'done',result={'myschool_create':out})
    except Exception as e:
        if req['op']=='save' and not authorized[0]:
            with _save_lock:
                path=APP_DATA/'myschool-assignment-claims.json';claims=_read_json(path,{})
                claim=job['assignment']+':'+req['preview']['course_id']
                if claims.get(claim)==job['id']:
                    del claims[claim];_atomic_write_json(path,claims)
        message=str(e) if isinstance(e,ValueError) else 'MySchool creation stopped. Check MySchool before retrying.'
        queue.item_finished(job,nxt['idx'],nxt['key'],'failed',error=message[:300])


def start_worker():
    """Create the job queue (journal in App Support) and start its worker. Call once, when the app starts."""
    global QUEUE
    if QUEUE is None:
        def inside(rel):
            if rel == TEAMS_FOLDER:               # Teams reads aren't tied to an assignment folder: they have no student work
                return (APP_DATA / "teams-reads").resolve()
            root = ASSESSMENT.resolve()
            d = (root / rel).resolve()
            if d == root or not d.is_relative_to(root):
                raise ValueError("bad folder")
            return d
        QUEUE = jobs.JobQueue(APP_DATA / "jobs.sqlite", {"attachment_collect": _run_attachment_job, "myschool_create_verify": _run_myschool_create_job, "myschool_create_list": _run_myschool_create_job, "myschool_create_inspect": _run_myschool_create_job, "myschool_create_save": _run_myschool_create_job, "teams_create": _run_teams_create_job, "forms_create": _run_forms_create_job, "draft": _run_draft_job, "teams_read": _run_teams_job, "onenote_read": _run_onenote_job, "onenote_class": _run_onenote_class_job, "csv_collect": _run_csv_collect_job, "teams_students": _run_teams_students_job, "myschool_inspect": _run_myschool_job, "myschool_save": _run_myschool_job, "myschool_read": _run_myschool_read_job, 'teams_post_inspect':_run_teams_post_job, 'teams_post_save':_run_teams_post_job, 'myschool_batch_read':_run_myschool_batch_job, 'myschool_batch_inspect':_run_myschool_batch_job, 'myschool_batch_save':_run_myschool_batch_job, 'teams_batch_inspect':_run_teams_batch_job, 'teams_batch_dry':_run_teams_batch_job, 'teams_batch_save':_run_teams_batch_job, 'teams_chat_inspect':_run_teams_chat_job, 'teams_chat_send':_run_teams_chat_job}, inside, _atomic_write_json, _read_json)
    QUEUE.start()
    return QUEUE


def enqueue_draft_job(body):
    aid = str(body.get("assignment", ""))
    rec = load_assignment_record(aid)
    rel, _ = session_folder(aid, rec)
    if QUEUE is None:
        raise RuntimeError("The job worker isn't running.")
    if any(j["state"] in ("queued", "running", "interrupted") for j in QUEUE.list_for(aid, 20) if j["type"] == "draft"):
        raise ValueError("A drafting job for this assignment is already queued, running or waiting to be resumed.")
    settings = {k: body.get("settings", {}).get(k, "") for k in JOB_SETTINGS if k != "standards"}
    settings["standards"] = [str(x) for x in (body.get("settings", {}).get("standards") or [])][:50]
    settings["use_rubric"] = bool(body.get("settings", {}).get("use_rubric"))
    settings["ai_level"] = bool(body.get("settings", {}).get("ai_level")) and settings["use_rubric"]   # it judges against the Teams rubric
    if settings["use_rubric"]:
        r = saved_rubric(aid)
        if r is None:
            raise ValueError("This assignment has no saved Teams rubric that was read. Read it from Teams and save the assignment, or turn off “Use the Teams rubric”.")
        settings["rubric_sha"] = rubric_sha(r)           # the job refuses to continue if the saved rubric changes meanwhile
    if not settings["model"]:
        raise ValueError("Choose a model first.")
    raw = body.get("items")
    if not isinstance(raw, list) or not raw or len(raw) > 400:
        raise ValueError("items must be a list of 1 to 400 students")
    items, seen = [], set()
    for it in raw:
        key, work = str(it.get("key", ""))[:64], str(it.get("work", ""))[:200_000]
        if not key or key in seen or not substantive_work(work):
            raise ValueError("each item needs a unique key and some actual submitted work (not just a blank or header-only page)")
        seen.add(key)
        items.append({"key": key, "work": work, "notes": str(it.get("notes", ""))[:20_000], "level": str(it.get("level", ""))[:30],
                      "grade": str(it.get("grade", ""))[:30], "label": str(it.get("label", ""))[:120],
                      "work_sha": hashlib.sha256(work.encode("utf-8")).hexdigest()})
    request = {"settings": settings, "basis": str(body.get("basis", ""))[:400_000], "overwrite": bool(body.get("overwrite"))}
    return QUEUE.enqueue("draft", aid, rel, request, items)


NOT_RESUMABLE = ("myschool_", "teams_post_", "teams_batch_", "teams_chat_", "teams_create", "forms_create")   # job types that write somewhere else: never re-run from the old request


def _job_view(job):
    return {k: job[k] for k in ("id", "type", "assignment", "state", "created", "started", "finished", "error", "total", "counts", "items", "drafts", "basis", "overwrite") if k in job}


SECTION_SUFFIX = re.compile(r"_(?:homework|handouts)$", re.I)


def list_assessments():
    """Every folder under Assessment that holds .txt/.md work, newest first: [{path (relative to Assessment), label}]."""
    found = []
    if ASSESSMENT.is_dir():
        for d in [ASSESSMENT, *ASSESSMENT.rglob("*")]:
            rel = d.relative_to(ASSESSMENT)
            if not d.is_dir() or any(p.startswith(".") for p in rel.parts):  # skip hidden folders and their contents
                continue
            if any(f.suffix.lower() in {".txt", ".md"} and not f.name.startswith(".") for f in d.iterdir()):
                found.append((d.stat().st_mtime, {"path": rel.as_posix(), "label": " \u203a ".join(rel.parts) or "Assessment"}))
    return [x for _, x in sorted(found, key=lambda t: -t[0])]


def _draft_text(raw):
    """A feedback.py draft file -> just the feedback: drops its '# Feedback: <name>' heading and the footer."""
    text = re.sub(r"^\s*#[^\n]*\n", "", raw.strip(), count=1)
    return re.split(r"\n-{3,}\s*\n_Draft generated", text)[0].strip()


def load_assessment(rel):
    """One folder under Assessment -> [(name, work, feedback)], one per .txt/.md file; name = filename with _ as spaces.
    A `<name>.feedback.md` file beside the work is that student's saved draft (feedback is "" without one); it is never
    treated as student work. Files starting with _ (for example _MISSING_SUBMISSIONS.txt) are notes, not students."""
    root = ASSESSMENT.resolve()
    d = (root / rel).resolve()
    if not (d.is_dir() and (d == root or d.is_relative_to(root))):
        raise ValueError("not inside the Assessment folder")
    out = []
    for f in sorted(d.iterdir()):
        if f.name.startswith((".", "_")) or f.suffix.lower() not in {".txt", ".md"} or f.name.lower().endswith(".feedback.md"):
            continue
        work = f.read_text(encoding="utf-8-sig", errors="replace").strip()
        if work:
            side = f.with_name(f.stem + ".feedback.md")
            fb = _draft_text(side.read_text(encoding="utf-8-sig", errors="replace")) if side.is_file() else ""
            out.append((SECTION_SUFFIX.sub("", f.stem).replace("_", " "), work, fb))
    return out


HERE = Path(__file__).parent
CACHE = HERE / "courses.cache.json"


def hub_settings():
    """Course Hub URL + API key. Env vars win, then ./.env.local. The key stays server-side only."""
    env = {}
    p = HERE / ".env.local"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip("'\"")
    get = lambda k, d="": os.environ.get(k) or env.get(k) or d
    return get("COURSE_HUB_URL", "http://localhost:3005").rstrip("/"), get("COURSE_HUB_API_KEY")


def _classify(name, grades, rules):
    for r in rules:
        if re.search(r["pattern"], name, re.I):
            out = {"department": r["department"]}
            if r.get("match_by_grade") and len(grades) == 1:
                out["match"] = f"{r['match_by_grade']} {grades[0]}"
            return out
    return {"department": ""}


def hub_error(code, what, retry=None):
    """What a Course Hub refusal means, in words a teacher can act on. No trailing full stop: callers add to it."""
    if code == 401:
        return "Course Hub didn't accept student-feedback's API key (401). Check COURSE_HUB_API_KEY in student-feedback's .env.local"
    if code == 403:
        return (f"student-feedback's Course Hub key isn't allowed to read the {what} (403). "
                "Add that endpoint to its entry in Course Hub's COURSE_HUB_API_KEYS")
    if code == 429:
        return ("Course Hub is pausing requests from this Mac after too many failed key attempts (429), possibly from "
                "another app. " + (f"Try again in {retry} seconds" if retry else "Try again in a minute"))
    if code >= 500:
        return f"Course Hub had an internal error reading the {what} ({code}). Check Course Hub's log"
    return f"Course Hub answered {code} for the {what}"


def hub_get(path):
    base, key = hub_settings()
    if not key:
        raise RuntimeError("COURSE_HUB_API_KEY is not set (see README)")
    what = "class list" if path.split("?")[0].endswith("/roster") else "course list" if path.startswith("/api/courses") else "quarters"
    req = urllib.request.Request(base + path, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(hub_error(e.code, what, e.headers.get("Retry-After")))
    except (urllib.error.URLError, OSError):
        raise RuntimeError(f"Can't reach Course Hub at {base}")


def fetch_from_course_hub(rules):
    """Live course list + quarters from Course Hub's API, normalised for the page."""
    get = hub_get

    quarters = get("/api/quarters")
    school_year = quarters[0]["school_year"] if quarters else ""
    sy = f"school_year={school_year}&" if school_year else ""
    sections = get(f"/api/courses?{sy}quarter=all&type=academic")
    if not sections:   # e.g. from July 1 Course Hub moves to a year not set up yet: keep the last good copy instead
        raise RuntimeError(f"Course Hub has no courses for {school_year or 'the new school year'} yet")
    if not school_year:   # quarters not entered yet: the courses still say which year they belong to
        school_year = next((c["school_year"] for c in sections if c.get("school_year")), "")

    grouped = {}  # (name, quarters) -> sections: blocks of one course merge; "ICT 9" Q1 and Q2 stay apart
    for c in sections:
        qs = tuple(sorted({int(m) for q in (c.get("quarters") or []) for m in re.findall(r"\d", str(q))}))
        g = grouped.setdefault((c["name"].strip(), qs), {"grades": set(), "sections": []})
        g["grades"].update(int(x) for x in (c.get("grade_years") or []))
        g["sections"].append({"id": c["id"], "block": c.get("block") or "", "quarters": list(qs)})
    per_name = {}
    for name, qs in grouped:
        per_name[name] = per_name.get(name, 0) + 1
    courses = []
    for (name, qs), g in sorted(grouped.items(), key=lambda kv: (min(kv[1]["grades"] or {99}), kv[0][0], kv[0][1])):
        grades = sorted(g["grades"])
        label = name
        if per_name[name] > 1:  # same name, different quarters: tell the sections apart
            label = f"{name} ({'/'.join('Q' + str(n) for n in qs)})" if qs else f"{name} (full year)"
        entry = {"name": label, "grades": grades, "sections": g["sections"], **_classify(name, grades, rules)}
        if qs:
            entry["quarters"] = list(qs)
        courses.append(entry)
    return {
        "courses": courses,
        "quarters": [{"label": q["label"], "start": q["start_date"], "end": q["end_date"]} for q in quarters],
        "school_year": school_year,
        "fetched_at": datetime.now().isoformat(timespec="minutes"),
    }


_mem = {"at": 0, "data": None}


def course_data():
    """Live from Course Hub (60 s in-memory reuse); else the last live copy; else courses.json."""
    if _mem["data"] and time.time() - _mem["at"] < 60:
        return _mem["data"]
    data = _course_data()
    if data.get("source") == "live":
        _mem.update(at=time.time(), data=data)
    return data


def _course_data():
    cfg = json.loads((HERE / "courses.json").read_text(encoding="utf-8"))
    rules = cfg.get("department_rules", [])
    try:
        data = fetch_from_course_hub(rules)
        CACHE.write_text(json.dumps(data, indent=1), encoding="utf-8")
        data.update(source="live", note=f"Courses from Course Hub (live), {data['school_year']}.")
        return data
    except RuntimeError as why:
        if CACHE.exists():
            data = json.loads(CACHE.read_text(encoding="utf-8"))
            data.update(source="cache", note=f"{why}. Using the copy fetched {data.get('fetched_at', 'earlier')}.")
            return data
        cfg.update(source="file", note=f"{why}. Using the built-in course list.")
        return cfg


def find_course(courses, course_name, qn=None):
    """By the name the page shows ("ICT 9 (Q1)"); else by the plain course name ("ICT 9"), using the quarter to choose
    between same-named courses. None if nothing matches; an error if the choice is still ambiguous."""
    exact = [c for c in courses if c["name"] == course_name]
    if exact:
        return exact[0]
    want = base_course_name(course_name).casefold()
    same = [c for c in courses if base_course_name(c["name"]).casefold() == want]
    if len(same) > 1 and qn is not None:
        same = [c for c in same if not c.get("quarters") or qn in c["quarters"]]
    if len(same) > 1:
        raise RuntimeError(f"“{course_name}” could be {' or '.join(c['name'] for c in same)}. Use one of those names, or give the quarter")
    return same[0] if same else None


def roster_for(course_name, quarter=""):
    """Students in a course from Course Hub. In memory only: never cached or written to disk.
    Returns only what the page needs (no email, no gender)."""
    data = course_data()
    qn = int(quarter) if str(quarter).isdigit() else None
    course = find_course(data.get("courses", []), course_name, qn)
    if not course:
        raise RuntimeError(f"“{course_name}” isn't in Course Hub's course list for {data.get('school_year') or 'this year'}")
    if not course.get("sections"):
        raise RuntimeError("Class lists need live course data from Course Hub; the built-in course list has no class sections")
    secs = [s for s in course["sections"] if qn is None or not s["quarters"] or qn in s["quarters"]] or course["sections"]
    seen, out = set(), []
    for sec in secs:
        for st in hub_get(f"/api/courses/{urllib.parse.quote(str(sec['id']))}/roster"):
            if st["id"] in seen:
                continue
            seen.add(st["id"])
            out.append({"id": st["id"], "first": st.get("first_name", ""), "last": st.get("last_name", ""),
                        "grade": st.get("grade_year"), "grade_year_reference": st.get("grade_year_reference") or "",
                        "block": sec.get("block", "")})
    return sorted(out, key=lambda s: (s["last"].lower(), s["first"].lower()))


def load_standards():
    """{doc name: [{id, label, text}]} parsed from every PDF in standards/ (needs pdftotext).
    Locked, and the cache is filled only when every PDF is parsed: the page asks for courses and standards at once."""
    with _std_lock:
        if not _cache:
            _cache.update(_parse_standards())
        return _cache


def _parse_standards():
    docs = {}
    for pdf in sorted(STANDARDS_DIR.glob("*.pdf")):
        raw = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True).stdout
        sections = []
        for page in raw.split("\f"):
            lines = [l.rstrip() for l in page.splitlines() if l.strip()]
            if not lines:
                continue
            page_label = re.sub(r"\s+", " ", lines[0]).strip()
            cur = None
            for l in lines[1:]:
                flat = re.sub(r" {3,}", " | ", l.strip())
                if flat.startswith("Richmond Christian School"):
                    continue
                if re.match(r"Learning Standard \d+:", flat):
                    cur = {"label": f"{page_label} - {flat}", "lines": []}
                    sections.append(cur)
                elif cur is not None:
                    cur["lines"].append(flat)
        name = re.sub(r"_RCS_Branded|\.pdf$", "", pdf.name).replace("_", " ")
        docs[name] = [
            {"id": f"{i}", "label": sec["label"], "text": sec["label"].split(" - ", 1)[1] + "\n" + "\n".join(sec["lines"])}
            for i, sec in enumerate(sections)
        ]
    return docs

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Student Feedback</title>
<style>
  :root{--bg:#f6f5f1;--card:#fff;--ink:#1f2328;--mute:#6b7280;--line:#e2e0d8;--accent:#2f6f5e}
  @media (prefers-color-scheme:dark){:root{--bg:#16181a;--card:#1f2225;--ink:#e8e8e6;--mute:#9aa0a6;--line:#33373b;--accent:#6fbfa8}}
  *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
  main{max-width:860px;margin:0 auto;padding:24px 16px 80px}
  h1{font-size:1.4rem;margin:0 0 4px} .sub{color:var(--mute);margin:0 0 20px;font-size:.9rem}
  .card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin-bottom:14px}
  label{display:block;font-weight:600;font-size:.85rem;margin-bottom:4px}
  textarea,input,select{width:100%;font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:8px}
  textarea{min-height:110px;resize:vertical}
  .row{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px}
  @media(max-width:600px){.row{grid-template-columns:1fr}}
  button{font:inherit;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:8px 14px;cursor:pointer}
  button.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
  button:disabled{opacity:.5;cursor:default}
  .bar{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
  .out{white-space:pre-wrap;margin-top:12px;padding:12px;border-left:3px solid var(--accent);background:var(--bg);border-radius:0 6px 6px 0}
  .status{color:var(--mute);font-size:.85rem;margin-top:8px}
  .err{color:#b42318}
</style></head><body><main>
<h1>Student Feedback</h1>
<p class="sub">Runs on this laptop with a local model. Drafts only: review before sharing.</p>

<div class="card">
  <label for="atitle">Assignment name <span style="font-weight:400;color:var(--mute)">(optional; filled in from a Teams export)</span></label>
  <input id="atitle" placeholder="e.g. Task 2: Define &amp; Ideate" style="margin-bottom:12px">
  <label for="rubric">Assignment instructions</label>
  <textarea id="rubric" placeholder="Paste the assignment instructions here. (Optional if you tick learning standards below.)"></textarea>
  <label for="worksheet" style="margin-top:12px">Blank worksheet questions <span style="font-weight:400;color:var(--mute)">(optional; paste the unanswered page so the app can tell your questions from student answers)</span></label>
  <textarea id="worksheet" placeholder="Copy the whole blank worksheet from the Content Library or an unanswered page, and paste it here."></textarea>
  <div class="row" style="margin-top:8px">
    <div><input id="worksheet-link" placeholder="Or paste the OneNote link to the blank page in the Content Library"></div>
    <div><button type="button" id="worksheet-read">Read page into the box</button><div id="worksheet-note" class="status"></div></div>
  </div>
  <div class="row">
    <div><label for="grade">Grade level</label><select id="grade"></select></div>
    <div><label for="model">Model <span style="font-weight:400;color:var(--mute)">(Ollama or LM Studio)</span></label><select id="model"></select>
      <div id="modelnote" class="status"></div></div>
  </div>
  <div class="row">
    <div><label for="length">Feedback length</label>
      <select id="length">
        <option value="sentence">One sentence</option>
        <option value="paragraph">One paragraph</option>
        <option value="detailed">Long (multi-part)</option>
      </select></div>
    <div></div>
  </div>
</div>

<div class="card">
  <label for="course">Course</label>
  <div class="row" style="margin-top:0">
    <div><label for="quarter">Term <span style="font-weight:400;color:var(--mute)">(chosen from today's date)</span></label>
      <select id="quarter"></select></div>
    <div></div>
  </div>
  <label for="course" style="margin-top:12px">Course</label>
  <select id="course"><option value="">Not listed / choose department below</option></select>
  <div class="status" id="coursenote"></div>
  <div class="status" id="coursesrc"></div>
  <div class="status" id="rosternote"></div>
  <label for="doc" style="margin-top:14px">Department <span style="font-weight:400;color:var(--mute)">(set automatically from the course)</span></label>
  <select id="doc"><option value="">None</option></select>
  <div id="stds" style="margin-top:10px"></div>
</div>

<div id="students"></div>

<div class="bar">
  <button id="add">+ Add student</button>
  <button id="addall" disabled>+ Add whole class</button>
  <button id="files">Upload files…</button>
  <input id="filepick" type="file" accept=".txt,.md,.csv,.pdf,.docx,.xlsx" multiple hidden>
  <select id="split" style="width:auto" title="How to split uploaded files into students">
    <option value="auto">Split: automatic (Name: lines or --- rules)</option>
    <option value="page">Split: one student per PDF page</option>
    <option value="whole">Don't split: one student per file</option>
  </select>
  <select id="assess" style="width:auto" title="Student files saved under Desktop/Teaching/Assessment">
    <option value="">Load from Assessment folder…</option>
  </select>
  <button class="primary" id="go">Generate feedback</button>
  <button id="dl" disabled>Download all (.csv)</button>
  <button id="dlteams" disabled title="Names in Teams order, ready to paste into each student's Feedback box">Download for Teams (.csv)</button>
</div>
<label style="font-weight:400;display:flex;gap:8px;align-items:center;margin-top:10px"><input type="checkbox" id="skipret" checked style="width:auto"> Skip students Teams already shows as Returned</label>
<div class="status" id="teamsnote"></div>
<div class="status" id="status"></div>

<script>
const $ = s => document.querySelector(s);
const store = {get:k=>{try{return localStorage.getItem(k)||""}catch(e){return ""}},
               set:(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}}};
$("#rubric").value = store.get("rubric"); const GRADES = ["Grade 9","Grade 10","Grade 11","Grade 12"];
$("#grade").innerHTML = GRADES.map(g=>`<option>${g}</option>`).join("");
$("#grade").value = GRADES.includes(store.get("grade")) ? store.get("grade") : "Grade 9";
$("#rubric").oninput = e => store.set("rubric", e.target.value);
$("#grade").onchange = e => store.set("grade", e.target.value);

fetch("/api/models").then(r=>r.json()).then(d=>{
  if(d.error){ $("#status").innerHTML = '<span class="err">'+d.error+'</span>'; return; }
  const saved = store.get("model_choice") || d.default;
  const groups = {};                                   // one group per engine: Ollama, LM Studio
  d.models.forEach(m => (groups[m.engine] = groups[m.engine] || []).push(m));
  $("#model").replaceChildren(...Object.entries(groups).map(([engine, ms]) => {
    const g = document.createElement("optgroup"); g.label = engine;
    g.append(...ms.map(m => new Option(m.name, m.id, false, m.id === saved))); return g;
  }));
  if(![...$("#model").options].some(o => o.value === saved)) $("#model").value = d.default;
  // Stay quiet unless it matters: mention an engine that's off only if the saved choice needs it, and the
  // memory note only when there really are two engines to switch between.
  const savedEngine = (saved || "").startsWith("lmstudio::") ? "LM Studio" : "Ollama";
  const savedOff = saved && d.offline.includes(savedEngine);
  $("#modelnote").textContent = (savedOff ? savedEngine + " isn't running, so your last choice isn't available. " : "")
    + (Object.keys(groups).length > 1 ? "Switching engines unloads the other one's model to free memory." : "");
});
$("#worksheet-read").onclick = async () => {
  const note = $("#worksheet-note"), box = $("#worksheet"), btn = $("#worksheet-read");
  if(box.value.trim() && !confirm("Replace what is in the blank worksheet box with the page from this link?")) return;
  btn.disabled = true; note.textContent = "Reading the page (a Chrome window opens)…";
  try {
    const d = await (await fetch("/api/worksheet-read", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({url:$("#worksheet-link").value})})).json();
    if(d.error) throw new Error(d.error);
    box.value = d.text; box.dispatchEvent(new Event("input", {bubbles:true}));
    note.textContent = "Read. Check that this is the blank worksheet (not a student's page), then save the assignment.";
  } catch(err) { note.textContent = err.message; }
  btn.disabled = false;
};
$("#length").value = ["sentence","paragraph","detailed"].includes(store.get("length")) ? store.get("length") : "paragraph";
$("#length").onchange = e => store.set("length", e.target.value);
$("#model").onchange = e => store.set("model_choice", e.target.value);

let STD = {}, COURSES = [], QUARTERS = [], SCHOOL_YEAR = "", ROSTER = [], ROSTER_COURSE = "";   // ROSTER_COURSE: the #course value ROSTER was loaded for
function rosterOptions(){
  return '<option value="">' + (ROSTER.length ? "Choose from class list…" : "Choose a course for a class list…") + '</option>' +
    ROSTER.map((s,i)=>`<option value="${i}">${s.last}, ${s.first}${s.block ? " (" + s.block + ")" : ""}</option>`).join("");
}
const norm = t => (t||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/[^a-z\s'-]/g," ").replace(/\s+/g," ").trim();
function lev(a,b){
  const m = Array.from({length:a.length+1}, (_,i)=>[i]); for(let j=1;j<=b.length;j++) m[0][j]=j;
  for(let i=1;i<=a.length;i++) for(let j=1;j<=b.length;j++)
    m[i][j] = Math.min(m[i-1][j]+1, m[i][j-1]+1, m[i-1][j-1] + (a[i-1]===b[j-1] ? 0 : 1));
  return m[a.length][b.length];
}
// Match an uploaded name to the class list. Tiers, strictest first; a tier with 2+ hits is ambiguous, not guessed.
function findStudent(raw, list = ROSTER){
  const n = norm(raw);
  if(!n || !list.length) return {status:"none"};
  let first, last;
  if(raw.includes(",")){ const p = raw.split(","); last = norm(p[0]); first = norm(p.slice(1).join(" ")); }
  else { const p = n.split(" "); first = p[0]; last = p.slice(1).join(" "); }
  const R = list.map((s,i)=>({s, i, f:norm(s.first), l:norm(s.last)}));
  const toks = n.split(" ");
  const tiers = [
    () => last && R.filter(r => (r.f===first && r.l===last) || (r.f===last && r.l===first)),                       // exact, either order
    () => last && last.replace(/\./g,"").length===1 ? R.filter(r => r.f===first && r.l.startsWith(last[0])) : [],   // "Mia C."
    () => R.filter(r => r.f && r.l && toks.includes(r.f) && r.l.split(" ").every(t => toks.includes(t))),            // both names appear (file names)
    () => !last ? R.filter(r => r.f===first) : [],                                                                  // first name only
    () => !last ? R.filter(r => r.l===first) : [],                                                                  // last name only
    () => { const full = (first+" "+last).trim(), lim = full.length > 10 ? 2 : 1;                                   // close spelling
            const sc = R.map(r => ({r, d: Math.min(lev(full, r.f+" "+r.l), lev(full, r.l+" "+r.f))})).filter(x=>x.d<=lim);
            const best = Math.min(...sc.map(x=>x.d)); return sc.filter(x=>x.d===best).map(x=>x.r); },
  ];
  for(const t of tiers){
    const hits = t();
    if(hits && hits.length === 1) return {status:"match", s:hits[0].s, i:hits[0].i};
    if(hits && hits.length > 1) return {status:"ambiguous", options:hits.map(h=>h.s.first+" "+h.s.last)};
  }
  return {status:"none"};
}
let TEAMS = null;   // status export from Teams, held in this page only
const teamsLabel = t => "Teams: " + ({"Turned in":"turned in", "Viewed":"viewed, not turned in",
  "Returned":"returned" + (t.has_feedback ? " (feedback already given)" : "")}[t.status] || t.status);
function teamsFor(card){
  if(!TEAMS) return null;
  const raw = card.dataset.orig || card.querySelector(".name").value.trim();
  if(!raw) return null;
  const r = findStudent(raw, TEAMS.students);
  return r.status === "match" ? r.s : null;
}
function applyTeams(){
  if(TEAMS && TEAMS.assignment_id && TEAMS.assignment_id !== (document.querySelector("#asg-pick") || {}).value) TEAMS = null;
  document.querySelectorAll(".student").forEach(c => {
    const el = c.querySelector(".tstatus"), t = teamsFor(c);
    c.dataset.tstatus = t ? t.status : "";
    const cur = c.querySelector(".name").value.trim();           // tidy file-name style names ("Lin_Ava_Task2")
    if(t && norm(cur) !== norm(t.name)){ c.dataset.orig = c.dataset.orig || cur; c.querySelector(".name").value = t.name; }
    el.textContent = !TEAMS ? "" : t ? teamsLabel(t) : (c.querySelector(".name").value.trim() ? "Teams: not found in this export" : "");
    el.style.color = t && t.status === "Returned" ? "#b45309" : "";
  });
  const note = $("#teamsnote");
  if(!TEAMS){ note.textContent = ""; return; }
  const counts = {}; TEAMS.students.forEach(s => counts[s.status] = (counts[s.status] || 0) + 1);
  const have = new Set();
  document.querySelectorAll(".student").forEach(c => { const t = teamsFor(c); if(t && c.querySelector(".work").value.trim()) have.add(t.name); });
  const waiting = TEAMS.students.filter(s => s.status === "Turned in" && !have.has(s.name)).map(s => s.name);
  note.textContent = (TEAMS.assignment || "Assignment") + (TEAMS.due ? " (due " + TEAMS.due + ")" : "") + ": " +
    Object.entries(counts).map(([k, v]) => v + " " + k.toLowerCase()).join(", ") + "." +
    (waiting.length ? " Turned in, no work loaded yet: " + waiting.slice(0, 8).join(", ") + (waiting.length > 8 ? " +" + (waiting.length - 8) + " more" : "") + "." : "");
}
function setNote(card, text, warn){
  const el = card.querySelector(".matchnote"); el.textContent = text; el.style.color = warn ? "#b45309" : "";
}
function matchCard(card){
  const name = card.querySelector(".name").value.trim();
  if(!ROSTER.length || !name){ delete card.dataset.rid; card.querySelector(".pick").value = ""; setNote(card, ""); return null; }
  const raw = card.dataset.orig || name;          // the name as uploaded/typed, before correction
  card.dataset.orig = raw;
  const r = findStudent(raw);
  const was = norm(raw) !== norm(r.s ? r.s.first + " " + r.s.last : "") ? "  (uploaded as \"" + raw + "\")" : "";
  const pick = card.querySelector(".pick");
  if(r.status === "match"){
    pick.value = String(r.i); pick.onchange();
    setNote(card, "✓ Matched to class list: " + r.s.last + ", " + r.s.first + was);
    card.dataset.rid = r.s.id;
  } else {
    pick.value = ""; delete card.dataset.rid;
    setNote(card, r.status === "ambiguous" ? "? Could be: " + r.options.join(" or ") + " - choose from the class list" : "? Not on this class list - check the name or the course", true);
  }
  return r;
}
function matchAll(announce){
  if(!ROSTER.length) return;
  const cards = [...document.querySelectorAll(".student")].filter(c => c.querySelector(".name").value.trim());
  let ok = 0; const seen = {};
  cards.forEach(c => { const r = matchCard(c); if(r && r.status === "match"){ ok++; (seen[r.s.id] = seen[r.s.id] || []).push(c); } });
  Object.values(seen).filter(a => a.length > 1).forEach(a => a.forEach(c => { ok--; setNote(c, "? Two uploads match the same student (" + c.querySelector(".name").value + ")" + (c.dataset.orig ? "  (uploaded as \"" + c.dataset.orig + "\")" : ""), true); }));
  if(announce){
    const present = new Set(Object.keys(seen));
    const missing = ROSTER.filter(s => !present.has(s.id)).map(s => s.first + " " + s.last);
    $("#status").textContent = cards.length + " loaded: " + ok + " matched to the class list" +
      (cards.length - ok ? ", " + (cards.length - ok) + " need checking" : "") + "." +
      (missing.length ? " No work found for: " + missing.slice(0, 8).join(", ") + (missing.length > 8 ? " +" + (missing.length - 8) + " more" : "") + "." : "");
  }
}
function wirePicker(card){
  const pick = card.querySelector(".pick");
  pick.innerHTML = rosterOptions();
  pick.onchange = () => {
    const s = ROSTER[pick.value]; if(!s) { delete card.dataset.rid; setNote(card, "Choose a student from the current class list.", true); return; }
    card.querySelector(".name").value = s.first + " " + s.last;
    card.dataset.rid = s.id; setNote(card, "✓ Matched to class list: " + s.last + ", " + s.first);
    // Course Hub stores one grade per student, true only for the year it was recorded in.
    const g = "Grade " + s.grade;
    if(s.grade && s.grade_year_reference === SCHOOL_YEAR && GRADES.includes(g) && g !== $("#grade").value) card.querySelector(".sgrade").value = g;
  };
}
let rosterGeneration = 0;
async function loadRoster(){
  const generation = ++rosterGeneration;
  const selection = $("#course").value, quarter = $("#quarter").value;
  const c = COURSES[selection];
  const current = () => generation === rosterGeneration && selection === $("#course").value && quarter === $("#quarter").value;
  ROSTER = []; ROSTER_COURSE = ""; $("#addall").disabled = true;
  document.querySelectorAll(".student").forEach(card => {
    delete card.dataset.rid; wirePicker(card);
    setNote(card, c ? "Waiting for the current class list; student match needs checking." : "Choose a course to match this student.", true);
  });
  if(c && c.sections){
    const qn = (quarter||"").replace("Q","");
    $("#rosternote").textContent = "Loading class list for " + c.name + "…";
    try {
      const d = await (await fetch("/api/roster?name=" + encodeURIComponent(c.name) + "&quarter=" + qn)).json();
      if(!current()) return;
      if(d.error) $("#rosternote").textContent = d.error;
      else { ROSTER = Array.isArray(d.students) ? d.students : []; ROSTER_COURSE = selection; $("#rosternote").textContent = ROSTER.length + (ROSTER.length === 1 ? " student" : " students") + " in " + c.name + " (class list held in memory only)."; }
    } catch(e){ if(!current()) return; $("#rosternote").textContent = "Couldn't load the class list. Student matches are cleared; choose the course again to retry."; }
  } else $("#rosternote").textContent = c ? "Class list unavailable (course list isn't live from Course Hub)." : "";
  if(!current()) return;
  document.querySelectorAll(".student").forEach(wirePicker);
  $("#addall").disabled = !ROSTER.length;
  if(ROSTER.length){ matchAll(document.querySelectorAll(".student .name").length > 1); addMissingRosterStudents(); }   // match first, so a card already matched (by ID) is not added again
}
function quarterForToday(){
  if(!QUARTERS.length) return "";
  const t = new Date(); const iso = t.getFullYear()+"-"+String(t.getMonth()+1).padStart(2,"0")+"-"+String(t.getDate()).padStart(2,"0");
  let pick = QUARTERS[0];                       // before the year starts -> Q1
  for(const q of QUARTERS) if(q.start <= iso) pick = q;   // latest quarter already started (covers gaps and breaks)
  return pick.label;
}
function runsIn(c, qn){ return !c.quarters || !c.quarters.length || c.quarters.includes(qn); }
function courseLabel(c){ return c.name + (c.quarters && !/\(Q\d/.test(c.name) ? " (" + c.quarters.map(n=>"Q"+n).join("/") + ")" : ""); }
function renderCourses(keepValue){
  const qn = parseInt($("#quarter").value.replace("Q","")) || 0;
  const cur = keepValue === undefined ? $("#course").value : keepValue;
  const opt = (c,i) => `<option value="${i}">${courseLabel(c)}</option>`;
  const items = COURSES.map((c,i)=>({c,i}));
  const now = items.filter(({c}) => runsIn(c, qn)), other = items.filter(({c}) => !runsIn(c, qn));
  $("#course").innerHTML = '<option value="">Not listed / choose department below</option>' +
    `<optgroup label="Running in ${$("#quarter").value || "this term"}">${now.map(({c,i})=>opt(c,i)).join("")}</optgroup>` +
    (other.length ? `<optgroup label="Other terms">${other.map(({c,i})=>opt(c,i)).join("")}</optgroup>` : "");
  if([...$("#course").options].some(o=>o.value===cur)) $("#course").value = cur; else $("#course").value = "";
}
const baseName = n => n.replace(/\s*\([^)]*\)\s*$/, "").trim();
$("#quarter").onchange = () => {
  store.set("quarter_choice", JSON.stringify({q:$("#quarter").value, on:new Date().toDateString()}));
  const qn = parseInt($("#quarter").value.replace("Q","")), cur = COURSES[$("#course").value];
  let keep;
  if(cur && !runsIn(cur, qn)){
    const sib = COURSES.findIndex(c => baseName(c.name) === baseName(cur.name) && runsIn(c, qn) && c.quarters);
    if(sib >= 0) keep = String(sib);
  }
  renderCourses(keep);
  applyCourse(true);
};

fetch("/api/courses").then(r=>r.json()).then(d=>{
  if(d.error){ $("#coursenote").textContent = d.error; return; }
  COURSES = d.courses; QUARTERS = d.quarters || []; SCHOOL_YEAR = d.school_year || "";
  $("#coursesrc").textContent = d.note || "";
  $("#coursesrc").style.color = d.source === "live" ? "" : "#b45309";
  $("#quarter").innerHTML = QUARTERS.map(q=>`<option value="${q.label}">${q.label} (${q.start} to ${q.end})</option>`).join("");
  let qv = quarterForToday();
  try { const o = JSON.parse(store.get("quarter_choice")||"null"); if(o && o.on === new Date().toDateString()) qv = o.q; } catch(e){}  // manual pick lasts for the day
  if(qv) $("#quarter").value = qv;
  const sv = String(COURSES.findIndex(c => c.name === store.get("course")));   // saved by name: list order can change
  renderCourses(sv);
  if(sv !== "-1") { $("#course").value = sv; if(Object.keys(STD).length) applyCourse(false); }
});
function applyCourse(save=true){
  const c = COURSES[$("#course").value];
  if(c && c.quarters && c.quarters.length){
    const qn = parseInt($("#quarter").value.replace("Q",""));
    if(!c.quarters.includes(qn)){
      $("#quarter").value = "Q" + c.quarters[0];
      store.set("quarter_choice", JSON.stringify({q:$("#quarter").value, on:new Date().toDateString()}));
      renderCourses($("#course").value);
    }
  }
  window.rosterReady = loadRoster();                // awaited by the Assessment-folder loader
  if(save) store.set("course", c ? c.name : "");
  if(!c){ $("#coursenote").textContent = ""; showStds(); return; }
  // Never carry the previous course's department (and its ticked standards) over: use this course's own
  // document, else what the teacher picked for this course before, else none.
  const hasDoc = !!(c.doc && STD[c.doc]), own = store.get("doc_for:" + c.name);
  $("#doc").value = hasDoc ? c.doc : (STD[own] ? own : ""); store.set("doc", $("#doc").value);
  if(c.grades && c.grades.length === 1) { $("#grade").value = "Grade " + c.grades[0]; store.set("grade", $("#grade").value); }
  $("#coursenote").textContent = (hasDoc ? "Department: " + c.department
      : "No standards document for " + (c.department ? "department '" + c.department + "'" : "this course") +
        ". Paste the instructions above, or choose a department below.") +
    (c.grades && c.grades.length > 1 ? " · taught in grades " + c.grades.join(", ") + " (set grade above or per student)" : "");
  showStds();
}
$("#course").onchange = () => applyCourse(true);
fetch("/api/standards").then(r=>r.json()).then(d=>{
  STD = d;
  $("#doc").innerHTML += Object.keys(d).map(k=>`<option>${k}</option>`).join("");
  const sv = store.get("doc"); if(sv && d[sv]) { $("#doc").value = sv; showStds(); }
  if(COURSES.length && $("#course").value !== "") applyCourse(false);
});
function showStds(){
  const c = COURSES[$("#course").value];
  let list = STD[$("#doc").value] || [];
  if(c && c.match && c.doc === $("#doc").value) list = list.filter(x => x.label.includes(c.match));
  const ticked = JSON.parse(store.get("ticked:" + $("#doc").value) || "[]");   // saved by label, not position in the PDF
  $("#stds").innerHTML = list.map(x=>`<label style="font-weight:400;display:flex;gap:8px;align-items:center">
    <input type="checkbox" class="std" value="${x.id}" style="width:auto" ${ticked.includes(x.label)?"checked":""}> ${x.label}</label>`).join("");
  document.querySelectorAll(".std").forEach(c => c.onchange = () =>
    store.set("ticked:" + $("#doc").value, JSON.stringify([...document.querySelectorAll(".std:checked")].map(x=>list.find(s => s.id === x.value).label))));
}
$("#doc").onchange = () => {
  store.set("doc", $("#doc").value);
  const c = COURSES[$("#course").value]; if(c) store.set("doc_for:" + c.name, $("#doc").value);
  showStds();
};

function addStudent(name="", work=""){
  const d = document.createElement("div"); d.className = "card student";
  d.innerHTML = `<div class="row" style="margin-top:0"><div><label>Student</label>
        <select class="pick" style="margin-bottom:6px"><option value="">Choose from class list…</option></select>
        <input class="name" placeholder="…or type a name">
        <div class="matchnote status"></div>
        <div class="tstatus status"></div></div>
      <div><label>Grade <span style="font-weight:400;color:var(--mute)">(only if different from class)</span></label>
        <select class="sgrade"><option value="">Same as class</option>
        ${GRADES.map(g=>`<option>${g}</option>`).join("")}</select>
        <label style="margin-top:8px">Level <span style="font-weight:400;color:var(--mute)">(optional, you decide)</span></label>
        <select class="level"><option value="">No level (feedback only)</option>
        ${["Emerging","Emerging+","Developing","Developing+","Proficient","Proficient+","Extending","Extending+"].map(l=>`<option>${l}</option>`).join("")}
        </select></div></div>
    <label style="margin-top:12px">Work</label><textarea class="work"></textarea>
    <label style="margin-top:12px">Teacher notes <span style="font-weight:400;color:var(--mute)">(private, optional: e.g. "ELL, working on sentence variety")</span></label>
    <input class="notes">
    <div class="result"></div>`;
  d.querySelector(".name").value = name; d.querySelector(".work").value = work; wirePicker(d); d.querySelector(".name").onchange = () => { delete d.dataset.orig; matchCard(d); applyTeams(); };
  $("#students").appendChild(d); return d;
}
addStudent();
$("#add").onclick = () => addStudent();
// Is the class list for the open assignment's course? With no assignment open there is no saved session to protect.
function rosterFitsOpenAssignment(){
  const fa = window.feedbackAssignment, want = fa && fa.courseValue ? fa.courseValue() : null;
  return want === null || (want !== "" && want === ROSTER_COURSE);
}
// The class (block) the open assignment is for, from its Teams class name ("RCS - B - Biblical Perspectives 10 [2026-27]"),
// but only when it names one of the class list's blocks: Course Hub gives every block of a course in one class list.
// '' when it can't be told (no Teams class, or a name like "GT1" that isn't a Course Hub block): then nobody is left out.
function openAssignmentBlock(){
  const fa = window.feedbackAssignment, cls = fa && fa.teamsInfo ? fa.teamsInfo().className : "";
  const b = ((/^\s*RCS\s+-\s+([A-Za-z0-9]+)\s+-/.exec(cls || "") || [])[1] || "").toLowerCase();
  return b && ROSTER.some(s => (s.block || "").toLowerCase() === b) ? b : "";
}
function addMissingRosterStudents(){
  // Give every roster student in this class a card, even one with no submission yet, so Class overview (which only ever
  // lists existing cards) shows the whole class rather than just whoever has already been collected/drafted.
  // Never for another course's class list: the open assignment autosaves its cards, so they would end up in its session.
  // Nor for students in another block of the same course: each Teams class (block) has its own assignment and session.
  if(!ROSTER.length || !rosterFitsOpenAssignment()) return 0;
  const block = openAssignmentBlock();
  const cards = [...document.querySelectorAll(".student")];
  const have = new Set(cards.map(c=>c.querySelector(".name").value.trim().toLowerCase()));
  const ids = new Set(cards.map(c=>c.dataset.rid).filter(Boolean));   // a card matched by ID counts, even if its name is spelled differently
  const first = cards[0];
  if(first && !first.querySelector(".name").value.trim() && !first.querySelector(".work").value.trim()) first.remove();
  let added = 0;
  ROSTER.forEach((s,i) => {
    const full = s.first + " " + s.last;
    if(ids.has(s.id) || have.has(full.toLowerCase())) return;
    if(block && (s.block || "").toLowerCase() !== block) return;
    const card = addStudent(full, ""); card.querySelector(".pick").value = String(i); card.querySelector(".pick").onchange();
    added++;
  });
  return added;
}
$("#addall").onclick = () => {
  if(!rosterFitsOpenAssignment()){ $("#status").textContent = "Not added: the class list shown is for a different course than the open assignment's saved course. Choose the assignment's course (or save the assignment with this course) first."; return; }
  const n = addMissingRosterStudents(); $("#status").textContent = n ? n + " student" + (n===1?"":"s") + " added from the class list." : "Every student on the class list already has a card.";
};
$("#files").onclick = () => $("#filepick").click();
function b64(file){ return new Promise(res => { const r = new FileReader();
  r.onload = () => res(r.result.split(",")[1]); r.readAsDataURL(file); }); }
$("#filepick").onchange = async e => {
  const first = document.querySelector(".student");
  if(first && !first.querySelector(".work").value.trim() && !first.querySelector(".name").value.trim()) first.remove();
  let n = 0, sawTeams = false; const errors = [];
  for (const f of e.target.files) {
    $("#status").textContent = "Reading " + f.name + " …";
    const r = await fetch("/api/parse", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({filename:f.name, data:await b64(f), mode:$("#split").value})});
    const d = await r.json();
    if(d.error){ errors.push(d.error); continue; }   // shown after the summary, so later files can't hide it
    if(d.teams){                                   // a Teams status export: names + status, not student work
      TEAMS = d.teams;
      if(TEAMS.assignment) $("#atitle").value = TEAMS.assignment;
      sawTeams = true; continue;
    }
    if(d.forms){                                   // a Microsoft Forms response export: one card per student, answers only
      if(d.forms.anonymous){ errors.push(f.name + ": " + d.forms.notes[0]); continue; }
      d.forms.students.forEach(s => {
        const c = addStudent(s.name, s.work); n++;
        if(s.points){ const t = document.createElement("div"); t.className = "formsnote status";
          t.textContent = "Forms auto-score: " + s.points + " points. Not a level, and not sent to the model."; c.querySelector(".work").after(t); }
      });
      d.forms.notes.forEach(msg => errors.push(f.name + ": " + msg));
      if(!d.forms.students.length) errors.push(f.name + ": no responses with answers were found.");
      continue;
    }
    d.students.forEach(s => { addStudent(s.name, s.work); n++; });
  }
  if(n && ROSTER.length) matchAll(true);
  else if(sawTeams && !n) $("#status").textContent = "Teams status export loaded: " + TEAMS.students.length + " students. Now upload the students' work (or paste it), and each card will show its Teams status.";
  else if(n) $("#status").textContent = n + " student" + (n===1?"":"s") + " loaded. Choose a course to match them to the class list, then check the work and click Generate.";
  else $("#status").textContent = "";
  if(!document.querySelector(".student")) addStudent();   // nothing loaded: put back the blank card removed above
  errors.forEach(msg => { const s = document.createElement("div"); s.className = "err"; s.textContent = msg; $("#status").append(s); });
  applyTeams();
  e.target.value = "";
};
function showErr(msg){ $("#status").textContent = ""; const s = document.createElement("span"); s.className = "err"; s.textContent = msg; $("#status").append(s); }
function loadAssessList(){
  fetch("/api/assessments").then(r=>r.json()).then(d=>{
    if($("#assess") === document.activeElement) return;   // don't swap options under an open menu
    const sel = $("#assess"), folders = d.folders || [];
    sel.replaceChildren(new Option(d.error ? "Assessment folder unreadable" : folders.length ? "Load from Assessment folder…" : "No Assessment folders found", ""));
    folders.forEach(f => sel.add(new Option(f.label, f.path)));   // text, not HTML: folder names can contain < or &
    sel.title = d.error || "Student files saved under Desktop/Teaching/Assessment";
  }).catch(() => {});
}
loadAssessList();
window.addEventListener("focus", loadAssessList);   // pick up folders saved while you were in another app
$("#assess").onchange = async e => {
  const path = e.target.value; if(!path) return;
  e.target.value = "";
  // The open assignment autosaves every card into its own session, so another assignment's folder must not be loaded into it.
  const fa = window.feedbackAssignment, own = fa && fa.sessionFolder ? fa.sessionFolder() : null;
  if(own === "") return showErr("The open assignment is still opening its saved session. Try again in a moment.");
  if(own !== null && own.toLowerCase() !== path.toLowerCase())
    return showErr("Not loaded: " + path.split("/").join(" › ") + " is not the open assignment's folder (" + own.split("/").join(" › ") +
      "), and its work would be saved into the open assignment. Open the matching assignment, or choose — New assignment —, then load the folder.");
  $("#status").textContent = "Reading " + path + " …";
  let d;
  try { d = await (await fetch("/api/load", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({path})})).json(); }
  catch(err){ return showErr("Couldn't reach the app to read " + path + "."); }
  if(d.error) return showErr(d.error);
  // Assessment/<year>/<quarter>/<course>/<assignment>: pick that course (and quarter) from the Course Hub list and load its class list
  const parts = path.split("/"), qd = parts.find(x => /^Q\d$/.test(x)), cd = qd ? parts[parts.indexOf(qd) + 1] : "";
  const ci = COURSES.findIndex(c => c.name === cd || courseLabel(c) === cd);
  if(ci >= 0 && String(ci) !== $("#course").value){
    if([...$("#quarter").options].some(o => o.value === qd)) $("#quarter").value = qd;
    renderCourses(String(ci)); $("#course").value = String(ci); $("#course").dispatchEvent(new Event("change", {bubbles:true}));   // the page and the assignment bar both follow
    try { await window.rosterReady; } catch(e){}
  }
  const have = new Set([...document.querySelectorAll(".student")].map(c => c.querySelector(".name").value.trim() + "\n" + c.querySelector(".work").value.trim()));
  const fresh = d.students.filter(s => !have.has(s.name + "\n" + s.work));   // loading the same folder twice adds nothing
  const first = document.querySelector(".student");
  if(fresh.length && first && !first.querySelector(".work").value.trim() && !first.querySelector(".name").value.trim()) first.remove();
  let drafts = 0;
  fresh.forEach(s => { const c = addStudent(s.name, s.work); if(s.feedback && window.insertDraft){ window.insertDraft(c, s.feedback, 'imported'); drafts++; } });   // saved drafts become editable cards
  const dup = d.students.length - fresh.length, again = dup ? " (" + dup + " already on the page, skipped)" : "";
  if(fresh.length && ROSTER.length) matchAll(true);   // its class-list summary is the more useful status
  else $("#status").textContent = fresh.length + " student" + (fresh.length===1?"":"s") + " loaded from " + path + again + "." +
    (drafts ? " " + drafts + " saved draft" + (drafts===1?"":"s") + " loaded: read and edit each, then review before posting." : "") +
    (fresh.length ? " Choose a course to match them to the class list, then check the work and click Generate." : "");
  if(fresh.length && ROSTER.length && dup) $("#status").textContent += again;
  addMissingRosterStudents();   // after matching: every other roster student (nothing saved for them yet) gets a card too, so Class overview shows the whole class
  applyTeams();
  if(fresh.length && window.feedbackAssignment && window.feedbackAssignment.autoSetup) window.feedbackAssignment.autoSetup(path);   // link the Teams assignment and save, in the background
};
function csvCell(t){ return '"' + String(t).replace(/"/g,'""') + '"'; }
$("#dlteams").onclick = () => {
  const done = [...document.querySelectorAll(".student")].map(c => ({c, o: c.querySelector(".out"), t: teamsFor(c)}))
    .filter(x => x.o && !x.o.classList.contains("err"));
  const order = TEAMS ? TEAMS.students.map(s => s.name) : [];
  const pos = x => x.t ? order.indexOf(x.t.name) : -1;
  done.sort((a, b) => (pos(a) < 0 ? 1e9 : pos(a)) - (pos(b) < 0 ? 1e9 : pos(b)));   // Teams order; unmatched last
  const rows = [["Full Name", "Teams status", "Feedback"]].concat(done.map(x =>
    [x.t ? x.t.name : x.c.querySelector(".name").value, x.t ? x.t.status : "", x.o.innerText]));
  const title = ($("#atitle").value || "assignment").replace(/[^\w\- ]+/g, "").replace(/\s+/g, " ").trim() || "assignment";
  const blob = new Blob(["\ufeff" + rows.map(r => r.map(csvCell).join(",")).join("\n")], {type: "text/csv"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "feedback - " + title + ".csv"; a.click();
};
$("#dl").onclick = () => {
  const rows = [["Student","Feedback"]];
  document.querySelectorAll(".student").forEach(c => {
    const o = c.querySelector(".out"); if(o && !o.classList.contains("err")) rows.push([c.querySelector(".name").value, o.innerText]);
  });
  const blob = new Blob(["\ufeff" + rows.map(r=>r.map(csvCell).join(",")).join("\n")], {type:"text/csv"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "feedback.csv"; a.click();
};

$("#go").onclick = async () => {
  const rubric = $("#rubric").value.trim();
  const stds = [...document.querySelectorAll(".std:checked")].map(c=>c.value);
  if(!rubric && !stds.length){ $("#status").textContent = "Add an assignment description or tick a learning standard."; return; }
  let cards = [...document.querySelectorAll(".student")].filter(c => c.querySelector(".work").value.trim());
  applyTeams();
  const skipped = $("#skipret").checked ? cards.filter(c => c.dataset.tstatus === "Returned") : [];
  skipped.forEach(c => { c.querySelector(".result").innerHTML = '<div class="status">Skipped: already returned in Teams.</div>'; });
  cards = cards.filter(c => !skipped.includes(c));
  if(!cards.length){ $("#status").textContent = skipped.length ? "Everyone with work loaded is already Returned in Teams (untick the skip box to redo them)." : "Paste some student work first."; return; }
  $("#go").disabled = true;
  let i = 0, failed = 0;
  for (const c of cards) {
    if(window.feedbackStopRequested) break;
    i++;
    const name = c.querySelector(".name").value.trim() || "Student " + i;
    const res = c.querySelector(".result");
    $("#status").textContent = `Writing ${i} of ${cards.length}: ${name} …`;
    res.innerHTML = "";
    try {
      const r = await fetch("/api/generate", {method:"POST", headers:{"Content-Type":"application/json"},
        body: JSON.stringify({model:$("#model").value, rubric, worksheet:$("#worksheet").value, doc:$("#doc").value, standards:stds, grade:c.querySelector(".sgrade").value || $("#grade").value, term:$("#quarter").value ? SCHOOL_YEAR + " " + $("#quarter").value : "", length:$("#length").value, title:$("#atitle").value, label:name,
                              work:c.querySelector(".work").value, notes:c.querySelector(".notes").value, level:c.querySelector(".level").value,
                              assignment:(document.querySelector("#asg-pick")||{}).value||"", use_rubric:!!(document.querySelector("#use-rubric")&&document.querySelector("#use-rubric").checked)})});
      const d = await r.json();
      if(d.error) throw new Error(d.error);
      const out = document.createElement("div"); out.className = "out"; out.contentEditable = "true"; out.textContent = d.feedback.replace(/\*\*/g, "");  // plain text on the page, so Copy and the .csv files carry no asterisks
      const copy = document.createElement("button"); copy.textContent = "Copy"; copy.style.marginTop = "8px";
      copy.onclick = () => { navigator.clipboard.writeText(out.innerText); copy.textContent = "Copied"; setTimeout(()=>copy.textContent="Copy",1500); };
      res.append(out, copy);
      if(window.applySignal) window.applySignal(c, d);
    } catch(err) {
      failed++; res.innerHTML = '<div class="out err"></div>'; res.firstChild.textContent = err.message;
    }
  }
  $("#status").textContent = (window.feedbackStopRequested ? "Drafting stopped after " + i + " students. Existing drafts remain available." : failed ? "Drafting: " + failed + " of " + cards.length + " failed (see the red messages)." : "Drafting finished. Edit the feedback, then mark it reviewed. Posting is a separate step.") + (skipped.length ? " Skipped " + skipped.length + " already returned in Teams." : "");
  $("#go").disabled = false; $("#dl").disabled = false; $("#dlteams").disabled = false;
};
</script><link rel="stylesheet" href="/ui/workspace.css"><script src="/ui/workspace.js"></script><script src="/ui/assignment.js"></script><script src="/ui/jobs.js"></script><script src="/ui/collect.js"></script><script src="/ui/attachments.js"></script><script src="/ui/myschool.js"></script><script src="/ui/teams_post.js"></script><script src="/ui/messages.js"></script><script src="/ui/myschool_create.js"></script><script src="/ui/overview.js"></script><script src="/ui/patterns.js"></script><script src="/ui/vision.js"></script><script src="/ui/observe.js"></script></main></body></html>"""


ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


class Handler(BaseHTTPRequestHandler):
    def _host_ok(self):
        """Refuse any other Host: stops a web page using DNS rebinding to read class lists from this server."""
        if (self.headers.get("Host") or "").lower() in ALLOWED_HOSTS:
            return True
        self._send(403, {"error": "forbidden"})
        return False

    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_media(self, aid, sid, fname):
        """Stream one downloaded video to this page, with Range support so the player can seek."""
        try:
            load_assignment_record(aid)
            rec, d = _observation_folder(aid)
            stu = (_read_json(d / "evidence.json", {}).get("students") or {}).get(sid) or {}
            if not any(isinstance(i, dict) and i.get("name") == fname for i in (stu.get("items") or [])):
                return self._send(404, {"error": "not found"})   # only files the saved evidence list names for this student
            p = local_media_path(stu.get("name", ""), fname)
            if p is None:
                return self._send(404, {"error": "not found"})
            size = p.stat().st_size
            start, end = 0, size - 1
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1)); end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                end = min(end, size - 1)
                if start > end or start >= size:
                    self.send_response(416); self.send_header("Content-Range", f"bytes */{size}"); self.send_header("Content-Length", "0"); self.end_headers(); return
                self.send_response(206); self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", MEDIA_TYPES[p.suffix.lower()])
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            with open(p, "rb") as f:
                f.seek(start); left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk); left -= len(chunk)
        except (ValueError, FileNotFoundError):
            self._send(404, {"error": "not found"})
        except (BrokenPipeError, ConnectionResetError):
            pass   # the player closed the connection (seeking): normal

    def do_GET(self):
        if not self._host_ok():
            return
        if self.path.startswith("/api/local-media?"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            return self._send_media(q.get("assignment", [""])[0], q.get("student", [""])[0], q.get("file", [""])[0])
        if self.path == "/":
            self._send(200, PAGE.encode(), "text/html")
        elif self.path in ("/ui/workspace.css", "/ui/workspace.js", "/ui/assignment.js", "/ui/jobs.js", "/ui/collect.js", "/ui/attachments.js", "/ui/myschool.js", "/ui/teams_post.js", "/ui/messages.js", "/ui/myschool_create.js", "/ui/overview.js", "/ui/patterns.js", "/ui/vision.js", "/ui/observe.js"):
            asset = HERE / self.path.lstrip("/")
            self._send(200, asset.read_bytes(), "text/css" if asset.suffix == ".css" else "text/javascript")
        elif self.path == "/api/team-videos":
            self._send(200, {"videos": team_draft.video_files()})
        elif self.path == "/api/courses":
            try:
                cfg = course_data()
            except (OSError, ValueError) as e:
                return self._send(200, {"error": f"courses: {e}"})
            docs = list(load_standards())
            for c in cfg.get("courses", []):  # resolve department -> standards document name
                c["doc"] = next((d for d in docs if c.get("department") and d.lower().startswith(c["department"].lower())), "")
            self._send(200, {"courses": cfg.get("courses", []), "quarters": cfg.get("quarters", []),
                             "school_year": cfg.get("school_year", ""), "source": cfg.get("source", ""),
                             "note": cfg.get("note", "")})
        elif self.path.startswith("/api/roster"):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            try:
                students = roster_for(q.get("name", [""])[0], q.get("quarter", [""])[0])
                self._send(200, {"students": students})
            except RuntimeError as e:
                self._send(200, {"error": str(e)})
        elif self.path == "/api/assessments":
            try:
                self._send(200, {"folders": list_assessments()})
            except OSError as e:  # e.g. macOS hasn't allowed this app to read the Desktop
                self._send(200, {"folders": [], "error": f"Can't read {ASSESSMENT}: {e.strerror or e}. If macOS blocked it, allow "
                                                       "Terminal (or the launcher) under System Settings > Privacy & Security > Files and Folders."})
        elif self.path == "/api/assignments":
            self._send(200, {"assignments": list_assignment_records()})
        elif self.path.startswith("/api/assignments/"):
            try:
                self._send(200, {"assignment": load_assignment_record(urllib.parse.unquote(self.path.rsplit("/", 1)[1]))})
            except (ValueError, FileNotFoundError):
                self._send(200, {"error": "Assignment not found."})
        elif self.path.startswith(("/api/myschool/approved?", "/api/teams-post/approved?")):
            try:
                aid = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("assignment", [""])[0]
                rows = approved_for_posting(aid, destination="teams_pilot" if self.path.startswith("/api/teams-post/") else "myschool_pilot")
                return self._send(200, {"students":[{"student_id":s["student_id"], "name":s["name"], "level":s["level"]} for s in rows]})
            except Exception:
                return self._send(200, {"error":"Save and review this assignment before opening the posting pilot."})
        elif self.path == "/api/class-map":
            self._send(200, {"map": _read_json(CLASS_MAP, {})})
        elif self.path.startswith("/api/jobs"):
            try:
                if QUEUE is None:
                    raise RuntimeError("The job worker isn't running.")
                parts = urllib.parse.urlparse(self.path)
                if parts.path == "/api/jobs":
                    aid = urllib.parse.parse_qs(parts.query).get("assignment", [""])[0]
                    if aid != TEAMS_JOB_KEY:
                        load_assignment_record(aid)
                    return self._send(200, {"jobs": [_job_view(j) for j in QUEUE.list_for(aid)]})
                jid = parts.path.rsplit("/", 1)[1]
                if not JOB_ID.fullmatch(jid):
                    raise ValueError("bad job id")
                self._send(200, {"job": _job_view(QUEUE.get(jid, with_results=True))})
            except (ValueError, FileNotFoundError):
                self._send(200, {"error": "Job not found."})
            except Exception as e:
                self._send(200, {"error": _errtext(e)})
        elif self.path.startswith("/api/csv-folder?"):
            try:
                aid = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("assignment", [""])[0]
                self._send(200, csv_folder_view(aid))
            except (ValueError, FileNotFoundError):
                self._send(200, {"error": "Assignment not found."})
            except OSError as e:
                self._send(200, {"error": f"Can't read the CSV folder: {e.strerror or e}"})
        elif self.path.startswith("/api/evidence-listing?"):
            try:
                aid = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("assignment", [""])[0]
                load_assignment_record(aid)
                self._send(200, EVIDENCE.status(aid))
            except (ValueError, FileNotFoundError):
                self._send(200, {"error": "Assignment not found."})
        elif self.path.startswith("/api/observations?"):
            try:
                aid = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("assignment", [""])[0]
                self._send(200, observations_view(aid))
            except (ValueError, FileNotFoundError) as e:
                self._send(200, {"error": str(e) if isinstance(e, ValueError) and "session" in str(e) else "Assignment not found."})
            except OSError as e:
                self._send(200, {"error": f"Can't read the saved observations: {e.strerror or e}"})
        elif self.path.startswith("/api/session?"):
            try:
                aid = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("assignment", [""])[0]
                self._send(200, load_session(aid))
            except (ValueError, FileNotFoundError):
                self._send(200, {"error": "Assignment not found."})
            except OSError as e:
                self._send(200, {"error": f"Can't read the saved session: {e.strerror or e}"})
        elif self.path == "/api/standards":
            docs = load_standards()
            self._send(200, {d: [{"id": x["id"], "label": x["label"]} for x in v] for d, v in docs.items()})
        elif self.path == "/api/models":
            models, offline = [], []
            for b, info in fb.BACKENDS.items():
                try:
                    names = fb.list_models(b)
                except Exception:  # not running, or answered with an error: leave it out and say so on the page
                    offline.append(info["label"])
                    continue
                models += [{"id": fb.model_id(b, n), "name": n, "engine": info["label"]} for n in names]
            if not models:
                self._send(200, {"error": "Can't reach Ollama or LM Studio. Start Ollama (`ollama serve` or the Ollama app) "
                                          "or LM Studio's server, then reload."})
            else:
                ids = [m["id"] for m in models]
                self._send(200, {"models": models, "offline": offline,
                                 "default": fb.DEFAULT_MODEL if fb.DEFAULT_MODEL in ids else ids[0]})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok():
            return
        origin = self.headers.get("Origin")        # every POST: JSON from this app's own page only (no cross-site form posts)
        if not self.headers.get("Content-Type", "").startswith("application/json") or \
                (origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")):
            return self._send(403, {"error": "forbidden"})
        if self.path == "/api/presence":
            try:
                n = int(self.headers.get("Content-Length", 0))
                b = json.loads(self.rfile.read(min(n, 2000)) or b"{}")
                return self._send(200, {"others": presence(b.get("tab"), b.get("assignment"), b.get("leaving") is True)})
            except (ValueError, TypeError, AttributeError):
                return self._send(200, {"error": "Bad presence report."})
        if self.path == "/api/parse":
            p = {}
            try:
                n = int(self.headers.get("Content-Length", 0))
                p = json.loads(self.rfile.read(n))
                rows = parse_upload(p["filename"], base64.b64decode(p["data"]), p.get("mode", "auto"))
                if isinstance(rows, dict):                      # Teams status export
                    return self._send(200, rows)
                if not rows:                                    # say why, rather than silently loading nothing
                    why = ("no text found. It may be a scanned image: export it as a text PDF or .docx, or paste the work in"
                           if p["filename"].lower().endswith(".pdf") else "no student work found in this file")
                    return self._send(200, {"error": f"{p['filename']}: {why}."})
                return self._send(200, {"students": [{"name": a, "work": b} for a, b in rows]})
            except Exception as e:
                return self._send(200, {"error": f"{p.get('filename', 'file')}: {type(e).__name__}: {e}"})
        if self.path == "/api/transcribe":
            p = {}
            try:
                n = int(self.headers.get("Content-Length", 0))
                if n > 14_000_000:
                    return self._send(200, {"error": "That image is too large."})
                p = json.loads(self.rfile.read(n))
                res = vision_read.transcribe(base64.b64decode(p["data"]), str(p.get("model", "")))
                return self._send(200, res)
            except vision_read.VisionError as e:
                return self._send(200, {"error": str(e)})
            except Exception as e:                                  # never echo the file name or content into the message
                return self._send(200, {"error": f"Couldn't read that image ({type(e).__name__})."})
        if self.path == "/api/load":
            try:
                n = int(self.headers.get("Content-Length", 0))
                rows = load_assessment(json.loads(self.rfile.read(n))["path"])
                if not rows:
                    return self._send(200, {"error": "No student work found in that folder."})
                return self._send(200, {"students": [{"name": a, "work": b, "feedback": c} for a, b, c in rows]})
            except Exception as e:
                return self._send(200, {"error": _errtext(e)})
        if self.path in ("/api/assignments", "/api/assignments/archive", "/api/class-map", "/api/session", "/api/session-move", "/api/observations", "/api/observation-claims", "/api/evidence-listing", "/api/csv-folder") or self.path.startswith("/api/jobs"):
            # Saving needs a JSON request from this app's own page: another website can't send one without the
            # browser asking first (a preflight this server never approves), and a stated Origin must be this app.
            origin = self.headers.get("Origin")
            if not self.headers.get("Content-Type", "").startswith("application/json") or \
                    (origin and origin not in (f"http://127.0.0.1:{PORT}", f"http://localhost:{PORT}")):
                return self._send(403, {"error": "forbidden"})
            try:
                n = int(self.headers.get("Content-Length", 0))
                if n > (20_000_000 if self.path == "/api/session" or self.path.startswith("/api/jobs") else 500_000):
                    raise ValueError("too large")
                body = json.loads(self.rfile.read(n))
                if self.path == "/api/assignments/archive":
                    try:
                        return self._send(200, set_assignment_archived(str(body.get("id", "")), bool(body.get("archived"))))
                    except (ValueError, FileNotFoundError):
                        return self._send(200, {"error": "Assignment not found."})
                if self.path == "/api/assignments":
                    try:
                        saved = save_assignment_record(body.get("assignment") or {}, body.get("baseVersion"))
                        if csv_submission(saved):
                            try:                    # Forms / SharePoint: its CSV folder exists from the first save
                                csv_folder(saved["id"], create=True)
                            except OSError:
                                pass                # shown (and made) again from the Design step; the save itself stands
                        return self._send(200, {"assignment": saved})
                    except VersionConflict as c:
                        return self._send(409, {"error": "This assignment was saved somewhere else after this page opened it.",
                                                "conflict": True, "current": c.current})
                if self.path.startswith("/api/jobs"):
                    if self.path == "/api/jobs":
                        enqueue = {"attachment_collect": enqueue_attachment_job, "myschool_create": enqueue_myschool_create_job, "teams_create": enqueue_teams_create_job, "forms_create": enqueue_forms_create_job, "teams_read": enqueue_teams_job, "onenote_read": enqueue_onenote_job, "onenote_class": enqueue_onenote_class_job, "csv_collect": enqueue_csv_collect_job, "teams_students": enqueue_teams_students_job, "myschool": enqueue_myschool_job, "teams_post": enqueue_teams_post_job, "teams_batch": enqueue_teams_batch_job, "teams_chat": enqueue_teams_chat_job, "myschool_batch": enqueue_myschool_batch_job}.get(body.get("type"), enqueue_draft_job)
                        return self._send(200, {"job": _job_view(enqueue(body))})
                    _, _, _, jid, action = self.path.split("/")
                    if not JOB_ID.fullmatch(jid) or QUEUE is None:
                        raise ValueError("bad job id")
                    if action == "resume" and QUEUE.get(jid)["type"].startswith(NOT_RESUMABLE):
                        raise ValueError("Posting jobs are not resumed. Check the destination and create a fresh preview.")
                    if action == "cancel":
                        job = QUEUE.cancel(jid)
                    elif action == "resume":
                        job = QUEUE.resume(jid)
                    elif action == "attachment-imported":
                        job = QUEUE.mark_attachment_imported(jid, str(body.get("key", "")), body.get("indexes"))
                    elif action == "delivered":
                        job = QUEUE.mark_delivered(jid, [str(k) for k in body.get("keys", [])])
                    else:
                        raise ValueError("unknown action")
                    return self._send(200, {"job": _job_view(job)})
                if self.path == "/api/observations":
                    try:
                        return self._send(200, observations_save(str(body.get("assignment", "")), body.get("students"), body.get("baseVersion")))
                    except observe.ObservationConflict as c:
                        return self._send(409, {"error": "These observations were saved somewhere else after this page opened them.",
                                                "conflict": True, "current": c.current})
                if self.path == "/api/observation-claims":
                    return self._send(200, observation_claims(body))
                if self.path == "/api/evidence-listing":
                    return self._send(200, evidence_listing_start(body))
                if self.path == "/api/csv-folder":
                    return self._send(200, open_csv_folder(str(body.get("assignment", ""))))
                if self.path == "/api/session-move":
                    return self._send(200, move_session(str(body.get("assignment", ""))))
                if self.path == "/api/session":
                    try:
                        return self._send(200, save_session(str(body.get("assignment", "")), body.get("students"), body.get("baseVersion")))
                    except SessionConflict as c:
                        return self._send(409, {"error": "This session was saved somewhere else after this page opened it.",
                                                "conflict": True, "current": c.current})
                return self._send(200, {"map": save_class_mapping(body)})
            except FileNotFoundError:
                return self._send(200, {"error": "Not found: that assignment or job doesn't exist."})
            except Exception as e:
                return self._send(200, {"error": _errtext(e)})
        if self.path in ("/api/criteria-check", "/api/class-patterns"):
            try:
                n = int(self.headers.get("Content-Length", 0))
                if n > 500_000:
                    raise ValueError("too large")
                body = json.loads(self.rfile.read(n))
                return self._send(200, criteria_check_for(body) if self.path == "/api/criteria-check" else class_patterns_for(body))
            except Exception as e:
                return self._send(200, {"error": _errtext(e)})
        if self.path == "/api/level-check":
            try:
                n = int(self.headers.get("Content-Length", 0))
                if n > 4_000_000:
                    raise ValueError("too large")
                return self._send(200, level_check(json.loads(self.rfile.read(n))))
            except Exception as e:
                return self._send(200, {"error": _errtext(e)})
        if self.path == "/api/worksheet-read":
            try:
                n = int(self.headers.get("Content-Length", 0))
                if n > 20_000:
                    raise ValueError("too large")
                return self._send(200, read_worksheet_link(json.loads(self.rfile.read(n)).get("url", "")))
            except Exception as e:
                return self._send(200, {"error": _errtext(e)})
        if self.path not in ("/api/generate", "/api/team-draft"):
            return self._send(404, {"error": "not found"})
        p = {}
        try:
            n = int(self.headers.get("Content-Length", 0))
            p = json.loads(self.rfile.read(n))
            self._send(200, {"feedback": draft_team_for(p)} if self.path == "/api/team-draft" else draft_result(p))
        except (urllib.error.URLError, ConnectionError):
            engine, _ = fb.split_model(p.get("model", ""))
            self._send(200, {"error": fb.unreachable(engine) + ", then click Generate again."})
        except RuntimeError as e:  # the engine answered with its own error message (e.g. LM Studio couldn't load the model)
            self._send(200, {"error": str(e)})
        except Exception as e:  # surface any failure to the page
            self._send(200, {"error": _errtext(e)})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    url = f"http://{HOST}:{PORT}"
    try:
        srv = ThreadingHTTPServer((HOST, PORT), Handler)
    except OSError:
        print(f"Student Feedback is already running at {url} - opening it in your browser.")
        webbrowser.open(url)
        raise SystemExit(0)
    start_worker()
    print(f"Student Feedback running at {url}  (Ctrl+C to stop)")
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
