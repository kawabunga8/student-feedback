"""Late work: a student recorded as "no submission" whose card later gets real work. The card must say so, refuse review
until the no-submission record is cleared, clear it on request (work kept), and Redraft must not send the old level.
A blank template or an instructions-only page keeps its record. Synthetic cards only; the drafting call is intercepted."""
import json, os, sys, tempfile, threading, time
from _common import APPDIR, LAUNCH, guard, guard_app, block_live_browser
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class O(BaseHTTPRequestHandler):
    def _j(self, o):
        b = json.dumps(o).encode(); self.send_response(200); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self): self._j({"/api/tags": {"models": [{"name": "qwen2.5:14b"}]}, "/api/ps": {"models": []}}.get(self.path, {}))
    def do_POST(self): self.rfile.read(int(self.headers.get("Content-Length", 0))); self._j({"message": {"content": "x"}})
    def log_message(self, *a): pass
model = ThreadingHTTPServer(("127.0.0.1", 0), O)
os.environ['OLLAMA_URL'] = os.environ['LMSTUDIO_URL'] = f'http://127.0.0.1:{model.server_port}'
threading.Thread(target=model.serve_forever, daemon=True).start()
import app, teams_read as T
guard_app(app, HOME); block_live_browser(T)
srv = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
app.PORT = srv.server_port
app.ALLOWED_HOSTS = {f"127.0.0.1:{app.PORT}", f"localhost:{app.PORT}"}
threading.Thread(target=srv.serve_forever, daemon=True).start(); time.sleep(0.5)
ok_all = []
def check(label, cond, extra=""):
    ok_all.append(bool(cond)); print(("PASS " if cond else "FAIL ") + label + (("  | " + str(extra)[:220]) if extra != "" else ""))
"""A save recorded in SF that MySchool no longer holds (cleared or changed there after SF verified it) is flagged on the next
MySchool read, shown in the posting table, and offered again. Synthetic data; MySchool itself is never contacted."""
import myschool_batch as MB
from playwright.sync_api import sync_playwright

# The engine reports what MySchool holds now for every student.
crit = lambda sel: {'selected': sel, 'options': [{'code': 'EXT', 'value': '4'}, {'code': 'PRF', 'value': '3'}]}
h = MB.header_of({'title': 'T', 'course': 'C', 'publication': '1', 'students': [
    {'name': 'Chin, Victoria', 'comment': '', 'status': '1', 'criteria': [crit('')]},
    {'name': 'Poon, Matthias', 'comment': 'Good work.', 'status': '2', 'criteria': [crit('3')]}]})
opts = [{'code': c, 'value': str(i)} for i, c in enumerate(['NYM', 'EMG', 'DEV', 'PRF', 'EXT', 'EXT+', 'IE'])]
h2 = MB.header_of({'title': 'T', 'course': 'C', 'publication': '0', 'students': [
    {'name': '', 'comment': '', 'status': '', 'criteria': []},                      # an empty template card comes first
    {'name': 'Chin, Victoria', 'comment': '', 'status': '1', 'criteria': [{'label': 'Plan', 'selected': '', 'options': opts}, {'label': 'Safety', 'selected': '', 'options': opts[:5]}]}]})
check("E0 the read names each criterion and its proficiency levels (no NYM / IE), skipping an empty template card",
      h2['criteria'] == ['Plan', 'Safety'] and h2['scales'] == [['EMG', 'DEV', 'PRF', 'EXT', 'EXT+'], ['EMG', 'DEV', 'PRF', 'EXT']], h2)
check("E1 the read reports each student's current levels and comment", h['current'][0]['codes'] == [''] and h['current'][1]['codes'] == ['PRF'] and h['current'][1]['comment'] == 'Good work.', h['current'])

COMMENT = {"V": "Victoria comment.", "M": "Matthias comment.", "A": "Alithia comment."}
with sync_playwright() as p:
    b = p.chromium.launch(**LAUNCH); pg = b.new_page(viewport={"width": 1280, "height": 1000}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("dialog", lambda d: d.accept())
    jobs = {"n": 0}
    def api_jobs(route):
        if route.request.method == "POST":
            jobs["n"] += 1; return route.fulfill(status=200, content_type="application/json", body=json.dumps({"job": {"id": "job-20261210-000000-aaaaaa"}}))
        header = {"title": "T", "course": "C", "publication": "1", "current": [
            {"name": "Chin, Victoria", "codes": [""], "comment": "", "status": "1"},          # cleared in MySchool
            {"name": "Poon, Matthias", "codes": ["DEV"], "comment": COMMENT["M"], "status": "2"},  # level changed there
            {"name": "Li, Alithia", "codes": ["EXT"], "comment": COMMENT["A"], "status": "2"}]}    # still as saved
        job = {"state": "completed", "items": [{"key": "@assignment", "state": "done"}], "drafts": [{"key": "@assignment", "myschool_batch": header}]}
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"job": job}))
    pg.route("**/api/jobs**", api_jobs)
    approved = {"students": [{"student_id": "S-V", "name": "Victoria Chin", "level": "Extending"}, {"student_id": "S-M", "name": "Matthias Poon", "level": "Proficient"}, {"student_id": "S-A", "name": "Alithia Li", "level": "Extending"}]}
    pg.route("**/api/myschool/approved**", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(approved)))
    pg.goto(f"http://127.0.0.1:{srv.server_port}/"); pg.wait_for_timeout(1500)
    pg.evaluate("document.querySelectorAll('.student').forEach(c => c.remove())")
    pg.evaluate(f"""() => {{
      const o = document.createElement('option'); o.value = 'asg-test-lost'; document.querySelector('#asg-pick').append(o); document.querySelector('#asg-pick').value = 'asg-test-lost';
      window.feedbackAssignment.saveForPosting = async () => true;
      const mk = (name, rid, level, comment) => {{ const c = addStudent(name, 'Some real work for ' + name + '.'); c.dataset.rid = rid;
        const l = c.querySelector('.level'); l.value = level; l.dispatchEvent(new Event('change', {{bubbles: true}}));
        insertDraft(c, 'Feedback for ' + name + '.', null); c.dataset.msWant = comment; return c; }};
      window._v = mk('Victoria Chin', 'S-V', 'Extending', {json.dumps(COMMENT['V'])});
      window._m = mk('Matthias Poon', 'S-M', 'Proficient', {json.dumps(COMMENT['M'])});
      window._a = mk('Alithia Li', 'S-A', 'Extending', {json.dumps(COMMENT['A'])});
    }}""")
    pg.wait_for_timeout(1500)
    pg.evaluate("() => [_v, _m, _a].forEach(c => { const m = c.querySelector('.myschool-comment'); m.value = c.dataset.msWant; m.dispatchEvent(new Event('input', {bubbles: true})); })"); pg.wait_for_timeout(800)
    pg.evaluate("() => [_v, _m, _a].forEach(c => { if(!feedbackWorkspace.valid(c)) c.querySelector('.review-toggle').click(); })"); pg.wait_for_timeout(1500)
    check("A0 all three reviewed", pg.evaluate("() => [_v, _m, _a].every(c => feedbackWorkspace.valid(c))"))
    pg.evaluate("() => ['S-V', 'S-M', 'S-A'].forEach(id => feedbackWorkspace.markPosted(id, 'myschool'))"); pg.wait_for_timeout(1300)
    chip = lambda name: pg.evaluate(f"() => ([...document.querySelectorAll('.posting-table tbody tr')].find(r => r.innerText.includes({json.dumps(name)})) || {{}}).innerText || ''")
    check("A1 before any read, the recorded saves show as saved", "Saved · recorded" in chip("Victoria Chin"), chip("Victoria Chin"))
    # Open Save to MySchool with an address; it reads MySchool by itself.
    pg.evaluate("() => localStorage.setItem('myschool-address:asg-test-lost', 'https://rcs.myschoolmanagement.com/content/assignment/assignment_edit.php?exercise_id=1')")
    # The whole-class preview: every student is already recorded as saved, so nothing is new, but MySchool is still read.
    pg.evaluate("() => window.postToMySchool(null)"); pg.wait_for_timeout(3000)
    msg = pg.evaluate("() => [...document.querySelectorAll('dialog')].find(d => d.open).querySelector('[role=status]').textContent")
    check("B0 with nothing new to save, MySchool is still read (read-only)", jobs["n"] == 1 and "Nothing was changed" in msg, [jobs["n"], msg])
    check("B1 the dialog names the saves MySchool no longer holds", "no longer in MySchool" in msg and "Victoria Chin (MySchool shows ungraded, no comment)" in msg and "Matthias Poon (MySchool shows DEV)" in msg, msg)
    check("B2 a save MySchool still holds is not flagged", "Alithia" not in msg, msg)
    check("B3 a button offers the lost saves again", pg.evaluate("() => !![...document.querySelectorAll('dialog')].find(d => d.open).querySelector('[role=status] button')"))
    pg.evaluate("() => [...document.querySelectorAll('dialog')].find(d => d.open).querySelector('[role=status] button').click()"); pg.wait_for_timeout(3000)
    rows = pg.evaluate("() => [...document.querySelectorAll('dialog')].find(d => d.open).querySelector('.myschool-bulk-rows').innerText")
    check("B4 the new preview holds the two lost saves only", "Victoria Chin" in rows and "Matthias Poon" in rows and "Alithia" not in rows, [rows, pg.evaluate("() => [...document.querySelectorAll('dialog')].find(d => d.open).innerText.slice(0, 600)")])
    pg.evaluate("() => [...document.querySelectorAll('dialog')].find(d => d.open).close()"); pg.wait_for_timeout(1300)
    check("C1 the posting table shows the lost save", "not in MySchool now (MySchool shows ungraded, no comment)" in chip("Victoria Chin"), chip("Victoria Chin"))
    check("C2 and a MySchool button to save it again", "MySchool" in chip("Victoria Chin").split("not in MySchool now")[-1], chip("Victoria Chin"))
    check("C3 the untouched save still shows as saved", "Saved · recorded" in chip("Alithia Li") and "not in MySchool" not in chip("Alithia Li"), chip("Alithia Li"))
    # Saving again clears the flag.
    pg.evaluate("() => feedbackWorkspace.markPosted('S-V', 'myschool')"); pg.wait_for_timeout(1300)
    check("D1 a new verified save clears the flag", "not in MySchool" not in chip("Victoria Chin") and "Saved · recorded" in chip("Victoria Chin"), chip("Victoria Chin"))
    check("F1 no page errors", not errs, errs)
    b.close()
print(f"\n{sum(ok_all)}/{len(ok_all)} checks passed"); sys.exit(0 if all(ok_all) else 1)
