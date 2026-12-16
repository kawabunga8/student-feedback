"""Forms in Setup, stage 2: the Form's student link and planned questions, and the Teams draft that links to the Form.
Synthetic only: no Forms or Teams contact."""
import os, sys, tempfile
from _common import APPDIR, guard
HOME = tempfile.mkdtemp(); os.environ['HOME'] = HOME; guard(HOME); sys.path.insert(0, APPDIR)
import forms_setup as F, teams_create as C

ok = []
def check(label, cond, info=''):
    ok.append(bool(cond)); print(('PASS ' if cond else 'FAIL ') + label + ('' if cond else f'  [{info}]'), flush=True)
def problem(url):
    try: F.student_link(url); return ''
    except F.FormLinkError as e: return str(e)

ID = 'esp69cHP8U-gKgvmI6clANA712RQ_a5PqXxFJribxGRUMEo2QzM2NUpD'
LONG = 'https://forms.cloud.microsoft/Pages/ResponsePage.aspx?id=' + ID
check('response link accepted and kept as is', F.student_link(LONG) == LONG)
check('old forms.office.com host and short /r/ link accepted', F.student_link('https://forms.office.com/r/AbC123xyZ') == 'https://forms.office.com/r/AbC123xyZ'
      and F.student_link(LONG.replace('forms.cloud.microsoft', 'forms.office.com')).startswith('https://forms.office.com/Pages/ResponsePage.aspx?id='))
check('extra parameters and a trailing slash are tidied away', F.student_link(LONG + '&embed=true') == LONG and F.student_link('https://forms.cloud.microsoft/r/AbC123xyZ/') == 'https://forms.cloud.microsoft/r/AbC123xyZ')
check('the editing link is refused with a pointer to Collect responses', 'editing link' in problem('https://forms.cloud.microsoft/Pages/DesignPageV2.aspx?subpage=design&id=' + ID))
check('other hosts, http, look-alike hosts and credentials are refused', all(problem(u) for u in [
      'https://evil.example/Pages/ResponsePage.aspx?id=' + ID, LONG.replace('https:', 'http:'), LONG.replace('forms.cloud.microsoft', 'forms.cloud.microsoft.evil.example'),
      LONG.replace('https://', 'https://user@'), LONG.replace('forms.cloud.microsoft', 'forms.cloud.microsoft:8443')]))
check('missing or repeated id, odd short codes and other paths are refused', all(problem(u) for u in [
      'https://forms.cloud.microsoft/Pages/ResponsePage.aspx', LONG + '&id=' + ID, 'https://forms.office.com/r/ab', 'https://forms.office.com/r/abc$def1',
      'https://forms.cloud.microsoft/', '']))

design = {'form': {'link': LONG, 'questions': [
    {'text': '  Explain how   your design meets the brief. ', 'kind': 'long'},
    {'text': 'Did you test it?', 'kind': 'choice', 'choices': 'Yes\n No \n\nPartly', 'multiple': False, 'required': True},
    {'text': 'One change', 'kind': 'short', 'required': False},
    {'text': '   ', 'kind': 'long'}, 'junk', {'text': 'Odd kind', 'kind': 'upload'}]}}
qs = F.questions(design)
check('questions are tidied, blanks and junk dropped, unknown kinds become long answer',
      [q['text'] for q in qs] == ['Explain how your design meets the brief.', 'Did you test it?', 'One change', 'Odd kind'] and qs[3]['kind'] == 'long', qs)
check('choices one per line, required defaults on, an explicit False is kept', qs[1]['choices'] == ['Yes', 'No', 'Partly'] and qs[0]['required'] and not qs[2]['required'])
check('these questions have no problems', F.question_problems(qs) == [], F.question_problems(qs))
bad = F.questions({'form': {'questions': [{'text': 'Pick', 'kind': 'choice', 'choices': 'Only one'}, {'text': 'pick', 'kind': 'long'},
                                           {'text': 'Twice', 'kind': 'choice', 'choices': 'A\na'}]}})
probs = ' '.join(F.question_problems(bad))
check('too few choices, the same wording twice and a repeated choice are each reported', 'Question 1 needs at least two choices' in probs and 'Question 2 has the same wording' in probs and 'Question 3 lists the same choice twice' in probs, probs)

# Create draft in Teams: a Forms assignment becomes an ordinary assignment that links to the Form
rec = {'title': 'Synthetic design task', 'instructions': 'Do the task.\n\nWhere to submit: complete this Microsoft Form: ' + LONG,
       'design': {'teamsClass': 'Synthetic Class', 'submission': {'type': 'forms'}, 'form': {'link': LONG}}}
def refuses(fn, part=''):
    try: fn(); return False
    except ValueError as e: return not part or part in str(e)
check('a Forms assignment with its link in the instructions can become a Teams draft', C.payload(rec)['instructions'].endswith(LONG))
check('Forms and SharePoint is treated the same way', C.payload({**rec, 'design': {**rec['design'], 'submission': {'type': 'forms_sharepoint'}}})['title'] == rec['title'])
check('no Form link: refused, saying where to add it', refuses(lambda: C.payload({**rec, 'design': {**rec['design'], 'form': {'link': ''}}}), 'student link'))
check('an editing link: refused', refuses(lambda: C.payload({**rec, 'design': {**rec['design'], 'form': {'link': LONG.replace('ResponsePage', 'DesignPageV2')}}}), 'editing link'))
check('link saved but missing from the instructions: refused', refuses(lambda: C.payload({**rec, 'instructions': 'Do the task.'}), 'don’t include'))
check('a notebook assignment needs no Form link', C.payload({**rec, 'instructions': 'Do the task.', 'design': {'teamsClass': 'Synthetic Class', 'submission': {'type': 'notebook'}}})['class'] == 'Synthetic Class')

print(f'{ok.count(True)}/{len(ok)} checks passed')
sys.exit(0 if all(ok) else 1)
