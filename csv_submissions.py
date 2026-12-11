"""Student work that arrives as a downloaded table: a Microsoft Forms response export or a SharePoint list export.

Each assignment set to Forms and/or SharePoint submission has one fixed folder for these files, inside its own
Assessment folder:

    ~/Desktop/Teaching/Assessment/<year>/<term>/<course>/<assignment>/csv/

The teacher downloads the responses (.csv, or the .xlsx Forms gives) into that folder; read_folder() turns every
file there into one entry per student and matches each to the class list with stage_submissions.match_student, the
same matcher the other collectors use. A row it cannot match confidently is flagged with the reason, never guessed.

Local and read-only: this never contacts Forms or SharePoint and never changes or deletes the files it reads.
"""
import csv
import hashlib
import io
import re
from pathlib import Path

import forms_import
import stage_submissions as S

FOLDER = "csv"                                       # the subfolder of the assignment's Assessment folder
TYPES = ("forms", "sharepoint", "forms_sharepoint")  # design.submission.type values whose work comes in as a table
SUFFIXES = (".csv", ".xlsx")
MAX_FILES, MAX_BYTES = 20, 10 * 1024 * 1024
MAX_ROWS, MAX_COLS, MAX_ANSWER = forms_import.MAX_ROWS, forms_import.MAX_COLS, forms_import.MAX_ANSWER

# SharePoint list export columns that name who submitted (first found wins), and bookkeeping columns kept out of the work.
NAME_COLS = ("student", "student name", "name", "full name", "display name", "submitted by", "created by", "author")
FIRST_COLS, LAST_COLS = ("first name", "given name", "firstname"), ("last name", "surname", "family name", "lastname")
SP_META = {"id", "item type", "path", "url path", "created", "modified", "modified by", "created by", "author", "editor",
           "content type", "version", "attachments", "compliance asset id", "app created by", "app modified by",
           "label applied", "retention label", "retention label applied", "folder child count", "item child count",
           "type", "file size", "sharing", "email", "e-mail", "student email", "email address", "user email",
           "_uiversionstring", "edit", "item is a record", "label setting"}


def _norm(h):
    return re.sub(r"\s+", " ", (h or "").strip()).lower()


def is_table_file(name):
    return Path(name).suffix.lower() in SUFFIXES and not name.startswith((".", "~$"))


def decode(raw):
    """CSV bytes -> text. Forms and SharePoint write UTF-8 (often with a BOM); a file re-saved by Excel may be Windows-1252."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def rows_of(name, raw, xlsx_reader=None):
    """A file's rows (lists of str), blank rows dropped. For .xlsx the first sheet with any content is used."""
    if Path(name).suffix.lower() == ".xlsx":
        if xlsx_reader is None:
            raise ValueError("this app can't read .xlsx here")
        sheets = xlsx_reader(raw)
        rows = next((r for r in sheets.values() if any(any((c or "").strip() for c in x) for x in r)), [])
    else:
        text = decode(raw)
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(io.StringIO(text), dialect))
    return [[str(c or "") for c in r] for r in rows if any((c or "").strip() for c in r)]


def sharepoint_students(rows):
    """A SharePoint list export (or any table with a name column) -> the same shape as forms_import.forms_students:
    {"anonymous": False, "students": [{"name", "work", "points", "has_name"}], "notes": [str]}."""
    if not rows:
        return {"anonymous": False, "students": [], "notes": ["The file is empty."]}
    head = rows[0][:MAX_COLS]
    low = [_norm(h) for h in head]
    notes = []
    if len(rows[0]) > MAX_COLS:
        notes.append(f"Only the first {MAX_COLS} columns were read.")
    body = rows[1:]
    if len(body) > MAX_ROWS:
        notes.append(f"Only the first {MAX_ROWS} rows were read ({len(body) - MAX_ROWS} left out).")
        body = body[:MAX_ROWS]
    pick = lambda names: next((low.index(n) for n in names if n in low), None)
    first_i, last_i = pick(FIRST_COLS), pick(LAST_COLS)
    name_i = pick(NAME_COLS)
    name_cols = {i for i in (name_i, first_i, last_i) if i is not None}
    if not name_cols:
        notes.append("No column names the student (looked for Student, Name, Created By or First/Last name), so no row can be matched.")
    q_idx = [i for i, h in enumerate(low) if i not in name_cols and h not in SP_META and not h.startswith("_") and head[i].strip()]
    if not q_idx:
        notes.append("No answer columns were found in this file.")
    cell = lambda r, i: forms_import._clean(r[i]) if i is not None and i < len(r) else ""
    latest, order, empty, repeats, unnamed, truncated = {}, [], 0, 0, 0, 0
    for n, r in enumerate(body, 1):
        parts = []
        for i in q_idx:
            v = cell(r, i)
            if len(v) > MAX_ANSWER:
                v, truncated = v[:MAX_ANSWER] + " […cut]", truncated + 1
            parts.append((head[i].strip(), v or "(no answer)"))
        if not any(v != "(no answer)" for _, v in parts):
            empty += 1
            continue
        name = " ".join(x for x in (cell(r, first_i), cell(r, last_i)) if x) if first_i is not None and last_i is not None else ""
        name = name or cell(r, name_i)
        name = re.sub(r"\s*<[^>]*@[^>]*>\s*$", "", name).strip()      # "Ada Example <ada@school>" -> "Ada Example"
        has_name = bool(name)
        if not has_name:
            unnamed += 1
            name = f"Row {n}"
        entry = {"name": name, "work": "\n\n".join(f"{q}: {a}" for q, a in parts), "points": "", "has_name": has_name}
        key = name.casefold() if has_name else f"#{n}"
        if key in latest:
            repeats += 1
            order.remove(key)
        latest[key] = entry
        order.append(key)
    if repeats:
        notes.append(f"{repeats} student{'s' if repeats != 1 else ''} appear more than once. The last row in the file was loaded; check it is the one that counts.")
    if empty:
        notes.append(f"{empty} row{'s' if empty != 1 else ''} with no answers {'were' if empty != 1 else 'was'} skipped.")
    if unnamed and name_cols:
        notes.append(f"{unnamed} row{'s have' if unnamed != 1 else ' has'} no name.")
    if truncated:
        notes.append(f"{truncated} very long answer{'s were' if truncated != 1 else ' was'} cut at {MAX_ANSWER} characters.")
    return {"anonymous": False, "students": [latest[k] for k in order], "notes": notes}


def read_table(name, raw, xlsx_reader=None):
    """One file -> {"source": "forms"|"sharepoint", "students": [...], "notes": [...]}."""
    rows = rows_of(name, raw, xlsx_reader)
    forms = forms_import.forms_students(rows)
    if forms is not None:
        return {"source": "forms", **forms}
    return {"source": "sharepoint", **sharepoint_students(rows)}


def folder_files(folder):
    """The table files in the folder, oldest first (so a later download is read last): [Path]. Never follows symlinks."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    out = [p for p in folder.iterdir() if is_table_file(p.name) and p.is_file() and not p.is_symlink()]
    return sorted(out, key=lambda p: (p.stat().st_mtime, p.name))


def listing(folder):
    return [{"name": p.name, "bytes": p.stat().st_size, "modified": p.stat().st_mtime} for p in folder_files(folder)]


def read_folder(folder, roster, xlsx_reader=None):
    """Every table file in the folder -> entries matched to the class list.

    Returns {"files": [{"name", "source", "students", "notes"}], "entries": [{"name", "work", "match", "reason",
    "sources": [{"file", "source"}], "points", "sha"}], "notes": [str]}. "match" is the class-list student or None;
    when None, "reason" says why. One student's rows from different files (a Forms part and a SharePoint part) become
    one entry. Two rows in one file that both match the same student are both flagged, since picking one would be a guess."""
    files, notes, raw_entries = [], [], []
    paths = folder_files(folder)
    if len(paths) > MAX_FILES:
        notes.append(f"Only the {MAX_FILES} oldest files were read ({len(paths) - MAX_FILES} left out).")
        paths = paths[:MAX_FILES]
    for p in paths:
        try:
            if p.stat().st_size > MAX_BYTES:
                raise ValueError(f"larger than {MAX_BYTES // (1024 * 1024)} MB")
            t = read_table(p.name, p.read_bytes(), xlsx_reader)
        except Exception as e:                       # one bad file stops only itself
            files.append({"name": p.name, "source": "", "students": 0, "notes": [f"Couldn't read it: {e}"]})
            continue
        files.append({"name": p.name, "source": t["source"], "students": len(t["students"]), "notes": t["notes"]})
        for s in t["students"]:
            raw_entries.append({**s, "file": p.name, "source": t["source"]})
    # match each row; within one file, two rows on one student are both flagged
    for e in raw_entries:
        e["match"], e["reason"] = (S.match_student(e["name"], roster) if e["has_name"] else (None, "no name in this row"))
    seen = {}
    for e in raw_entries:
        if e["match"]:
            seen.setdefault((e["file"], e["match"]["id"]), []).append(e)
    for (_, _), group in seen.items():
        if len(group) > 1:
            who = f"{group[0]['match']['first']} {group[0]['match']['last']}"
            for e in group:
                e["match"], e["reason"] = None, f"more than one row in this file matches {who}"
    # one entry per student: matched rows by class-list id, unmatched named rows by exact name, unnamed rows alone
    merged, order = {}, []
    for e in raw_entries:
        key = ("id", e["match"]["id"]) if e["match"] else ("name", e["name"].casefold()) if e["has_name"] else ("row", id(e))
        if key not in merged:
            merged[key] = []
            order.append(key)
        merged[key].append(e)
    entries = []
    for key in order:
        group = merged[key]
        first = group[0]
        work = first["work"] if len(group) == 1 else "\n\n".join(f"[{e['source'].title()}: {e['file']}]\n{e['work']}" for e in group)
        m = first["match"]
        entries.append({"name": f"{m['first']} {m['last']}" if m else first["name"], "typed_name": first["name"], "work": work,
                        "match": {"id": m["id"], "first": m["first"], "last": m["last"]} if m else None,
                        "reason": "" if m else first["reason"] or "no confident class-list match",
                        "sources": [{"file": e["file"], "source": e["source"]} for e in group],
                        "points": "; ".join(e["points"] for e in group if e["points"]),
                        "sha": hashlib.sha256(work.encode("utf-8")).hexdigest()[:16]})
    return {"files": files, "entries": entries, "notes": notes}
