# Creating a Microsoft Form from Setup: what the Forms page looks like

Explored 2026-12-16 in SF's automated Chrome profile (school account already signed in) by making one test Form,
"SF test – delete me", checking it after a reload, and deleting it (it went to the Forms recycle bin). These notes are for
building `forms_create.py` (Stage 3 of the plan). Names below are accessible names, used with `get_by_role(..., exact=True)`
unless noted.

## Where things are
- Home: `https://forms.cloud.microsoft/` (old forms.office.com redirects). A "What's new in Forms" dialog may appear
  first: button **Got it**. A banner about the new address has a **Dismiss** button; neither blocks anything once closed.
- **New Form** is `button "Create a new form"`. It opens the editor in a **new tab** (`context.pages[-1]`), at
  `/Pages/DesignPageV2.aspx?origin=…&subpage=design&id=<form id>`.
- **The Form exists as soon as the editor opens** (autosaved as "Untitled form"). Record the `id` before doing anything
  else, so an interrupted run resumes instead of making a second Form.
- The student link (in **Collect responses**, `textbox "Link for Collecting Responses"`) is
  `/Pages/ResponsePage.aspx?id=<the same id>`. One stored id gives both the edit and the response address.

## Title and description
- Click `button "Form title Untitled form"` (inside `main`), then `textbox "Form title"` and `textbox "Form description"`
  are contenteditable DIVs. Select all (Meta+A) before typing.
- The banner shows the title and "Saved" once autosave has run: `banner` → button whose name starts with "Form title".

## Questions
- First question: `button "Quick start with"` reveals the type buttons. After that, `button "Add new question"` does.
  **The type buttons hide again whenever a text box gets focus**, so press Add new question before every question.
- Type buttons: **Choice**, **Text**, Rating, Date, Ranking, Likert, Upload File, Net Promoter Score®, Section.
- Question title: `textbox` whose name starts with `"Question title <n>"`. **It already contains the word "Question"**:
  typing without Meta+A gives "QuestionYour text". Always select all first.
- Text question: `switch "Long answer"` (off = single line) and `switch "Required"`.
- Choice question: two option boxes (`textbox` named "Choice Option Text …") pre-filled "Option 1", "Option 2"
  (select all before typing); `button "Add option"` adds "Option 3"; `switch "Multiple answers"`; `switch "Required"`.
- **New questions start as Required** (the second and third did even after the first was set), so set the switch to the
  wanted value every time and check it.
- Only the question being edited shows its switches. To check all of them, click outside (e.g. the page margin) and read
  each question's summary button, whose name is
  `"<n>. Question title <title> <type> [Required to answer]"`, with types seen: `Multi Line Text`, `Single line text`,
  `Single choice`. Choice options don't appear in the summary: read them from the question's text on the page.

## Settings (`button "Settings"`, a side panel; not a dialog)
- `radio "Only people in Richmond Christian School can respond"` (match by "Only people in"): **on by default**.
- `checkbox "Record name"`: **on by default**.
- `checkbox "One response per person"`: **off by default**; SF must turn it on.
- `checkbox` named "…Accept responses": on by default. Start/End date, shuffle and others: off, leave alone.
- The **Collect responses** dialog shows the same three settings again, so they can be checked a second time there.
  **That dialog also has a `button "Send"` that emails invitations through Outlook: SF must never click it.** Close with
  its `button "Close"`.

## Checking after saving
A page reload kept everything: title, description, all three question summaries (titles, types, Required), the three
choice options, and the three settings. Use a reload as the read-back step.

## Finding and deleting (for duplicate checks, and for tests in a real account)
- Home → `tab "My forms"` → `textbox "Search box"` filters by title. Each Form is a button named
  `"<k> of <n> form. Open Form of <title>. … Has <r> responses. …"` plus `button "<title> More options"`.
- The **Recent** tab's menu has no Delete. In **My forms** the menu has Open, Copy, Move to a collection, Move to a group,
  Favorite, **Delete**. Delete asks `alertdialog "Delete this form?"` ("…You can find it in the recycle bin and restore
  it from there.") with Cancel / Delete.
- Before creating, the same search shows whether a Form with this title already exists (duplicate check).

## Already in the account (left alone)
"TEST IMPORT — delete me" (1 response) and an "Untitled form" from earlier work, plus one Form with no title, are still in
My forms. They weren't made by this exploration.

## Built (Stage 3): `forms_create.py`
Design → Submission setup → **Create the Form in Microsoft Forms** runs one `forms_create` job:
1. Opens Forms home and checks **My forms** for a Form with the same title; if there is one, it stops before making anything.
2. Asks the app for permission (the saved assignment must not have changed), then clicks **Create a new form** and reports
   the new Form's id at once, so the app records it even if the run fails later (no silent duplicate on retry).
3. Sets the title, then each question: Quick start with / Add new question → Text or Choice → title (select all, type) →
   choices (Add option for each past two) → Long answer / Multiple answers / Required switches, each set and checked.
   Each question's controls are found inside its own editor: the nearest block around its title box that holds switches.
4. Settings: turns on One response per person; checks Only people in … and Record name (turns them on if off).
5. Reloads, opens each question in turn (clicks only) and reads back wording, type, choices and switches, then the three
   settings. `forms_setup.differences` compares them with the plan; any difference fails the job with the Form's edit link,
   and the link is not saved.

Checked live on 2026-12-16 with a throwaway three-question Form (long answer required, choose-any with three choices
required, short answer optional): it was built, read back with no differences, refused as a duplicate on a second run,
and deleted.
