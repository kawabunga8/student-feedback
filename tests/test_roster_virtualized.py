"""A long Teams roster draws only the rows near its scroll position. Seen live (2026-12-15): a 40-student roster drew
31 rows, so the last students in the list read as "not found on the Teams roster". The roster must be read, and a student
found, by scrolling; the total must still add up exactly to the tab's own count. Invented names only."""
import os, sys, tempfile
from _common import APPDIR, guard
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
import teams_read as T, teams_batch as B
ok = []
def check(l, c, x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ") + l + (("  | " + str(x)[:160]) if x != "" else ""))

B.time.time = (lambda c=[0.0]: (c.__setitem__(0, c[0] + 0.5), c[0])[1])   # a fast clock: no real waiting

def invented(n):
    return [f"Sample{i:02d}, Student" for i in range(n)]


class Roster:
    """A 'To return' list of `names` that draws `window` rows at a time, scrolled `step` rows per scroll."""
    def __init__(self, names, label=None, window=31, step=20):
        self.names, self.window, self.step, self.pos = names, window, step, 0
        self.label = len(names) if label is None else label
    def drawn(self):
        return self.names[self.pos:self.pos + self.window]
    def text(self):
        rows = "".join(f"XX\n{n}\nTurned in\n" for n in self.drawn())
        return f"Back\nReturn\nTask\nTo return ({self.label})\nReturned (0)\nName\nStatus\nFeedback\n{rows}"
    def scroll(self, where):
        before = self.pos
        self.pos = 0 if where == 'top' else min(self.pos + self.step, max(0, len(self.names) - self.window))
        return {'moved': self.pos != before, 'rows': bool(self.names)}

class Tab:
    def count(self): return 1
    def get_attribute(self, name): return 'true'
class Loc:
    def __init__(self, roster, name): self.roster, self.name = roster, name
    def count(self): return int(self.name in self.roster.drawn())
    def wait_for(self, **k):
        if not self.count(): raise TimeoutError('not drawn')
class Frame:
    def __init__(self, roster): self.roster = roster
    def get_by_role(self, role, name=None, **k): return Tab()
    def get_by_text(self, name, exact=False): return Loc(self.roster, name)
    def evaluate(self, js, arg): return self.roster.scroll(arg)
    def wait_for_timeout(self, ms): pass
class Session:
    def __init__(self, roster): self.f = Frame(roster)
    def frame(self): return self.f
    def text(self): return self.f.roster.text()
class Page:
    def wait_for_timeout(self, ms): pass
    class mouse:
        @staticmethod
        def move(*a): pass

names = invented(40)
r = Roster(names)
check("0 the parser alone calls 31 drawn rows of 40 incomplete", not T.parse_roster_students(r.text())['complete'] and len(r.drawn()) == 31)
got = B.tab_names(Page(), Session(r), 'To return')
check("1 all 40 names are read by scrolling a list that draws 31", got == {n.lower() for n in names}, None if got is None else len(got))
check("  the list is left at the top", r.pos == 0, r.pos)

r = Roster(names)
check("2 a student past the drawn rows is found by scrolling", B.on_tab(Frame(r), names[-1], 2000) and names[-1] in r.drawn())
r.pos = len(names) - r.window
check("3 a student above the drawn rows is found too (search starts from the top)", B.on_tab(Frame(r), names[0], 2000))
check("4 a name that isn't on the roster is still not found", not B.on_tab(Frame(Roster(names)), "Nobody, Here", 2000))

got = B.tab_names(Page(), Session(Roster(names, label=41)), 'To return')
check("5 rows that don't add up to the tab's own count are never trusted", got is None, got)
twin = names[:39] + [names[5]]
got = B.tab_names(Page(), Session(Roster(twin)), 'To return')
check("6 a roster with two students of the same name is never trusted", got is None, got)
small = invented(12)
got = B.tab_names(Page(), Session(Roster(small)), 'To return')
check("7 a short roster that draws every row still reads at once", got == {n.lower() for n in small})

print(f"\n{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
