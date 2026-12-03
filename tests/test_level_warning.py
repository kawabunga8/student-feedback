"""A level higher than the page supports is flagged on the card and asked about before review. Synthetic cards only."""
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
PARTLY = "1. Why?\nYour answer:\nBecause the sample says so.\n2. How?\nYour answer:\n3. When?\nYour answer:\n4. Where?\nYour answer:\n"
FULL = "1. Why?\nYour answer:\nBecause of this.\n2. How?\nYour answer:\nLike that.\n"
with sync_playwright() as p:
    b = p.chromium.launch(**LAUNCH); pg = b.new_page(); errs = []; asked = []; answer = [False]
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("dialog", lambda d: (asked.append(d.message), d.accept() if answer[0] or d.type == "alert" else d.dismiss()))
    pg.goto(f"http://127.0.0.1:{srv.server_port}/"); time.sleep(1.5)
    pg.click("nav.steps button:nth-child(4)")
    pg.evaluate("""([part, full]) => { document.querySelectorAll('.student').forEach(c => c.remove());
      [['Alpha Test', part, 'S1'], ['Bravo Test', full, 'S2']].forEach(([n, w, id]) => { const c = addStudent(n, w); c.dataset.rid = id;
        c.querySelector('.result').innerHTML = '<div class="out">Sample feedback.</div>'; c.querySelector('.level').value = 'Extending'; }); }""", [PARTLY, FULL])
    pg.evaluate("c => document.querySelectorAll('.student')[1].querySelector('.level').value = c", "Proficient")
    time.sleep(2.5)
    a, c = pg.locator(".student").nth(0), pg.locator(".student").nth(1)
    check("a level above what the page supports is flagged", a.locator(".level-warn").is_visible() and "1 of 4 answer spaces" in a.locator(".level-warn").inner_text(), a.locator(".level-warn").text_content())
    check("a supported level is not flagged", not c.locator(".level-warn").is_visible(), c.locator(".level-warn").text_content())
    a.locator(".review-toggle").click(); time.sleep(1)
    check("review asks first, and declining leaves it unreviewed", len(asked) == 1 and "Mark reviewed with this level anyway" in asked[0] and a.locator(".review-toggle").text_content() == "Mark reviewed", asked)
    answer[0] = True; asked.clear()
    pg.get_by_role("button", name="Mark all", exact=False).first.click(); time.sleep(1)
    check("mark all leaves the flagged card out and says so", c.locator(".review-toggle").text_content() == "Unreview" and a.locator(".review-toggle").text_content() == "Mark reviewed" and "higher than the page supports" in asked[0], asked)
    a.locator(".review-toggle").click(); time.sleep(1)
    check("the teacher can still accept the level", a.locator(".review-toggle").text_content() == "Unreview")
    a.locator(".level").select_option("Emerging"); time.sleep(1.5)
    check("lowering the level clears the warning", not a.locator(".level-warn").is_visible())
    check("no page errors", not errs, errs)
    b.close()
print(f"\n{sum(ok_all)}/{len(ok_all)} passed"); sys.exit(0 if all(ok_all) else 1)
