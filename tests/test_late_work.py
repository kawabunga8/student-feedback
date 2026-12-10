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
from playwright.sync_api import sync_playwright

INSTR = "Explain why steady practice matters for a musician. Describe one goal you will set for next week and how you will measure it."
BLANK = "EarMaster Reflection – Week of Nov 30\n1. What did you practise this week?\n2. How did your scores change this week?"
WORK = "I practised the rhythm lessons every day and my score went from 60 to 85. Next week I will repeat lesson 12 until it feels easy."
NOTE = "No submission found 2026-12-05 in: ClassNotebook"
NOFB = "No submission was found for this task."

with sync_playwright() as p:
    b = p.chromium.launch(**LAUNCH); pg = b.new_page(viewport={"width": 1280, "height": 1000}); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    dialogs = []; pg.on("dialog", lambda d: (dialogs.append(d.message), d.accept()))
    sent = []
    def gen(route):
        sent.append(json.loads(route.request.post_data or "{}"))
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"feedback": "Fresh draft from the work.", "signal": {"state": "substantial"}, "level": ""}))
    pg.route("**/api/generate", gen)
    pg.goto(f"http://127.0.0.1:{srv.server_port}/"); time.sleep(1.5)
    pg.click("nav.steps button:nth-child(4)")
    pg.evaluate("document.querySelectorAll('.student').forEach(c => c.remove())")
    pg.evaluate(f"document.querySelector('#rubric').value = {json.dumps(INSTR)}")
    # Three students recorded as "no submission": empty work, blank template, instructions only.
    pg.evaluate(f"""() => {{
      const mk = (name, rid, work) => {{ const c = addStudent(name, work); c.dataset.rid = rid; return c; }};
      window._late = mk('Late Test', 'S-LATE', ''); window._blank = mk('Blank Test', 'S-BLANK', {json.dumps(BLANK)}); window._instr = mk('Instr Test', 'S-INSTR', {json.dumps(INSTR)});
    }}""")
    time.sleep(1.4)
    pg.evaluate(f"""() => [_late, _blank, _instr].forEach(c => {{
      c.querySelector('.nosub').value = {json.dumps(NOTE)};
      const l = c.querySelector('.level'); l.value = 'Emerging'; l.dispatchEvent(new Event('change', {{bubbles: true}}));
      insertDraft(c, {json.dumps(NOFB)}, null);
      c.querySelector('.nosub').dispatchEvent(new Event('input', {{bubbles: true}}));
    }})""")
    time.sleep(1.6)
    late_vis = lambda who: pg.evaluate(f"() => !{who}.querySelector('.late-work').hidden")
    check("A1 empty, blank-template and instructions-only cards keep their record without a warning",
          not late_vis("_late") and not late_vis("_blank") and not late_vis("_instr"), [late_vis("_late"), late_vis("_blank"), late_vis("_instr")])
    pg.evaluate("() => _late.querySelector('.review-toggle').click()"); time.sleep(1.2)
    check("A2 a no-submission card can still be reviewed", pg.evaluate("() => feedbackWorkspace.valid(_late)"))
    # The late student's page arrives afterwards.
    pg.evaluate(f"() => {{ const w = _late.querySelector('.work'); w.value = {json.dumps(WORK)}; w.dispatchEvent(new Event('input', {{bubbles: true}})); }}")
    time.sleep(1.6)
    check("B1 work added after the record shows the late-work warning", late_vis("_late") and "no-submission record" in pg.evaluate("() => _late.querySelector('.late-work').innerText"))
    check("B2 the old review no longer counts", not pg.evaluate("() => feedbackWorkspace.valid(_late)"))
    pg.evaluate("() => _late.querySelector('.review-toggle').click()"); time.sleep(1.2)
    check("B3 review is refused while the record is there", not pg.evaluate("() => feedbackWorkspace.valid(_late)") and "Clear the record" in pg.evaluate("() => _late.querySelector('.review-state').textContent"))
    pg.evaluate("feedbackOverview.render()"); time.sleep(0.3)
    row = pg.locator(".overview-table tbody tr", has_text="Late Test")
    check("B4 the class overview says late work", "Late work" in row.inner_text(), row.inner_text())
    mark_all = pg.evaluate("() => [...document.querySelectorAll('button')].find(x => /^Mark all/.test(x.textContent)).textContent")
    check("B5 Mark all counts the two other no-submission cards but not the late one", mark_all == "Mark all 2 reviewed", mark_all)
    # Redraft clears the record and sends no level.
    dialogs.clear()
    pg.evaluate("() => [..._late.querySelectorAll('.review-controls button')].find(x => x.textContent === 'Redraft').click()")
    pg.wait_for_function("() => /Redrafted|Could not/.test(_late.querySelector('.review-state').textContent)", timeout=15000)
    st = pg.evaluate("() => ({note:_late.querySelector('.nosub').value, level:_late.querySelector('.level').value, fb:_late.querySelector('.out')?.textContent || '', work:_late.querySelector('.work').value, warn:!_late.querySelector('.late-work').hidden})")
    check("C1 Redraft asks before clearing the record", any("no-submission record" in m for m in dialogs), dialogs)
    check("C2 Redraft sends no level and no record, and drafts from the work", sent and sent[-1].get("level") == "" and sent[-1].get("work") == WORK, sent[-1] if sent else None)
    check("C3 after Redraft: record and level cleared, work kept, new draft, no warning",
          st["note"] == "" and st["level"] == "" and "Fresh draft" in st["fb"] and st["work"] == WORK and not st["warn"], st)
    pg.evaluate("() => _late.querySelector('.review-toggle').click()"); time.sleep(1.2)
    check("C4 the new draft can be reviewed", pg.evaluate("() => feedbackWorkspace.valid(_late)"))
    # The Clear button on a second late card.
    pg.evaluate(f"""() => {{ const c = addStudent('Second Late', ''); c.dataset.rid = 'S-L2'; window._l2 = c; }}""")
    time.sleep(1.4)
    pg.evaluate(f"""() => {{ const c = _l2; c.querySelector('.nosub').value = {json.dumps(NOTE)}; const l = c.querySelector('.level'); l.value = 'Emerging';
      insertDraft(c, {json.dumps(NOFB)}, null); c.querySelector('.myschool-comment').value = {json.dumps(NOFB)};
      const w = c.querySelector('.work'); w.value = {json.dumps(WORK)}; w.dispatchEvent(new Event('input', {{bubbles: true}})); }}""")
    time.sleep(1.6)
    pg.evaluate("() => _l2.querySelector('.late-work-clear').click()"); time.sleep(1.2)
    st = pg.evaluate("() => ({note:_l2.querySelector('.nosub').value, level:_l2.querySelector('.level').value, out:!!_l2.querySelector('.out'), ms:_l2.querySelector('.myschool-comment').value, work:_l2.querySelector('.work').value, warn:!_l2.querySelector('.late-work').hidden})")
    check("D1 Clear removes note, level, feedback and MySchool comment and keeps the work",
          st == {"note": "", "level": "", "out": False, "ms": "", "work": WORK, "warn": False}, st)
    check("E1 no page errors", not errs, errs)
    b.close()
print(f"\n{sum(ok_all)}/{len(ok_all)} checks passed"); sys.exit(0 if all(ok_all) else 1)
