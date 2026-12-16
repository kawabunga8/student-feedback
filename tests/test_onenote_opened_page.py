"""A pasted OneNote address is checked against the page OneNote really opened (it silently opens another page when the one
asked for was renamed, moved or deleted). Invented addresses and a stand-in page; no network or browser."""
import os, sys, tempfile
from _common import APPDIR, guard
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
import onenote_read as O, teams_read as T

ok = []
def check(l, c, x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ") + l + (("  | " + str(x)[:200]) if x != "" else ""))

BASE = "https://rcs.sharepoint.com/sites/cn/_layouts/15/Doc.aspx?sourcedoc=%7Babc-123%7D&action=view&wd=target%28{}%29"
asked = lambda st, pg: BASE.format(st + "%2FHomework.one%7C%2F" + pg + "%7C%2F")                  # as pasted: no ids
opened = lambda st, pg, sec="Homework": BASE.format(st + "%2F" + sec + ".one%7Cs1%2F" + pg + "%7Cp1%2F")   # as OneNote rewrites it

class Page:
    def __init__(self, url): self.url = url; self.waits = 0
    def wait_for_timeout(self, ms): self.waits += 1
def result(target):
    who = O.page_identity(target)
    return who, {"source": {"url": target, "section": who["section"] if who else "", "page": who["page"] if who else "",
                            "student_hint": who["student_hint"] if who else ""}, "page": {"text": "work"}}
note = lambda s: None

who, out = result(asked("Ada%20Example", "Task%203"))
O.confirm_opened(Page(opened("Ada%20Example", "Task%203")), who, out, note)
check("1 the page asked for opened: confirmed, name kept", out["source"]["identity"] == "confirmed" and out["source"]["student_hint"] == "Ada Example", out["source"])

who, out = result(asked("Ada%20Example", "Task%203%3A%20Prototype%20%26%20Test"))
O.confirm_opened(Page(opened("Ada%20Example", "Task%203%3A%20Prototype%20%20Test")), who, out, note)
check("2 OneNote dropping '&' from the title still counts as the same page", out["source"]["identity"] == "confirmed", out["source"])

for label, url in (("3 another page of the same student is refused", opened("Ada%20Example", "Task%202")),
                   ("4 another student's page is refused", opened("Ben%20Example", "Task%203")),
                   ("5 another section is refused", opened("Ada%20Example", "Task%203", "Handouts"))):
    who, out = result(asked("Ada%20Example", "Task%203"))
    try: O.confirm_opened(Page(url), who, out, note); got = "accepted"
    except T.ReadError as e: got = e.kind
    check(label, got == "differs", got)

who, out = result(asked("Ada%20Example", "Task%203"))
pg = Page(asked("Ada%20Example", "Task%203"))                    # OneNote never rewrote the address: it can't be told
O.confirm_opened(pg, who, out, note, tries=3)
check("6 when it can't be told, the name is not taken from the address (the teacher types it)", out["source"]["identity"] == "unverified"
      and out["source"]["student_hint"] == "" and out["source"]["requested_student"] == "Ada Example" and pg.waits == 3, out["source"])

who, out = result("https://rcs.sharepoint.com/sites/cn/_layouts/15/Doc.aspx?sourcedoc=%7Babc-123%7D&action=view")
O.confirm_opened(Page(opened("Ada%20Example", "Task%203")), who, out, note)
check("7 an address with no page in it takes the student and page from where OneNote opened", out["source"]["identity"] == "confirmed"
      and out["source"]["student_hint"] == "Ada Example" and out["source"]["page"] == "Task 3", out["source"])

print(f"\n{sum(ok)}/{len(ok)} passed"); sys.exit(0 if all(ok) else 1)
