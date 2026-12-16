"""Forms / SharePoint submissions: responses downloaded as CSV into the assignment's own csv/ folder, read into cards.
  A. csv_submissions: Forms and SharePoint list exports -> one entry per student, matched to the class list, unmatched flagged;
  B. the app: the fixed folder, its endpoints, the csv_collect job, and what the journal keeps;
  C. the page: the Design step's submission choice and folder, and the Collect dialog filling cards.
Everything is invented and runs in a temporary HOME on a spare port; nothing contacts Forms, SharePoint or Course Hub."""
import csv, io, json, os, sqlite3, sys, tempfile, threading, time, urllib.request
from pathlib import Path
from _common import APPDIR, LAUNCH, SHOTS, guard, guard_app, block_live_browser
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class O(BaseHTTPRequestHandler):   # stand-in model server (the page asks which models exist)
    def _j(self, o):
        b = json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self._j({"/api/tags": {"models": [{"name": "qwen2.5:14b"}]}, "/api/ps": {"models": []}}.get(self.path, {}))
    def do_POST(self): self.rfile.read(int(self.headers.get("Content-Length", 0))); self._j({"message": {"content": "x"}})
    def log_message(self, *a): pass
model = ThreadingHTTPServer(("127.0.0.1", 0), O)
os.environ["OLLAMA_URL"] = os.environ["LMSTUDIO_URL"] = f"http://127.0.0.1:{model.server_port}"
threading.Thread(target=model.serve_forever, daemon=True).start()
import app, csv_submissions as C, teams_read as T
guard_app(app, HOME); block_live_browser(T)
ok_all = []
def check(label, cond, extra=""):
    ok_all.append(bool(cond)); print(("PASS " if cond else "FAIL ") + label + (("  | " + str(extra)[:220]) if extra != "" else ""))

M = "ZQ-CSV-MARK"
ROSTER = [{"id": "s1", "first": "Juniper", "last": "Quill"}, {"id": "s2", "first": "Orrin", "last": "Vale"},
          {"id": "s3", "first": "Mira", "last": "Fenwick"}, {"id": "s4", "first": "Tobin", "last": "Ashgrove"}]
FORMS_HEAD = ["Id", "Start time", "Completion time", "Email", "Name", "Total points", "Quiz feedback", "What is a prototype?", "Points - What is a prototype?", "Name two materials."]
def frow(i, name, a1, a2, pts="2"): return [str(i), "12/1/26 9:00", "12/1/26 9:10", "x@example.test", name, pts, "", a1, "1", a2]
def to_csv(rows, delim=","):
    b = io.StringIO(); csv.writer(b, delimiter=delim).writerows(rows); return b.getvalue()
FORMS_CSV = to_csv([FORMS_HEAD, frow(1, "Juniper Quill", f"{M}-J1 A first model to test an idea.", "Cardboard; foam"),
                    frow(2, "Orrin Vale", f"{M}-O1 A drawing.", "Clay"), frow(3, "Zed Stranger", f"{M}-Z1 Not in this class.", "Wood")])
SP_HEAD = ["Title", "Reflection", "Link to my project", "Created By", "Created", "Modified", "Modified By", "Item Type", "Path", "ID"]
SP_CSV = to_csv([SP_HEAD, ["Stage 2", f"{M}-J2 I tested two fabrics.", "https://example.test/j", "Juniper Quill", "2026-12-02", "2026-12-02", "Juniper Quill", "Item", "sites/x/Lists/y", "7"],
                 ["Stage 2", f"{M}-M2 My roll-top bag kept the rain out.", "", "Mira Fenwick <mira@example.test>", "2026-12-02", "2026-12-02", "Mira Fenwick", "Item", "sites/x/Lists/y", "8"],
                 ["", "", "", "Tobin Ashgrove", "2026-12-02", "2026-12-02", "Tobin Ashgrove", "Item", "sites/x/Lists/y", "9"]])

# ------------------------------------------------------------------------------------------- A. reading the tables
t = C.read_table("forms.csv", FORMS_CSV.encode("utf-8-sig"))
check("A1 a Forms CSV export is recognised (BOM and all) and gives one entry per named response", t["source"] == "forms" and [s["name"] for s in t["students"]] == ["Juniper Quill", "Orrin Vale", "Zed Stranger"], t)
check("  Forms' own columns stay out of the work; the auto-score is kept on the side", "12/1/26" not in t["students"][0]["work"] and "example.test" not in t["students"][0]["work"] and t["students"][0]["points"] == "2")
t = C.read_table("list.csv", SP_CSV.encode("utf-8"))
sp = {s["name"]: s for s in t["students"]}
check("A2 a SharePoint list export is read: the Created By column names the student", t["source"] == "sharepoint" and set(sp) == {"Juniper Quill", "Mira Fenwick"}, list(sp))
check("  answer columns are kept with their headings; SharePoint's bookkeeping columns are not",
      sp["Juniper Quill"]["work"] == f"Title: Stage 2\n\nReflection: {M}-J2 I tested two fabrics.\n\nLink to my project: https://example.test/j"
      and all(x not in sp["Juniper Quill"]["work"] for x in ("2026-12-02", "sites/x", "Item Type", "Modified")), sp["Juniper Quill"]["work"])
check("  a name written with an address ('Name <mail>') keeps only the name", "Mira Fenwick" in sp and "@" not in "".join(sp))
check("  a row whose answers are all empty is skipped and the teacher is told", "Tobin Ashgrove" not in sp and any("no answers" in n for n in t["notes"]), t["notes"])
t = C.read_table("names.csv", to_csv([["First name", "Last name", "Answer"], ["Orrin", "Vale", "semi"]], ";").encode())
check("A3 First/Last name columns and a semicolon-separated file are understood", t["students"] and t["students"][0]["name"] == "Orrin Vale" and t["students"][0]["work"] == "Answer: semi", t)
t = C.read_table("excel.csv", "Name,Answer\nMira Fenwick,caf\xe9 au lait\n".encode("cp1252"))
check("A4 a CSV re-saved by Excel in Windows-1252 is still read", t["students"][0]["work"] == "Answer: caf\xe9 au lait", t)
t = C.read_table("nonames.csv", b"Reflection,Score\nGood work,3\n")
check("A5 a table with no name column says so, and its rows are kept unnamed (to be flagged)", any("No column names the student" in n for n in t["notes"]) and not t["students"][0]["has_name"], t)

import zipfile
def xlsx_bytes(rows):   # a minimal workbook, as in test_forms_import
    col = lambda n: chr(65 + n)
    esc = lambda t: t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    sheet = "".join(f'<row r="{ri}">' + "".join(f'<c r="{col(ci)}{ri}" t="inlineStr"><is><t>{esc(v)}</t></is></c>' for ci, v in enumerate(r)) + "</row>" for ri, r in enumerate(rows, 1))
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{sheet}</sheetData></worksheet>')
    return b.getvalue()
FROWS = list(csv.reader(io.StringIO(FORMS_CSV)))
tx = C.read_table("forms.xlsx", xlsx_bytes(FROWS), app.read_xlsx)
check("A5b the .xlsx Forms gives reads the same as its .csv", tx["source"] == "forms" and tx["students"] == C.read_table("forms.csv", FORMS_CSV.encode())["students"], tx["notes"])
d = Path(tempfile.mkdtemp(dir=HOME))
(d / "1-forms.csv").write_text(FORMS_CSV, encoding="utf-8"); time.sleep(0.02)
(d / "2-list.csv").write_text(SP_CSV, encoding="utf-8")
(d / "notes.txt").write_text("not a table"); (d / "~$lock.csv").write_text("x"); (d / ".hidden.csv").write_text("x")
before = {p.name: (p.stat().st_mtime, p.read_bytes()) for p in d.iterdir()}
got = C.read_folder(d, ROSTER)
by = {e["name"]: e for e in got["entries"]}
check("A6 only the .csv/.xlsx files are read (no .txt, Office lock or hidden files)", [f["name"] for f in got["files"]] == ["1-forms.csv", "2-list.csv"], got["files"])
check("A7 every row is matched to the class list with the shared matcher; the card name is the class list's", by["Orrin Vale"]["match"] == {"id": "s2", "first": "Orrin", "last": "Vale"} and by["Mira Fenwick"]["match"]["id"] == "s3")
check("A8 a student's Forms row and SharePoint row become one entry, each part labelled with its file",
      by["Juniper Quill"]["match"]["id"] == "s1" and f"[Forms: 1-forms.csv]\n" in by["Juniper Quill"]["work"] and f"[Sharepoint: 2-list.csv]\n" in by["Juniper Quill"]["work"]
      and f"{M}-J1" in by["Juniper Quill"]["work"] and f"{M}-J2" in by["Juniper Quill"]["work"] and len(by["Juniper Quill"]["sources"]) == 2, by["Juniper Quill"]["work"][:200])
check("A9 a row not on the class list is flagged with the reason, not guessed", by["Zed Stranger"]["match"] is None and "no confident" in by["Zed Stranger"]["reason"], by["Zed Stranger"])
check("A10 the folder's files are never changed", {p.name: (p.stat().st_mtime, p.read_bytes()) for p in d.iterdir()} == before)
dd = Path(tempfile.mkdtemp(dir=HOME))
(dd / "x.csv").write_text(to_csv([["Name", "Answer"], ["Juniper Quill", "one"], ["Quill, Juniper", "two"]]))
got = C.read_folder(dd, ROSTER)
check("A11 two rows in one file that both match one student are both flagged (no picking)", all(e["match"] is None and "more than one row" in e["reason"] for e in got["entries"]) and len(got["entries"]) == 2, got["entries"])
got = C.read_folder(dd, [])
check("A12 with no class list every row is flagged", all(e["match"] is None and e["reason"] == "no roster available" for e in got["entries"]))
(dd / "x.csv").write_bytes(b"\x00\x01garbage" * 10)
got = C.read_folder(dd, ROSTER)
check("A13 a damaged file stops only itself and is not matched to anyone", len(got["files"]) == 1 and all(e["match"] is None for e in got["entries"]), got)

# ------------------------------------------------------------------------------------------- B. the app
app.APP_DATA.mkdir(parents=True, exist_ok=True); app.ASSIGNMENTS_DIR.mkdir(parents=True, exist_ok=True)
app.start_worker()
srv = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
app.PORT = srv.server_port; app.ALLOWED_HOSTS = {f"127.0.0.1:{app.PORT}", f"localhost:{app.PORT}"}
threading.Thread(target=srv.serve_forever, daemon=True).start(); time.sleep(0.3)
BASE = f"http://127.0.0.1:{app.PORT}"
def call(method, path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"} if method == "POST" else {}, method=method)
    with urllib.request.urlopen(req) as r: return json.load(r)
def wait(fn, secs=20):
    end = time.time() + secs
    while time.time() < end:
        v = fn()
        if v: return v
        time.sleep(0.2)
COURSE = {"name": "Design 9 (Q2)", "label": "Design 9 (Q2)", "sectionIds": [], "schoolYear": "2026-27"}
def design(kind): return {"criteria": [], "submission": {"type": kind, "section": "Homework", "page": "", "files": "", "completion": ""}}
rec = call("POST", "/api/assignments", {"assignment": {"title": "Stage 2 Reflection", "course": COURSE, "term": "Q2", "instructions": "x", "design": design("forms_sharepoint")}})["assignment"]
aid = rec["id"]
want = Path(os.path.realpath(app.ASSESSMENT)) / "2026-27" / "Q2" / "Design 9" / "Stage 2 Reflection" / "csv"
v = call("GET", "/api/csv-folder?assignment=" + aid)
check("B1 saving a Forms and SharePoint assignment makes its CSV folder inside its own Assessment folder", want.is_dir() and v["path"] == str(want) and v["exists"] and v["submission"], v)
check("  and pins the Assessment folder for the assignment (so a rename can't move it)", app._read_json(app.SESSION_INDEX, {}).get(aid) == "2026-27/Q2/Design 9/Stage 2 Reflection")
plain = call("POST", "/api/assignments", {"assignment": {"title": "Notebook task", "course": COURSE, "term": "Q2", "instructions": "x", "design": design("notebook")}})["assignment"]
check("B2 a Class Notebook assignment gets no CSV folder until asked for", not (app.ASSESSMENT / "2026-27" / "Q2" / "Design 9" / "Notebook task" / "csv").exists()
      and call("GET", "/api/csv-folder?assignment=" + plain["id"])["exists"] is False)
o = call("POST", "/api/csv-folder", {"assignment": plain["id"]})
check("  'Open CSV folder' makes it (Finder is not opened while testing)", o["exists"] and Path(o["path"]).is_dir() and not o.get("opened"), o)
r = call("POST", "/api/jobs", {"type": "csv_collect", "assignment": aid, "students": ROSTER})
check("B3 reading an empty CSV folder is refused and says where to save the file", "no .csv or .xlsx file" in r.get("error", "") and str(want) in r["error"], r)
r = call("POST", "/api/jobs", {"type": "csv_collect", "assignment": aid, "students": []})
check("B4 reading without a class list is refused (rows are matched to it)", "class list" in r.get("error", ""), r)
(want / "Forms responses.csv").write_text(FORMS_CSV, encoding="utf-8-sig"); time.sleep(0.02)
(want / "SharePoint list.csv").write_text(SP_CSV, encoding="utf-8")
check("B5 the folder view lists the files dropped there", [f["name"] for f in call("GET", "/api/csv-folder?assignment=" + aid)["files"]] == ["Forms responses.csv", "SharePoint list.csv"])
r = call("POST", "/api/jobs", {"type": "csv_collect", "assignment": aid, "students": ROSTER})
jid = r["job"]["id"]
j = wait(lambda: (lambda x: x if x["state"] == "completed" else None)(call("GET", "/api/jobs/" + jid)["job"]))
drafts = {d["collect"]["source"]["student_hint"]: d["collect"] for d in (j or {}).get("drafts", [])}
check("B6 the job gives one result per student, all done", j and j["counts"]["done"] == 4 and set(drafts) == {"Juniper Quill", "Orrin Vale", "Mira Fenwick", "Zed Stranger"}, j and j["counts"])
check("B7 matched results carry the class-list student; the stranger is flagged with a reason", drafts["Orrin Vale"]["match"]["id"] == "s2" and drafts["Zed Stranger"]["match"] is None and drafts["Zed Stranger"]["reason"], drafts.get("Zed Stranger"))
check("  each result holds the student's own text, in the shape the Collect dialog reads", drafts["Mira Fenwick"]["kind"] == "csv" and f"{M}-M2" in drafts["Mira Fenwick"]["page"]["text"] and drafts["Mira Fenwick"]["page"]["chars"] == len(drafts["Mira Fenwick"]["page"]["text"]))
with sqlite3.connect(app.APP_DATA / "jobs.sqlite") as c: journal = json.dumps([list(r) for r in c.execute("SELECT * FROM items")] + [list(r) for r in c.execute("SELECT * FROM jobs")])
check("B8 the job journal in Application Support holds no student text or names", M not in journal and "Quill" not in journal and "Stranger" not in journal)
check("  the student text stays in the assignment's own Assessment folder", any(M in p.read_text() for p in (want.parent / ".jobs").glob("*.json")))
call("POST", f"/api/jobs/{jid}/delivered", {"keys": ["r1"]})
check("B9 delivered rows are not offered again", len(call("GET", "/api/jobs/" + jid)["job"]["drafts"]) == 3)
renamed = call("POST", "/api/assignments", {"assignment": {**app.load_assignment_record(aid), "title": "Stage 2 Reflection (renamed)"}, "baseVersion": rec["version"]})["assignment"]
check("B10 renaming the assignment keeps the same CSV folder", call("GET", "/api/csv-folder?assignment=" + aid)["path"] == str(want), (renamed, call("GET", "/api/csv-folder?assignment=" + aid)["path"]))

# ------------------------------------------------------------------------------------------- C. the page
from playwright.sync_api import sync_playwright
for x in call("GET", "/api/jobs?assignment=" + aid)["jobs"]:
    call("POST", f"/api/jobs/{x['id']}/delivered", {"keys": [i["key"] for i in x["items"]]})
with sync_playwright() as p:
    b = p.chromium.launch(**LAUNCH); pg = b.new_page(viewport={"width": 1280, "height": 1000})
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(BASE + "/"); time.sleep(1.5)
    pg.select_option(".asg-pick", aid); time.sleep(1.5)
    pg.click("nav.steps button:nth-child(1)"); time.sleep(0.4)
    opts = pg.evaluate("() => [...document.querySelectorAll('select')].flatMap(s => [...s.options].map(o => o.value)).filter(v => /forms|sharepoint/.test(v))")
    check("C1 'Students submit' offers Forms, SharePoint, and both", {"forms", "sharepoint", "forms_sharepoint"} <= set(opts), opts)
    note = pg.locator(".csv-folder-note")
    wait(lambda: str(want) in note.inner_text(), 8)
    check("C2 the Design step shows the assignment's CSV folder, with a way to open it", note.is_visible() and str(want) in note.inner_text() and pg.locator(".csv-folder-open").is_visible(), note.inner_text()[:200])
    pg.screenshot(path=os.path.join(SHOTS, "csv-design.png"))
    pg.click("nav.steps button:nth-child(3)"); time.sleep(0.3)
    pg.evaluate("ROSTER = " + json.dumps(ROSTER))
    pg.click("#collect-csv-dialog"); time.sleep(1)
    box = pg.locator(".collect-csv").inner_text()
    check("C3 the Collect dialog shows the CSV folder and the files in it", str(want) in box and "Forms responses.csv" in box and "SharePoint list.csv" in box, box[:300])
    pg.evaluate("document.querySelectorAll('.student').forEach(c => c.remove())")
    pg.click(".collect-csv-read"); pg.wait_for_selector(".collect-add", timeout=15000); time.sleep(0.5)
    prev = pg.locator(".collect-preview").inner_text()
    rows = pg.locator(".collect-row")
    ticked = {rows.nth(i).locator(".collect-bname").input_value(): rows.nth(i).locator("input[type=checkbox]").is_checked() for i in range(rows.count())}
    check("C4 one row per student; matched rows are ticked, the unmatched one is flagged and left unticked",
          ticked == {"Juniper Quill": True, "Orrin Vale": True, "Mira Fenwick": True, "Zed Stranger": False} and "flagged" in prev.lower() and "Not on this class list" in prev, (ticked, prev[:300]))
    check("  each row says which export it came from", "Forms export" in prev and "SharePoint export" in prev)
    pg.screenshot(path=os.path.join(SHOTS, "csv-collect.png"))
    pg.click(".collect-add"); time.sleep(1)
    cards = {pg.locator(".student").nth(i).locator(".name").input_value(): pg.locator(".student").nth(i).locator(".work").input_value() for i in range(pg.locator(".student").count())}
    check("C5 'Add' fills a card per ticked student with that student's text", f"{M}-O1" in cards.get("Orrin Vale", "") and f"{M}-J1" in cards.get("Juniper Quill", "") and f"{M}-J2" in cards.get("Juniper Quill", "") and f"{M}-M2" in cards.get("Mira Fenwick", ""), list(cards))
    check("  the flagged row made no card", "Zed Stranger" not in cards and all(f"{M}-Z1" not in w for w in cards.values()))
    check("  the flagged row is still offered (not delivered)", pg.locator(".collect-row").count() == 1 and pg.locator(".collect-bname").input_value() == "Zed Stranger")
    check("C6 no page errors", not errs, errs)
    b.close()

print(f"\n{sum(ok_all)}/{len(ok_all)} passed")
sys.exit(0 if all(ok_all) else 1)
