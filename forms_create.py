"""Build one Microsoft Form from the questions planned in Design, then reload it and check it against the plan.

Runs as a child of the app (browser_pilot_runner), in the app's Chrome profile, where the school account is signed in.
Protocol (one JSON object per line): the app sends the plan ({'title', 'questions'} from forms_setup.plan); the child asks
{'authorize': true} immediately before it creates the Form and waits for "allow"; it reports {'progress': {'form_id'}} as
soon as the Form exists (Forms saves it at once, so an interrupted run leaves a Form behind, and the app must know which);
it ends with {'ok': true, 'result': {...}} or {'ok': false, 'error': '...'}.

What it never does: send the Form (the Collect responses dialog's Send button emails invitations), share it, change or
delete an existing Form, or touch any setting beyond the three below. Page text and student data are never logged.
How the Forms editor behaves is written up in docs/FORMS-CREATE-NOTES.md.
"""
import contextlib
import json
import os
import re
import sys
from urllib.parse import urlsplit, parse_qs
import forms_setup
import teams_read as T

HOME = "https://forms.cloud.microsoft/"
WAIT = 15000


class FormsError(ValueError):
    pass


def _exact(text):
    return re.compile("^" + re.escape(text) + "$")


def _dismiss(page):
    """The "What's new" dialog and the new-address banner, if they are showing."""
    for name in ("Got it", "Dismiss"):
        b = page.get_by_role("button", name=name, exact=True)
        try:
            if b.count() and b.first.is_visible():
                b.first.click(); page.wait_for_timeout(500)
        except Exception:
            pass


def _signed_in(page):
    if T._host(page.url) in T.LOGIN_HOSTS:
        raise FormsError("Sign in to Microsoft Forms in the app's Chrome window first (open Forms there once), then try again. No Form was made.")


def existing_titles(page, title):
    """Titles in My forms that match a search for this title (the duplicate check)."""
    page.get_by_role("tab", name="My forms", exact=True).click(); page.wait_for_timeout(2000)
    box = page.get_by_role("textbox", name="Search box")
    box.fill(""); box.fill(title); page.wait_for_timeout(2500)
    found = []
    for b in page.get_by_role("main").get_by_role("button").all():
        m = re.search(r"Open Form of (.*?)\. ", b.get_attribute("aria-label") or "")
        if m:
            found.append(" ".join(m.group(1).split()))
    box.fill(""); page.wait_for_timeout(500)
    return found


def form_id_of(url):
    ids = parse_qs(urlsplit(url).query).get("id", [])
    if len(ids) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{20,200}", ids[0]):
        raise FormsError("Forms opened an editor without a Form id. Check My forms for an “Untitled form” and delete it.")
    return ids[0]


def put(page, box, text):
    """Replace a contenteditable box's text (they come pre-filled: "Question", "Option 1")."""
    box.click(); page.keyboard.press("Meta+A"); page.keyboard.type(text); page.wait_for_timeout(250)


def title_box(main, n):
    return main.get_by_role("textbox", name=re.compile(rf"^Question title {n}(\s|$)")).first


def editor_of(box):
    """The open question's editor: the nearest block around its title box that holds its switches."""
    return box.locator("xpath=ancestor::div[.//*[@role='switch']][1]")


def set_switch(sw, on):
    if sw.is_checked() != on:
        sw.click(); sw.page.wait_for_timeout(300)
    if sw.is_checked() != on:
        raise FormsError("A question setting didn't change in Forms. The Form was left as it is; check it in Forms.")


def add_question(page, main, n, q):
    first = main.get_by_role("button", name="Quick start with", exact=True)
    if n == 1 and first.count():
        first.click()
    else:
        main.get_by_role("button", name="Add new question").first.click()
    page.wait_for_timeout(700)
    main.get_by_role("button", name="Choice" if q["kind"] == "choice" else "Text", exact=True).first.click()
    page.wait_for_timeout(1200)
    box = title_box(main, n); box.wait_for(timeout=WAIT)
    put(page, box, q["text"])
    ed = editor_of(box)
    if q["kind"] == "choice":
        opts = ed.get_by_role("textbox", name=re.compile(r"^Choice Option Text"))
        for i, choice in enumerate(q["choices"]):
            if i >= opts.count():
                ed.get_by_role("button", name="Add option", exact=True).click(); page.wait_for_timeout(500)
            put(page, opts.nth(i), choice)
        set_switch(ed.get_by_role("switch", name="Multiple answers", exact=True), q["multiple"])
    else:
        set_switch(ed.get_by_role("switch", name="Long answer", exact=True), q["kind"] == "long")
    set_switch(ed.get_by_role("switch", name="Required", exact=True), q["required"])


def open_settings(page, main):
    main.get_by_role("button", name="Settings", exact=True).click(); page.wait_for_timeout(1500)


def read_settings(page):
    return {"school_only": page.get_by_role("radio", name=re.compile(r"^Only people in")).first.is_checked(),
            "record_name": page.get_by_role("checkbox", name="Record name", exact=True).is_checked(),
            "one_response": page.get_by_role("checkbox", name="One response per person", exact=True).is_checked()}


def apply_settings(page, main):
    open_settings(page, main)
    st = read_settings(page)
    if not st["school_only"]:
        page.get_by_role("radio", name=re.compile(r"^Only people in")).first.click(); page.wait_for_timeout(800)
    if not page.get_by_role("checkbox", name="Record name", exact=True).is_checked():
        page.get_by_role("checkbox", name="Record name", exact=True).click(); page.wait_for_timeout(800)
    one = page.get_by_role("checkbox", name="One response per person", exact=True)
    if not one.is_checked():
        one.click(); page.wait_for_timeout(1200)
    page.keyboard.press("Escape"); page.wait_for_timeout(500)


def read_question(page, main, n):
    """Open question n (after a reload) and read what Forms stored: wording, type, choices and switches. Clicks only."""
    summary = main.get_by_role("button", name=re.compile(rf"^{n}\. "))
    if summary.count():
        summary.first.click(); page.wait_for_timeout(900)
    box = title_box(main, n)
    if not box.count():
        return None
    ed = editor_of(box)
    out = {"text": " ".join(box.inner_text().split()), "required": ed.get_by_role("switch", name="Required", exact=True).is_checked()}
    opts = ed.get_by_role("textbox", name=re.compile(r"^Choice Option Text"))
    if opts.count():
        out.update(kind="choice", choices=[" ".join(opts.nth(i).inner_text().split()) for i in range(opts.count())],
                   multiple=ed.get_by_role("switch", name="Multiple answers", exact=True).is_checked())
    else:
        out.update(kind="long" if ed.get_by_role("switch", name="Long answer", exact=True).is_checked() else "short",
                   choices=[], multiple=False)
    return out


def read_back(page, planned):
    page.reload(wait_until="domcontentloaded"); page.wait_for_timeout(6000)
    _dismiss(page)
    main = page.get_by_role("main")
    head = main.get_by_role("button", name=re.compile(r"^Form title "))
    title = re.sub(r"^Form title ", "", head.first.get_attribute("aria-label") or "") if head.count() else ""
    qs = []
    for n in range(1, len(planned["questions"]) + 2):      # one past the plan, to notice an extra question
        q = read_question(page, main, n)
        if q is None:
            break
        qs.append(q)
    page.mouse.click(20, 400); page.wait_for_timeout(500)
    open_settings(page, main)
    settings = read_settings(page)
    page.keyboard.press("Escape"); page.wait_for_timeout(400)
    return {"title": title, "questions": qs, "settings": settings}


def operate(ctx, page, req, authorize=contextlib.nullcontext, progress=lambda d: None):
    planned = {"title": req["title"], "questions": req["questions"]}
    page.goto(HOME, wait_until="domcontentloaded"); page.wait_for_timeout(5000)
    _signed_in(page); _dismiss(page)
    if planned["title"] in existing_titles(page, planned["title"]):
        raise FormsError("A Form with this title is already in My forms. Use its student link, or rename or delete that Form "
                         "in Forms first. No Form was made.")
    with authorize():
        before = len(ctx.pages)
        page.get_by_role("button", name="Create a new form", exact=True).click()
        for _ in range(40):
            if len(ctx.pages) > before:
                break
            page.wait_for_timeout(250)
        fp = ctx.pages[-1] if len(ctx.pages) > before else page
        fp.wait_for_url(re.compile(r"[?&]id="), timeout=WAIT)
        form_id = form_id_of(fp.url)
        progress({"form_id": form_id})
        fp.wait_for_timeout(3000); _dismiss(fp)
        main = fp.get_by_role("main")
        main.get_by_role("button", name=re.compile(r"^Form title ")).first.click(); fp.wait_for_timeout(800)
        put(fp, fp.get_by_role("textbox", name="Form title", exact=True), planned["title"])
        for n, q in enumerate(planned["questions"], 1):
            add_question(fp, main, n, q)
        fp.mouse.click(20, 400); fp.wait_for_timeout(800)
        apply_settings(fp, main)
        fp.wait_for_timeout(3000)                            # Forms autosaves; give it a moment before reloading
        found = read_back(fp, planned)
    problems = forms_setup.differences(planned, found)
    edit_url = f"https://forms.cloud.microsoft/Pages/DesignPageV2.aspx?subpage=design&id={form_id}"
    if problems:
        raise FormsError("The Form was made but doesn't match the plan after reloading: " + " ".join(problems[:4]) +
                         f" Fix it in Forms or delete it (My forms). Its link was not saved. Edit: {edit_url}")
    return {"verified": True, "form_id": form_id, "link": forms_setup.response_link(form_id), "edit_url": edit_url,
            "title": planned["title"], "questions": len(planned["questions"])}


def run(req, authorize=contextlib.nullcontext, progress=lambda d: None):
    if os.environ.get("SF_FORBID_BROWSER"):
        raise FormsError("Browser use is switched off for tests.")
    from playwright.sync_api import sync_playwright
    T.PROFILE.mkdir(parents=True, exist_ok=True)
    with T.BrowserLock(), sync_playwright() as p:
        ctx = T._launch(p)
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            return operate(ctx, page, req, authorize, progress)
        except (FormsError, T.ReadError):
            raise
        except Exception as e:
            raise FormsError("Forms stopped (" + type(e).__name__ + "). A Form may have been made: check My forms before "
                             "trying again. Nothing was sent to students.") from None
        finally:
            ctx.close()


def main():
    @contextlib.contextmanager
    def authorize():
        print(json.dumps({"authorize": True}), flush=True)
        if sys.stdin.readline().strip() != "allow":
            raise FormsError("The assignment changed or the job was cancelled. No Form was made.")
        yield
    def progress(d):
        print(json.dumps({"progress": d}), flush=True)
    try:
        result = run(json.loads(sys.stdin.readline()), authorize, progress)
        print(json.dumps({"ok": True, "result": result}), flush=True)
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e) if isinstance(e, (FormsError, T.ReadError)) else
                          "Forms stopped. Check My forms before trying again."}), flush=True)


if __name__ == "__main__":
    main()
