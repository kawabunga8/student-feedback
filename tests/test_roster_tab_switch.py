"""Switching the Teams roster between 'To return' and 'Returned' must be checked, never assumed.

Seen live (2026-12-15, a 40-student roster): after the empty 'Returned (0)' tab, a real mouse click on 'To return' went
through without an error but left the empty tab showing, so every student then read as "not found on the Teams roster".
The roster text itself was complete (all 40 rows); the tab switch was the fault. Invented tabs and names only."""
import os, sys, tempfile
from _common import APPDIR, guard
HOME = tempfile.mkdtemp(); os.environ["HOME"] = HOME; guard(HOME)
sys.path.insert(0, APPDIR); os.chdir(APPDIR)
import teams_batch as B
ok = []
def check(l, c, x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ") + l + (("  | " + str(x)[:160]) if x != "" else ""))


class Tab:
    """A roster tab that only becomes selected through the ways listed in `works` ('mouse', 'event', 'key')."""
    def __init__(self, works, selected=False):
        self.works, self.selected, self.tried = set(works), selected, []
    def count(self): return 1
    def get_attribute(self, name): return 'true' if self.selected else 'false'
    def _try(self, how):
        self.tried.append(how)
        if how in self.works: self.selected = True
    def click(self, **k): self._try('mouse')
    def dispatch_event(self, *a, **k): self._try('event')
    def focus(self): self.focused = True
class Frame:
    def __init__(self, tab): self.tab = tab
    def get_by_role(self, role, name=None, **k): return self.tab
class Mouse:
    def move(self, *a): pass
class Keyboard:
    def __init__(self, tab): self.tab = tab
    def press(self, key):
        if key == 'Enter' and getattr(self.tab, 'focused', False): self.tab._try('key')
class Page:
    def __init__(self, tab): self.mouse, self.keyboard = Mouse(), Keyboard(tab)
    def wait_for_timeout(self, ms): pass

B.time.time = (lambda c=[0.0]: (c.__setitem__(0, c[0] + 1.0), c[0])[1])   # each wait moves the clock on a second: no real waiting

def switch(tab):
    try:
        B.show_tab(Frame(tab), Page(tab), 'To return'); return None
    except B.PilotError as e:
        return str(e)

t = Tab({'mouse', 'event', 'key'})
check("1 an ordinary click that works is the only thing tried", switch(t) is None and t.tried == ['mouse'], t.tried)

t = Tab({'event', 'key'})
err = switch(t)
check("2 a click that goes through without switching (the live case) falls back to the click event", err is None and t.tried == ['mouse', 'event'], (err, t.tried))

t = Tab({'key'})
err = switch(t)
check("3 when neither click switches, the keyboard is tried", err is None and t.tried == ['mouse', 'event', 'key'], (err, t.tried))

t = Tab(set())
err = switch(t)
check("4 a tab that never becomes selected stops the run instead of reading the wrong tab", err is not None and 'did not switch' in err and 'To return' in err, err)

t = Tab(set(), selected=True)
check("5 an already selected tab is left alone", switch(t) is None and t.tried == [], t.tried)

class Boom(Tab):
    def click(self, **k): self.tried.append('mouse'); raise RuntimeError('covered by a tooltip')
t = Boom({'event'})
check("6 a click that raises still falls back to the click event", switch(t) is None and t.tried == ['mouse', 'event'], t.tried)


# ---- one_student: a student the roster lists under To return, but who isn't shown, is not called "not on the roster"
B.on_tab = lambda *a, **k: False
B.in_returned_tab = lambda *a, **k: False
REQ = {'class': 'Example Class', 'source': {}}
ST = {'student_id': 's1', 'target_name': 'Example, Alex'}
def one(known):
    try:
        B.one_student(None, None, REQ, ST, 'inspect', None, known); return ''
    except B.PilotError as e:
        return str(e)
msg = one(({'example, alex', 'sample, blair'}, set()))
check("7 listed under To return but not shown: says so, not 'not found on the roster'", 'did not show them' in msg and 'not found on the Teams roster' not in msg, msg)
msg = one(({'sample, blair'}, set()))
check("8 a name the complete roster doesn't list is still reported as not on the roster", 'not found on the Teams roster' in msg, msg)
msg = one((None, None))
check("9 when the lists couldn't be read, a student not shown anywhere is still reported as not on the roster", 'not found on the Teams roster' in msg, msg)


# ---- opening a student's work: a real click that can't land (link past the window's edge) falls back to the element itself
class Link:
    def __init__(self, lands): self.lands, self.tried = lands, []
    def click(self, **k):
        self.tried.append('mouse')
        if not self.lands: raise TimeoutError('element is outside of the viewport')
    def dispatch_event(self, *a, **k): self.tried.append('event')
l = Link(True); B._click(l, 5000)
check("10 a click that lands is not repeated", l.tried == ['mouse'], l.tried)
l = Link(False); B._click(l, 5000)
check("11 a link outside the window is clicked on the element itself", l.tried == ['mouse', 'event'], l.tried)

print(f"\n{sum(ok)}/{len(ok)} passed")
sys.exit(0 if all(ok) else 1)
