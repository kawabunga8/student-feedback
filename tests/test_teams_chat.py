"""Teams chat messages with stand-ins (no browser, no network, invented students): who may be messaged, that a message is only ever sent
after a completed preview and a confirmation (once), what the job records, and that the chat driver refuses an ambiguous recipient and
never types before the parent authorizes."""
import os, re, sys, tempfile, time
from _common import APPDIR, guard
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
import app, teams_post, teams_chat

ok_all = []
def check(label, cond, extra=""):
    ok_all.append(bool(cond)); print(("PASS " if cond else "FAIL ") + label + (("  | " + str(extra)[:230]) if extra != "" else ""))
def raises(fn, text):
    try: fn()
    except (ValueError, teams_post.PilotError) as e: return text.lower() in str(e).lower()
    return False

REVIEWED = {"s1", "s2", "s3"}
def approved(aid, sid):
    if sid not in REVIEWED: raise ValueError("Choose one saved, reviewed student with feedback.")
    return {"x": 1}
app.teams_approved = approved
app.load_assignment_record = lambda aid: {}
app.session_folder = lambda aid, rec: ("rel", None)

class FakeQueue:
    def __init__(self): self.enqueued, self.jobs, self.items, self.results, self.cancel = [], {}, {}, {}, False
    def list_for(self, aid): return [j for j in self.jobs.values() if j["assignment"] == aid]
    def enqueue(self, typ, aid, rel, req, items):
        jid = "job-20261128-000000-%06x" % (len(self.enqueued) + 1); self.enqueued.append((typ, req)); self.jobs[jid] = {"id": jid, "assignment": aid, "type": typ, "state": "completed", "req": req, "drafts": [], "items": [{"idx": i, "key": it["key"]} for i, it in enumerate(items)]}
        return {"job": {"id": jid}}
    def get(self, jid, with_results=False): return self.jobs[jid]
    def request_of(self, job): return {"request": job["req"]}
    def cancel_requested(self, jid): return self.cancel
    def item_finished(self, job, idx, key, state, error="", result=None): self.items[key] = (state, error); self.results[key] = result
Q = FakeQueue(); app.QUEUE = Q

def students(*sids, kind="marks", msg="Hi A, your marks are posted."):
    return [{"student_id": s, "target_name": "Last%s, First" % s, "kind": kind, "message": msg} for s in sids]
def inspect(sts):
    r = app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": sts}); jid = r["job"]["id"]
    Q.jobs[jid]["drafts"] = [{"key": s["student_id"], "teams_chat": {"chat_ready": True, "read_at": time.time(), "message_sha": app._chat_sha(s["message"]), "target_name": s["target_name"], "kind": s["kind"]}} for s in sts]
    return jid

# ---- enqueue validation
check("B1 an unreviewed student cannot be messaged", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": students("zz")}), "reviewed"))
app.roster_for = lambda course, quarter="": [{"id": "n1"}, {"id": "s1"}]
check("B1b a 'not complete' message may go to a class-list student who was never reviewed (did not submit)", app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": students("n1", kind="incomplete")}).get("job") is not None)
check("B1c ... but not to someone off the class list", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": students("zz", kind="incomplete")}), "class list"))
check("B1d ... and 'marks posted' still needs a reviewed student", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": students("n1", kind="marks")}), "reviewed"))
check("B2 every student needs a known message type", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": students("s1", kind="other")}), "message type"))
check("B3 an empty message is refused", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": students("s1", msg="  ")}), "needs text"))
check("B4 a student needs the Teams name", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": [dict(students("s1")[0], target_name=" ")]}), "name teams shows"))
check("B5 a student listed twice is refused", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": students("s1", "s1")}), "twice"))
check("B6 a message is one line: line breaks are folded", app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": students("s1", msg="Hi\n\nthere   you")}) and Q.enqueued[-1][1]["students"][0]["message"] == "Hi there you")
Q.jobs.clear()

# ---- send needs only the teacher's confirmation (the separate preview is optional)
sts = students("s1", "s2")
check("C1 sending without the confirmation is refused", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "send", "students": sts}), "confirm"))
check("C2 a send that is not confirmed with true is refused", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "send", "confirm": "yes", "students": sts}), "confirm"))
check("C3 an unreviewed 'marks posted' student is still refused at send", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "send", "confirm": True, "students": students("n1", kind="marks")}), "reviewed"))
sent = app.enqueue_teams_chat_job({"assignment": "a", "op": "send", "confirm": True, "students": sts})
check("C6 a confirmed send is queued without a preview", Q.enqueued[-1][0] == "teams_chat_send" and Q.enqueued[-1][1]["mode"] == "send", Q.enqueued[-1][0])
Q.jobs[sent["job"]["id"]]["state"] = "running"
check("C7 no second send while one is running", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "send", "confirm": True, "students": sts}), "already active"))
check("C8 no second Teams job while one is active", raises(lambda: app.enqueue_teams_chat_job({"assignment": "a", "op": "inspect", "students": sts}), "already active"))
Q.jobs.clear()

# ---- the job handler
class JQ(FakeQueue): pass
def job(sids=("s1", "s2", "s3")):
    req = {"mode": "send", "students": [dict(s, message_sha=app._chat_sha(s["message"])) for s in students(*sids)]}
    return {"id": "j", "assignment": "a", "req": req, "items": [{"idx": i, "key": s} for i, s in enumerate(sids)]}
def run(runner, cancel=False):
    q = FakeQueue(); q.cancel = cancel; app.TEAMS_CHAT_RUNNER = runner; app._run_teams_chat_job(q, job()); return q
q = run(lambda req, current, item, jid, queue: ([(current(s), item({"student_id": s, "verified": True, "sent": True})) for s in ("s1", "s2", "s3")], "")[-1])
check("D1 a clean run records every student with their message type and name", all(q.items[s][0] == "done" for s in ("s1", "s2", "s3")) and q.results["s1"]["teams_chat"]["kind"] == "marks" and q.results["s1"]["teams_chat"]["verified"], q.items)
def partial(req, current, item, jid, queue):
    item({"student_id": "s1", "verified": True}); item({"student_id": "s2", "error": "The message may have been sent, but Teams could not confirm it. Check this chat in Teams before trying again."})
    return "The message may have been sent, but Teams could not confirm it. Check this chat in Teams before trying again."
q = run(partial)
check("D2 stops at the first problem: later students are not told a message 'may have been sent'", q.items["s1"][0] == "done" and q.items["s2"][0] == "failed" and q.items["s3"][0] == "failed" and "may have been sent" not in q.items["s3"][1], q.items)
def cancelled(req, current, item, jid, queue):
    try: current("s1")
    except teams_post.PilotError as e: item({"student_id": "s1", "error": str(e)})
    return "cancelled"
q = run(cancelled, cancel=True)
check("D3 cancelled before sending: authorization is refused and nothing is done", all(v[0] == "failed" for v in q.items.values()) and "cancelled" in q.items["s1"][1], q.items)
REVIEWED.discard("s1")
def lost(req, current, item, jid, queue):
    try: current("s1"); item({"student_id": "s1", "verified": True})
    except ValueError as e: item({"student_id": "s1", "error": str(e)})
    return ""
q = run(lost); REVIEWED.add("s1")
check("D4 a student who stops being reviewed is refused at the moment of sending", q.items["s1"][0] == "failed", q.items["s1"])
REVIEWED.discard("s1")
inc = {"id": "j", "assignment": "a", "req": {"mode": "send", "students": [dict(students("s1", kind="incomplete")[0], message_sha=app._chat_sha(students("s1")[0]["message"]))]}, "items": [{"idx": 0, "key": "s1"}]}
def okrun(req, current, item, jid, queue):
    current("s1"); item({"student_id": "s1", "verified": True, "sent": True}); return ""
q2 = FakeQueue(); q2.cancel = False; app.TEAMS_CHAT_RUNNER = okrun; app._run_teams_chat_job(q2, inc); REVIEWED.add("s1")
check("D5 a 'not complete' message to an unreviewed class-list student passes the send-time check", q2.items["s1"][0] == "done", q2.items)

# ---- the chat driver, against a stand-in Teams page (no real browser)
class Loc:
    def __init__(self, page, kind, items=None): self.p, self.kind, self.items = page, kind, items if items is not None else [1]
    def wait_for(self, **k): pass
    def locator(self, css):
        if css == ".fui-Tag": return Loc(self.p, "tag", [1] * self.p.chips)
        if "dismiss" in css: return Loc(self.p, "dismiss", [1])
        return Loc(self.p, "cont", [self.p.container_text()])
    def count(self): return self.p.chips if self.kind == "tag" else len(self.items)
    @property
    def first(self): return self
    def nth(self, i): return Loc(self.p, self.kind, [self.items[i]])
    def click(self, **k):
        self.p.log.append("click:" + self.kind)
        if self.kind == "dismiss": self.p.chips -= 1
        if self.kind == "option": self.p.selected = str(self.items[0]).split("\n")[0]
    def fill(self, text, **k): self.p.log.append("fill:" + self.kind); (setattr(self.p, "typed", text) if self.kind == "box" else setattr(self.p, "to_text", text))
    def press(self, key): self.p.log.append("press:" + key); self.p.sent.append(self.p.typed); self.p.typed = ""
    def get_attribute(self, n): return "true" if n == "contenteditable" else None
    def inner_text(self):
        if self.kind == "box": return self.p.typed
        return str(self.items[0])
class Keyboard:
    def __init__(self, page): self.p = page
    def insert_text(self, text): self.p.log.append('fill:box'); self.p.typed = text
    def press(self, key): pass
class Page:
    chips = 0
    @property
    def keyboard(self): return Keyboard(self)
    def __init__(self, options, extra=""): self.options, self.typed, self.to_text, self.sent, self.log, self.selected, self.extra = options, "", "", [], [], "", extra
    def wait_for_timeout(self, ms): pass
    def goto(self, *a, **k): pass
    def locator(self, css):
        if css.startswith("xpath="): return Loc(self, "cont", [self.container_text()])
        return Loc(self, "to")
    def container_text(self): return "To:" + (("\n" + self.selected) if self.selected else "") + (("\n" + self.extra) if self.extra else "")
    def get_by_role(self, role, name=None):
        n = name.pattern if hasattr(name, "pattern") else str(name)
        if role == "button": return Loc(self, "new" if "New" in n else "chat")
        if role == "combobox" and n.startswith("^Enter name"): return Loc(self, "to")
        if role == "textbox": return Loc(self, "box")
        if role == "option": return Loc(self, "option", list(self.options))
        return Loc(self, role, [])
    def get_by_text(self, text, exact=False):
        sent = [t for t in self.sent if text[:60] in t]
        return Loc(self, "text", [1] if (exact and text == "First Lastx") or sent else [])
def asked(page):
    page.asked = []
    def ask(sid): page.asked.append(sid); page.log.append("ask")
    return ask
st = {"student_id": "s1", "target_name": "Lastx, First", "message": "Hi First, your marks are posted."}
p = Page(["First Lastx\nStudent", "First Lastxy\nStudent"])
check("E1 inspect: the exact name matches once, so the chat is ready, and nothing is typed or sent", teams_chat.one_student(p, st, "inspect", asked(p))["chat_ready"] and not p.sent and "fill:box" not in p.log, p.log)
p = Page(["First Lastx\nStudent", "First Lastxy\nStudent"]); p.chips = 3
check("E1b leftover recipients from a saved Teams draft are removed before the student is added", teams_chat.one_student(p, st, "inspect", asked(p))["chat_ready"] and p.chips == 0, p.chips)
p = Page(["First Lastx\nStudent", "First Lastx\nStaff"])
check("E2 two people with that exact name: refused before anything is typed", raises(lambda: teams_chat.one_student(p, st, "send", asked(p)), "once") and not p.sent and "fill:box" not in p.log and p.asked == [], p.log)
p = Page(["Someone Else\nStudent"])
check("E3 no exact match: refused", raises(lambda: teams_chat.one_student(p, st, "inspect", asked(p)), "once"))
p = Page(["First Lastx\nStudent"], extra="Someone Else")
check("E5 a leftover second recipient is refused before anything is typed", raises(lambda: teams_chat.one_student(p, st, "send", asked(p)), "exactly") and not p.sent and "fill:box" not in p.log, p.log)
p = Page(["First Lastx\nStudent"])
try: teams_chat.one_student(p, st, "send", asked(p))
except teams_post.PilotError: pass
check("E4 sending asks the parent before typing, then types and presses Enter", p.log.index("ask") < p.log.index("fill:box") < p.log.index("press:Enter") and p.sent == [st["message"]], p.log)

print("\n%d/%d checks passed" % (sum(ok_all), len(ok_all)))
sys.exit(0 if all(ok_all) else 1)
