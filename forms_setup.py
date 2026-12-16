"""The Microsoft Form planned for an assignment: its student link and its questions, as saved in the Design step.

The teacher lists the questions in SF; SF builds the Form (forms_create.py, see docs/FORMS-CREATE-NOTES.md) or the teacher
builds it by hand and pastes its student link; Create draft in Teams then puts that link in the student instructions.
Nothing here contacts Forms. Mirrors formLinkProblem() and the question rules in ui/assignment.js.
"""
import re
from urllib.parse import urlsplit, parse_qs

FORMS_TYPES = ("forms", "forms_sharepoint")          # design.submission.type values that hand in through a Form
HOSTS = ("forms.cloud.microsoft", "forms.office.com")
KINDS = ("long", "short", "choice")                  # long answer, short answer, choice (one or several answers)
MAX_QUESTIONS, MAX_TEXT, MAX_CHOICES = 40, 300, 20
_ID = re.compile(r"[A-Za-z0-9_-]{20,200}")
_SHORT = re.compile(r"[A-Za-z0-9]{6,20}")


class FormLinkError(ValueError):
    pass


class FormPlanError(ValueError):
    pass


def student_link(url):
    """The Form's student (response) link, tidied, or FormLinkError saying what is wrong with it.
    Accepts .../Pages/ResponsePage.aspx?id=<id> and the short .../r/<code> link, on the two Forms hosts only."""
    url = str(url or "").strip()
    if not url:
        raise FormLinkError("Paste the Form's student link (Collect responses → Copy link).")
    try:
        p = urlsplit(url)
    except ValueError:
        raise FormLinkError("That isn't a web address.") from None
    if p.scheme != "https" or (p.hostname or "") not in HOSTS or p.username or p.password or p.port:
        raise FormLinkError("Use a link from Microsoft Forms (forms.cloud.microsoft or forms.office.com).")
    path = p.path.rstrip("/")
    if path.lower().endswith("/designpagev2.aspx") or path.lower().endswith("/designpage.aspx"):
        raise FormLinkError("That is the Form's editing link. Students need the link from Collect responses → Copy link.")
    if path.lower() == "/pages/responsepage.aspx":
        q = parse_qs(p.query)
        ids = q.get("id", [])
        if len(ids) != 1 or not _ID.fullmatch(ids[0]):
            raise FormLinkError("The Form link is missing its id. Copy it again from Collect responses.")
        return f"https://{p.hostname}/Pages/ResponsePage.aspx?id={ids[0]}"
    m = re.fullmatch(r"/r/([^/]+)", path)
    if m and _SHORT.fullmatch(m.group(1)):
        return f"https://{p.hostname}/r/{m.group(1)}"
    raise FormLinkError("That isn't a Form's student link. Copy it from Collect responses → Copy link.")


def questions(design):
    """The saved questions, tidied: [{'text', 'kind', 'required', 'choices', 'multiple'}]. Blank questions are dropped."""
    raw = (((design or {}).get("form") or {}).get("questions")) or []
    out = []
    for q in raw if isinstance(raw, list) else []:
        if not isinstance(q, dict):
            continue
        text = " ".join(str(q.get("text") or "").split())
        if not text:
            continue
        kind = q.get("kind") if q.get("kind") in KINDS else "long"
        choices = [" ".join(c.split()) for c in str(q.get("choices") or "").split("\n") if c.strip()] if kind == "choice" else []
        out.append({"text": text, "kind": kind, "required": q.get("required") is not False, "choices": choices,
                    "multiple": kind == "choice" and bool(q.get("multiple"))})
    return out


def question_problems(qs):
    """Sentences for the teacher; empty when the questions can be used to build a Form."""
    out = []
    if len(qs) > MAX_QUESTIONS:
        out.append(f"More than {MAX_QUESTIONS} questions.")
    seen = set()
    for i, q in enumerate(qs, 1):
        if len(q["text"]) > MAX_TEXT:
            out.append(f"Question {i} is over {MAX_TEXT} characters.")
        key = q["text"].lower()
        if key in seen:
            out.append(f"Question {i} has the same wording as an earlier one, so their answers couldn't be told apart.")
        seen.add(key)
        if q["kind"] == "choice":
            if len(q["choices"]) < 2:
                out.append(f"Question {i} needs at least two choices.")
            elif len(q["choices"]) > MAX_CHOICES:
                out.append(f"Question {i} has more than {MAX_CHOICES} choices.")
            elif len({c.lower() for c in q["choices"]}) != len(q["choices"]):
                out.append(f"Question {i} lists the same choice twice.")
    return out


MAX_TITLE = 90                                        # Forms' own limit on a Form title


def plan(rec):
    """What SF builds in Forms for an assignment record: {'title', 'questions'}. FormPlanError says what to fix first."""
    rec = rec or {}
    design = rec.get("design") or {}
    if (design.get("submission") or {}).get("type") not in FORMS_TYPES:
        raise FormPlanError("Set Students submit to Microsoft Forms first.")
    title = " ".join(str(rec.get("title") or "").split())
    if not title:
        raise FormPlanError("Give the assignment a title first: the Form is named after it.")
    if len(title) > MAX_TITLE:
        raise FormPlanError(f"The title is over {MAX_TITLE} characters, the longest Forms allows. Shorten it first.")
    qs = questions(design)
    if not qs:
        raise FormPlanError("Add the Form's questions first.")
    problems = question_problems(qs)
    if problems:
        raise FormPlanError(" ".join(problems))
    return {"title": title, "questions": qs}


def response_link(form_id):
    """The student link for a Form id (the id in the editor's address)."""
    return student_link(f"https://forms.cloud.microsoft/Pages/ResponsePage.aspx?id={form_id}")


def differences(planned, found):
    """What the Form read back from Forms gets wrong, compared with the plan: a list of short sentences (empty = matches).
    found: {'title', 'questions': [...same shape as questions()...], 'settings': {'school_only', 'record_name', 'one_response'}}."""
    out = []
    if " ".join(str(found.get("title") or "").split()) != planned["title"]:
        out.append("The Form's title doesn't match.")
    got = found.get("questions") or []
    if len(got) != len(planned["questions"]):
        out.append(f"The Form has {len(got)} question(s); {len(planned['questions'])} were planned.")
    for i, (want, have) in enumerate(zip(planned["questions"], got), 1):
        for key, what in (("text", "wording"), ("kind", "answer type"), ("required", "Required setting"),
                          ("choices", "choices"), ("multiple", "more-than-one-answer setting")):
            if want[key] != have.get(key):
                out.append(f"Question {i}: the {what} doesn't match.")
    st = found.get("settings") or {}
    for key, what in (("school_only", "Only people in your school can respond"), ("record_name", "Record name"),
                      ("one_response", "One response per person")):
        if st.get(key) is not True:
            out.append(f"Settings: \u201c{what}\u201d isn't on.")
    return out
