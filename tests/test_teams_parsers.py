import sys, json
from _common import APPDIR, guard, guard_app, block_live_browser
sys.path.insert(0, APPDIR)
import teams_read as T
block_live_browser(T)
ok=[]
def check(l,c,x=""): ok.append(bool(c)); print(("PASS " if c else "FAIL ")+l+(("  | "+str(x)[:200]) if x!="" else ""))

from teams_fixtures import LIST, names, sts, roster, SV, SV_RUBRIC, CLASS_ID, ASSIGNMENT_ID
items = T.parse_list(LIST)
check("1 list: 7 rows read", len(items)==7, len(items))
t4=[x for x in items if x["title"].startswith("Task A") and "Q1" in x["class_name"]][0]
check("  title, class, fractions, date heading", t4["class_name"]=="RCS - H - Q1 ICT 9 [2026-27]" and t4["fractions"]==["2/28","0/2"] and t4["due_heading"]=="Nov 4th" and t4["due_text"]=="Due at 3:00 PM", t4)
check("  initials line is not taken as title", all(len(x["title"])>3 for x in items))
check("  a row with one fraction", [x for x in items if x["title"].startswith("Sample Summative")][0]["fractions"]==["0/8"])
check("  year heading 'Jan 8, 2027' read", [x for x in items if x["title"]=="Stage 5 – Sample Share"][0]["due_heading"]=="Jan 8, 2027")
# matching
m=T.match_assignment(items,"RCS - H - Q1 ICT 9 [2026-27]","Task A: Build & Share")
check("2 match on class AND title picks the Q1 one", m["class_name"].endswith("Q1 ICT 9 [2026-27]") and m["fractions"]==["2/28","0/2"])
try: T.match_assignment(items,"RCS - H - Q1 ICT 9 [2026-27]","Task A"); check("  partial title refused", False)
except T.ReadError as e: check("  partial title refused, near candidates listed", e.kind=="differs" and len(e.extra["candidates"])>=2, e.extra)
try: T.match_assignment(items+[dict(t4)],"RCS - H - Q1 ICT 9 [2026-27]","Task A: Build & Share"); check("  two exact matches refused", False)
except T.ReadError as e: check("  two exact matches refused", "2 assignments" in str(e))

r=T.parse_roster(roster(list(zip(names,sts)),6,6))
check("3 roster: whole-row counts, 6 students", r["statuses"]=={"Viewed":4,"Not turned in":1,"Turned in":1} and r["rows_read"]==6 and r["consistent"], r)
check("  'Returned' is not counted from the tab label", "Returned" not in r["statuses"] and r["returned"]==0 and r["to_return"]==6)
check("  'Turned in' not counted inside 'Not turned in'", r["statuses"]["Turned in"]==1)
check("  no names in the result", not any(n in json.dumps(r) for _,n in names))
r2=T.parse_roster(roster(list(zip(names,sts)),7,7))
check("  rows not matching 'N results found' -> inconsistent", r2["consistent"] is False)
r3=T.parse_roster(roster(list(zip(names,["Viewed"]*5+["Needs a look"])),6,6))
check("  unknown status reported", r3["unknown_statuses"]=={"Needs a look":1}, r3["unknown_statuses"])
r4=T.parse_roster(roster(list(zip(names,sts)),6,6).replace("Test, Charlie\n","").replace("Test, Charlie",""))
check("  ragged rows -> inconsistent, no crash", r4["consistent"] is False)
r5=T.parse_roster("nonsense")
check("  unrelated text -> inconsistent, no crash", r5["consistent"] is False and r5["rows_read"]==0)

v=T.parse_student_view(SV)
check("4 student view: title, due, flags", v["title"]=="Task A: Build & Share" and v["due"]=="Due November 4, 2026 3:00 PM" and v["multiple_submissions"] and v["is_preview"] and v["found"], {k:v[k] for k in ("title","due")})
check("  instructions kept whole, stops at Reference materials", v["instructions"].startswith("Instructions:") and "No crashes: test every path." in v["instructions"] and "Sample deck" not in v["instructions"], v["instructions"][-60:])
check("  reference materials listed by name, marked not read", v["reference_materials"]==["Sample deck.pptx","Sample docs"] and v["reference_materials_read"] is False)
check("  points section", v["points"]=="No points", v["points"])
check("  Teams' flashcards widget is dropped", "flashcards" not in json.dumps(v))
check("  sections found", v["sections_found"]==["Instructions","Reference materials","My work","Points"], v["sections_found"])
check("  blank-line runs collapsed", "\n\n\n" not in v["instructions"])
v2=T.parse_student_view("Back\nSome other page\nHello")
check("  a non-assignment page is not 'found'", v2["found"] is False)
v3=T.parse_student_view(SV.replace("Reference materials\nSample deck.pptx\nSample docs\n",""))
check("  no Reference materials section -> empty list, instructions to next heading", v3["reference_materials"]==[] and "Sample docs" not in v3["instructions"] and v3["instructions"].endswith("every path."))
# a rubric-like heading inside instructions stays inside instructions
v4=T.parse_student_view(SV.replace("1. Keep building.","Rubric\nEmerging: starts\nProficient: finishes\n1. Keep building."))
check("  a 'Rubric' line inside the instructions stays in the instructions (no separate rubric section assumed)", "Proficient: finishes" in v4["instructions"])
u="https://assignments.example.test/classes/11111111-2222-4333-8444-555555555555/assignment-review/aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee?x=1"
u2="https://assignments.example.test/classes/11111111-2222-4333-8444-555555555555/assignments/aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee/preview"
check("5 ids from the roster and preview addresses agree", T.ids_from_url(u)==T.ids_from_url(u2) and T.ids_from_url(u)["assignment_id"].startswith("aaaaaaaa"))
check("  no ids from other addresses", T.ids_from_url("https://x/classes/all/list")=={"class_id":"","assignment_id":""})
pv="https://assignments.example.test/classes/11111111-2222-4333-8444-555555555555/assignments/aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee/preview"
check("6 preview address: plain, trailing slash, query and fragment all count", all(T.is_preview_url(x) for x in (pv, pv+"/", pv+"?a=1", pv+"#top", pv+"/?a=1#x")))
check("  roster address and other pages are not the preview", not T.is_preview_url(u) and not T.is_preview_url("") and not T.is_preview_url(pv+"/edit"))
sh=T.url_shape(pv+"?token=SECRET#x")
check("  address shape masks ids and drops the query value", "<id>" in sh and "SECRET" not in sh and "11111111" not in sh and sh.startswith("/classes/<id>/assignments/<id>/preview"), sh)
rv=u.split("?")[0]
check("  roster address: review path counts (query ok); preview, list and empty do not", T.is_review_url(rv) and T.is_review_url(u) and not T.is_review_url(pv) and not T.is_review_url("https://assignments.example.test/classes/all/list") and not T.is_review_url(""))
vr=T.parse_student_view(SV_RUBRIC); vn=T.parse_student_view(SV)
check("7 rubric marker detected: present, never read", vr["rubric_present"] is True and vr["rubric_read"] is False and vn["rubric_present"] is False)
check("  marker kept out of instructions and points; instructions unchanged", vr["instructions"] == vn["instructions"] and vr["points"] == vn["points"] and "View rubric" not in vr["instructions"] and "View rubric" not in vr["points"], vr["points"])
vt=T.parse_student_view(SV.replace("1. Keep building.","Rubric\nView rubric\n1. Keep building."))
check("  a Rubric line the teacher wrote mid-instructions is not the marker", vt["rubric_present"] is False and "View rubric" in vt["instructions"])
va=T.parse_student_view("Back\nTask\nDue Nov 4\nInstructions\nDo it.\n\nRubric\nView rubric\nPoints\nNo points")
check("  marker straight after the instructions does not leak into them", va["instructions"] == "Do it." and va["rubric_present"] is True, va["instructions"])
vb=T.parse_student_view("Back\nTask\nDue Nov 4\nInstructions\nDo it.\nPoints\nNo points\nRubric\nView rubric")
check("  marker after Points does not pollute the points value", vb["points"] == "No points" and vb["rubric_present"] is True, vb["points"])
check("  three states from the parser: absent / present, not read", T.parse_student_view(SV)["rubric_present"] is False and vb["rubric_present"] is True and vb["rubric_read"] is False)
vw=T.parse_student_view("Back\nTask\nDue Nov 4\nInstructions\nMark your own work against the rubric before you hand it in.\nRubric\nPoints\n5")
check("  'rubric' as ordinary wording (inside a sentence, or a final line on its own) is never trimmed or detected", vw["rubric_present"] is False and vw["instructions"] == "Mark your own work against the rubric before you hand it in.\nRubric", vw["instructions"])
vm=T.parse_student_view("Back\nTask\nDue Nov 4\nInstructions\nPart A\nRubric\nView rubric\nPart B\nPoints\n5")
check("  a marker-looking pair in the MIDDLE of the instructions stays (only the end of the block is Teams' marker)", vm["rubric_present"] is False and "Part B" in vm["instructions"] and "View rubric" in vm["instructions"])
pr=T.apply_rubric_probe(vn, {"control_names": ["View rubric"], "text_lines": []})
check("8 a 'View rubric' CONTROL counts even when the page text has no such line", pr["rubric_present"] is True and pr["rubric_found_by"] == "page control" and "rubric_note" not in pr)
pl=T.apply_rubric_probe(vn, {"control_names": ["Open grading rubric guide"], "text_lines": ["See rubric below"]})
check("  a loosely named control or a text mention is only reported, not treated as the marker", pl["rubric_present"] is False and "none was exactly" in pl["rubric_note"] and "Open grading rubric guide" in pl["rubric_note"], pl.get("rubric_note"))
check("  nothing found, nothing invented; text detection is kept and labelled", "rubric_note" not in T.apply_rubric_probe(vn, {"control_names": [], "text_lines": []}) and T.apply_rubric_probe(vr, {})["rubric_found_by"] == "page text")
print(f"\n{sum(ok)}/{len(ok)} passed"); sys.exit(0 if all(ok) else 1)

# ---- the Edit assignment page (the source the reader uses first)
ed = T.parse_edit_page({"title": " Task 2: Define & Ideate ", "instructions": "Instructions:\n\n\nDo it.\n\n\n\nThen this.", "due_date": "Thu, Dec 3, 2026",
                        "due_time": "11:59 PM", "attachments": ["Deck.pdf"], "rubrics": ["ICT 9 · Task 2"], "assigned": "All current students"},
                       "Edit assignment\nNo points\nCancel")
check("edit page: title, due, instructions, points", ed["title"] == "Task 2: Define & Ideate" and ed["due"] == "Due Thu, Dec 3, 2026 11:59 PM" and
      ed["instructions"] == "Instructions:\n\nDo it.\n\nThen this." and ed["points"] == "No points" and ed["found"] is True)
check("edit page: attachment names and rubric present, not yet read", ed["reference_materials"] == ["Deck.pdf"] and ed["rubric_present"] is True and ed["rubric_read"] is False and ed["rubric_name"] == "ICT 9 · Task 2")
ed0 = T.parse_edit_page({}, "")
check("edit page: an empty read is not 'found' and invents nothing", ed0["found"] is False and ed0["title"] == "" and ed0["due"] == "" and ed0["rubric_present"] is False)
