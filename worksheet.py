"""Tell a student's answers apart from a worksheet's printed text, using the blank worksheet the teacher pasted.

The two are compared word by word, so different line breaks don't matter. Words on the student's page that are not on
the blank worksheet are the student's, including words typed into table cells. Standard library only; nothing leaves
this laptop."""
import difflib
import re

MARKER = re.compile(r"^\s*(your answer|my answer|your writing space)\b", re.I)
NUMBERED = re.compile(r"^\s*(\d{1,2}[.)]\s|objection\b|extension\b|exit ticket\b)", re.I)
MIN_MATCH = 0.5   # less of the blank worksheet than this on the page: it isn't this worksheet, so don't use it


def _words(text):
    """[(compare form, as written, line number)], leaving out bullets, boxes, blanks and other punctuation-only marks."""
    out = []
    for n, line in enumerate(str(text or "").splitlines()):
        for w in line.split():
            key = re.sub(r"[^a-z0-9]", "", w.lower())
            if key:
                out.append((key, w, n))
    return out


def read(blank, page):
    """None if there is no blank worksheet or the page doesn't look like it. Otherwise
    {"spaces": [{"question", "answer", "choice"}], "extra": [{"question", "answer"}]}: one entry per answer space
    (answer "" if left blank), and anything typed elsewhere, such as in a table."""
    sheet, mine = _words(blank), _words(page)
    if not sheet:
        return None
    ops = difflib.SequenceMatcher(None, [w[0] for w in sheet], [w[0] for w in mine], autojunk=False).get_opcodes()
    if sum(i2 - i1 for tag, i1, i2, _, _ in ops if tag == "equal") < MIN_MATCH * len(sheet):
        return None
    lines = [x.strip() for x in str(blank).splitlines()]
    marked = [n for n, x in enumerate(lines) if MARKER.match(x)]
    marks = marked if len(marked) >= 2 else [n for n, x in enumerate(lines) if x.endswith("?") or NUMBERED.match(x)]

    def question(n):
        """The printed line an answer at line n belongs to (skipping the "Your answer:" label itself)."""
        return next((lines[i] for i in range(n, -1, -1) if lines[i] and not MARKER.match(lines[i])), "")

    spaces = [{"question": question(n), "answer": "", "choice": lines[n].lower().startswith("my answer")} for n in marks]
    extra = []
    for tag, i1, i2, j1, j2 in ops:
        if tag not in ("insert", "replace"):
            continue
        if "".join(w[0] for w in sheet[i1:i2]) == "".join(w[0] for w in mine[j1:j2]):
            continue                                   # the same text, only split into words differently
        text = " ".join(w[1] for w in mine[j1:j2])
        at = sheet[i1 - 1][2] if i1 else 0             # the printed line the typing follows
        k = max((i for i, n in enumerate(marks) if n <= at), default=None)
        # it fills that space unless more of the worksheet's own text lies in between
        if k is not None and not any(lines[i] and not MARKER.match(lines[i]) for i in range(marks[k] + 1, at + 1)):
            spaces[k]["answer"] = (spaces[k]["answer"] + " " + text).strip()
        else:
            extra.append({"question": question(at), "answer": text})
    return {"spaces": spaces, "extra": extra}


def for_model(found):
    """The request text for the drafting model: the student's words, each with the printed line it follows."""
    done = [s for s in found["spaces"] if s["answer"]]
    blank = [s for s in found["spaces"] if not s["answer"]]
    out = [f"This is a worksheet. The student filled in {len(done)} of {len(found['spaces'])} answer spaces. Only the "
           "lines starting \"Student wrote:\" are the student's own words. Question lines are the teacher's: never credit "
           "the student with anything that appears only in a question."]
    out += [f"Question (teacher's): {s['question']}\nStudent wrote: {s['answer']}" for s in done + found["extra"]]
    if blank:
        out.append("Left blank (not answered):\n" + "\n".join(f"- {s['question']}" for s in blank))
    return "\n\n".join(out)
