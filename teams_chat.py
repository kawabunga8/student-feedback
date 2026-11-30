"""Teams chat messages to students, in ONE browser session (the same Chrome profile and approval handshake as teams_batch.py).

Two modes, both per student, judged on their own:
  * inspect: opens a new 1:1 chat with the student, checks the recipient is exactly one person with exactly that name and that the
    message box is there. It types nothing and sends nothing.
  * send: does the same, then asks the parent for permission ("authorize", once per student), re-checks the recipient, types the
    approved text, checks the box kept it, presses Enter, and counts the message as sent only when the box is empty again and the
    text appears in the conversation. Anything unclear after typing is reported as uncertain: no automatic retry, never a resend.
The first problem while sending stops the run (the students after it are not attempted). Message text and names are never logged.

NOTE: the selectors below follow Teams' accessible roles and names but have not been checked against every Teams layout. A
mismatch fails safely before anything is typed (inspect) - run a one-student inspect before the first real send.
"""
import json
import os
import re
import sys
import time
import teams_read as T
from teams_post import PilotError, display_name

MAX_LEN = 1500


def _norm(s):
    return ' '.join((s or '').split()).lower()


def compose_box(page):
    box = page.get_by_role('textbox', name=re.compile(r'type a message', re.I))
    if box.count() != 1 or box.get_attribute('contenteditable') != 'true':
        raise PilotError('The chat message box differs from the inspected layout. Nothing was sent.')
    return box


def open_chat(page, target_name):
    """Start a new 1:1 chat with exactly this person. Returns the message box. Types only into the recipient search."""
    want = display_name(target_name)
    chat = page.get_by_role('button', name=re.compile(r'^Chat\b', re.I))
    try:
        chat.first.wait_for(state='visible', timeout=40000)        # Teams can take a while to load
    except Exception:
        raise PilotError('Teams did not finish loading (or needs you to sign in). Nothing was sent.') from None
    chat.first.click(timeout=8000)
    new = page.get_by_role('button', name=re.compile(r'^New (message|chat)', re.I))     # Teams labels it "New message"
    try:
        new.first.wait_for(state='visible', timeout=20000)
    except Exception:
        pass
    if new.count() < 1:
        raise PilotError('Teams has no New chat button in the expected place. Nothing was sent.')
    new.first.click(timeout=8000)
    page.wait_for_timeout(2500)
    to = page.locator('input[aria-label^="Enter name"]')        # "Enter name, chat, channel, email or tag"
    try:
        to.first.wait_for(state='visible', timeout=10000)
    except Exception:
        pass
    if to.count() != 1:
        raise PilotError('The chat recipient box differs from the inspected layout. Nothing was sent.')
    clear_recipients(page, to)
    to.click(timeout=8000)
    to.fill(want)
    page.wait_for_timeout(2500)
    options = page.get_by_role('option')
    matches = [i for i in range(min(options.count(), 25))
               if _norm((options.nth(i).inner_text() or '').split('\n')[0]) == _norm(want)]
    if len(matches) != 1:
        raise PilotError('The exact name was not found once in Teams people search (' + str(len(matches)) + ' matches). Nothing was sent.')
    options.nth(matches[0]).click(timeout=8000)
    page.wait_for_timeout(1500)
    check_recipients(page, want)
    return compose_box(page)


def clear_recipients(page, to):
    """Teams keeps an unsent "new message" draft, so recipients from an earlier visit can already sit in the To: line.
    Remove them (Backspace in the empty box drops the last one) so only the student we add remains. Refuse if any stay."""
    row = to.locator('xpath=ancestor::div[starts-with(normalize-space(.), "To:")][1]')
    tags = row.locator('.fui-Tag')
    page.wait_for_timeout(2500)                  # a saved draft's recipients can appear a moment after the box does
    for _ in range(60):
        if tags.count() == 0:
            return
        dismiss = tags.first.locator('.fui-Tag__dismissIcon, [class*="dismiss"]')
        try:
            if dismiss.count():
                dismiss.first.click(timeout=3000)       # the small x on the chip
            else:
                tags.first.focus(); page.keyboard.press('Delete')
        except Exception:
            to.click(timeout=8000); page.keyboard.press('Backspace')
        page.wait_for_timeout(400)
    if tags.count():
        raise PilotError('Could not clear leftover recipients from the Teams draft. Nothing was sent.')


def check_recipients(page, want):
    """The "To:" line must hold exactly this one person and nobody else (a leftover recipient would make a group chat)."""
    row = page.locator('input[aria-label^="Enter name"]').locator('xpath=ancestor::div[starts-with(normalize-space(.), "To:")][1]')
    if row.count() != 1:
        raise PilotError('The chat recipient line differs from the inspected layout. Nothing was sent.')
    rest = _norm(row.inner_text()).replace('to:', '', 1).replace(_norm(want), '', 1).strip()
    if _norm(want) not in _norm(row.inner_text()) or rest:
        raise PilotError('The chat recipients are not exactly the expected student. Nothing was sent.')


def clear_box(page, box):
    """Empty the message box (nothing is ever sent from here)."""
    try:
        box.click(timeout=8000)
        page.keyboard.press('ControlOrMeta+a'); page.keyboard.press('Backspace')
        page.wait_for_timeout(500)
    except Exception:
        pass


def one_student(page, st, mode, ask):
    sid, name, text = st['student_id'], st['target_name'], st['message']
    box = open_chat(page, name)
    if box.inner_text().strip():
        raise PilotError('The message box was not empty. Nothing was sent.')
    if mode == 'inspect':
        return {'student_id': sid, 'chat_ready': True, 'read_at': time.time()}
    ask(sid)
    # re-check the recipient immediately before typing: the page may have moved on while the parent was confirming
    check_recipients(page, display_name(name))
    page.wait_for_timeout(1500)              # let Teams finish settling after the recipient was added
    kept = False
    for _ in range(2):                       # Teams' editor ignores .fill(): text must arrive as typed input
        box.click(timeout=8000)
        page.keyboard.insert_text(text)
        page.wait_for_timeout(1200)
        if _norm(box.inner_text()) == _norm(text):
            kept = True
            break
        clear_box(page, box)                 # wrong, doubled or partial text: wipe it and try once more
    if not kept:
        clear_box(page, box)
        raise PilotError('The message box did not keep the approved text. Check Teams; nothing was sent.')
    box.press('Enter')
    page.wait_for_timeout(2500)
    try:
        cleared = not compose_box(page).inner_text().strip()
        shown = page.get_by_text(text[:60], exact=False).count() >= 1
    except Exception:
        cleared = shown = False
    if not (cleared and shown):
        raise PilotError('The message may have been sent, but Teams could not confirm it. Check this chat in Teams before trying again.')
    return {'student_id': sid, 'sent': True, 'verified': True, 'read_at': time.time()}


def run_many(req, ask, emit):
    """req: {mode: inspect|send, students: [{student_id, target_name, message}]}. One Chrome session."""
    if os.environ.get('SF_FORBID_BROWSER'):
        raise PilotError('Browser use is switched off for tests.')
    from playwright.sync_api import sync_playwright
    T.PROFILE.mkdir(parents=True, exist_ok=True)
    mode = req['mode']
    try:
        with T.BrowserLock(), sync_playwright() as p:
            ctx = T._launch(p)
            try:
                page = ctx.pages[0] if ctx.pages else ctx.new_page()
                page.goto(T.TEAMS, wait_until='domcontentloaded')
                page.wait_for_timeout(4000)
                for n, st in enumerate(req['students']):
                    if n:      # a fresh Teams page for every student: the previous student's recipient must not stay in the "To:" line
                        page.goto(T.TEAMS, wait_until='domcontentloaded'); page.wait_for_timeout(3000)
                    try:
                        emit({'item': one_student(page, st, mode, ask)})
                    except PilotError as e:
                        emit({'item': {'student_id': st['student_id'], 'error': str(e)}})
                        if mode == 'send':
                            return                       # a problem while sending stops the run: never send on past it
            finally:
                ctx.close()
    except PilotError:
        raise
    except T.ReadError as e:
        raise PilotError(str(e)[:300]) from None
    except Exception as e:
        raise PilotError('Teams stopped (' + type(e).__name__ + '). If a message may have been sent, check Teams before trying again.') from None


def main():
    def ask(sid):
        print(json.dumps({'authorize': sid}), flush=True)
        if sys.stdin.readline().strip() != 'allow':
            raise PilotError('Approval changed or the job was cancelled. Nothing was sent.')
    def emit(msg):
        print(json.dumps(msg), flush=True)
    try:
        run_many(json.loads(sys.stdin.readline()), ask, emit)
        print(json.dumps({'ok': True, 'done': True}), flush=True)
    except Exception as e:
        print(json.dumps({'ok': False, 'error': str(e) if isinstance(e, PilotError) else 'Teams chat stopped. Check Teams before retrying.'}), flush=True)


if __name__ == '__main__':
    main()
