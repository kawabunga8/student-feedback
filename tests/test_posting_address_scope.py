"""Posting addresses are remembered per assignment, never by title. Several courses share titles (the weekly EarMaster
reflections in Band 10, 11 and 12), and an address borrowed from another course points at the wrong MySchool assignment.
The MySchool window must show only the open assignment's own address (not the last one typed, not one saved under the
same title), and the manual Teams/MySchool links must follow the open assignment. Synthetic data; nothing is read or saved."""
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
from playwright.sync_api import sync_playwright

MS = "https://rcs.myschoolmanagement.com/content/assignment/assignment_edit.php?exercise_id="
TITLE = "EarMaster Reflection - Week of Nov 30"
with sync_playwright() as p:
    b = p.chromium.launch(**LAUNCH); pg = b.new_page(viewport={"width": 1280, "height": 1000}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.route("**/api/myschool/**", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"students": []})))
    pg.goto(f"http://127.0.0.1:{srv.server_port}/"); time.sleep(1.5)
    # Two assignments with the same title (Band 12 = A, Band 10 = B). Only A has its own MySchool address; an old
    # title-keyed address and title-keyed manual links exist from before.
    pg.evaluate(f"""() => {{
      const s = document.querySelector('#asg-pick');
      for (const v of ['asg-test-A', 'asg-test-B']) {{ const o = document.createElement('option'); o.value = v; o.textContent = v; s.append(o); }}
      document.getElementById('atitle').value = {json.dumps(TITLE)};
      localStorage.setItem('myschool-address:asg-test-A', '{MS}52901');
      localStorage.setItem('posting-link:myschool:' + {json.dumps(TITLE)}, '{MS}11111');
      localStorage.setItem('posting-link:teams:' + {json.dumps(TITLE)}, 'https://teams.microsoft.com/title-keyed');
      localStorage.setItem('posting-link:teams:asg-test-A', 'https://teams.microsoft.com/for-A');
    }}""")
    pick = lambda v: pg.evaluate(f"() => {{ const s = document.querySelector('#asg-pick'); s.value = '{v}'; }}")
    def ms_address():
        pg.evaluate("() => window.postToMySchool(['nobody'])"); time.sleep(0.6)
        v = pg.evaluate("() => { const d = [...document.querySelectorAll('dialog')].find(d => d.open); const u = d.querySelector('input'); const v = u.value; d.close(); return v; }")
        return v
    pick("asg-test-A")
    check("A1 the open assignment's own address is used", ms_address() == MS + "52901")
    pick("asg-test-B")
    got = ms_address()
    check("A2 switching to another assignment with the same title does not carry the last address over", got != MS + "52901", got)
    check("A3 an address saved under the same title is not borrowed", got == "", got)
    pick("asg-test-A")
    check("A4 switching back shows A's address again", ms_address() == MS + "52901")
    pick("")
    check("A5 with no assignment open, no address is offered", ms_address() == "")
    # Manual links in Export & posting follow the open assignment.
    pick("asg-test-A"); time.sleep(1.4)
    links = lambda: pg.evaluate("() => [...document.querySelectorAll('.posting-links input')].map(i => i.value)")
    check("B1 the manual Teams link shown is the open assignment's own", links()[0] == "https://teams.microsoft.com/for-A", links())
    pick("asg-test-B"); time.sleep(1.4)
    check("B2 another assignment with the same title shows no borrowed links", links() == ["", ""], links())
    pg.evaluate("() => { const i = document.querySelectorAll('.posting-links input')[1]; i.value = 'https://rcs.myschoolmanagement.com/b-link'; i.dispatchEvent(new Event('change', {bubbles: true})); }")
    check("B3 a link typed for B is stored under B's id", pg.evaluate("() => localStorage.getItem('posting-link:myschool:asg-test-B')") == "https://rcs.myschoolmanagement.com/b-link")
    pick("asg-test-A"); time.sleep(1.4)
    check("B4 and does not appear on A", links()[1] == "", links())
    check("C1 no page errors", not errs, errs)
    b.close()
print(f"\n{sum(ok_all)}/{len(ok_all)} checks passed"); sys.exit(0 if all(ok_all) else 1)
