"""Create the Form in Microsoft Forms: plan, server job and Design button, entirely synthetic (no Forms, no real profile).
The browser script itself (forms_create.py) was checked against the real Forms editor with a throwaway Form."""
import copy, json, os, sys, tempfile, threading, time
from _common import APPDIR, LAUNCH, guard, guard_app
home=tempfile.mkdtemp();os.environ['HOME']=home;guard(home);sys.path.insert(0,APPDIR)
import app as A, forms_setup as F, forms_create as C
from playwright.sync_api import sync_playwright
from http.server import ThreadingHTTPServer
checks=[]
def check(label,v,extra=''):
 checks.append(bool(v));print(('PASS ' if v else 'FAIL ')+label+(('  | '+str(extra)[:200]) if extra and not v else ''),flush=True)
def refuses(fn,part=''):
 try:fn();return False
 except (ValueError,FileNotFoundError) as e:return not part or part in str(e)
FID='AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-abcd'
Q=[{'text':'Explain how your design meets the brief.','kind':'long','required':True,'choices':'','multiple':False},
   {'text':'Which tools did you use?','kind':'choice','required':True,'choices':'Laser cutter\n3D printer','multiple':True},
   {'text':'One thing to change','kind':'short','required':False,'choices':'','multiple':False}]
rec={'title':'Synthetic make task','instructions':'Make it.','design':{'teamsClass':'Synthetic Class','submission':{'type':'forms'},'form':{'link':'','questions':Q},'teacherNotes':'PRIVATE NOTE'}}

# ---- the plan
plan=F.plan(rec)
check('plan: the title and tidied questions only, nothing teacher-only',set(plan)=={'title','questions'} and plan['title']=='Synthetic make task' and plan['questions'][1]['choices']==['Laser cutter','3D printer'] and 'PRIVATE' not in json.dumps(plan))
check('plan: refused when the hand-in isn\'t a Form',refuses(lambda:F.plan({**rec,'design':{**rec['design'],'submission':{'type':'teams'}}}),'Microsoft Forms'))
check('plan: refused without a title, or with a title over 90 characters',refuses(lambda:F.plan({**rec,'title':' '}),'title') and refuses(lambda:F.plan({**rec,'title':'x'*91}),'90'))
check('plan: refused without questions',refuses(lambda:F.plan({**rec,'design':{**rec['design'],'form':{'questions':[]}}}),'questions'))
check('plan: refused when a question has a problem (one choice)',refuses(lambda:F.plan({**rec,'design':{**rec['design'],'form':{'questions':[{'text':'Pick','kind':'choice','choices':'Only'}]}}}),'two choices'))
check('the student link is built from the Form id',F.response_link(FID)=='https://forms.cloud.microsoft/Pages/ResponsePage.aspx?id='+FID)
good={'title':plan['title'],'questions':copy.deepcopy(plan['questions']),'settings':{'school_only':True,'record_name':True,'one_response':True}}
check('read-back that matches has no differences',F.differences(plan,good)==[])
bad=copy.deepcopy(good);bad['questions'][1]['choices']=['Laser cutter'];bad['questions'][2]['required']=True;bad['settings']['one_response']=False
d=F.differences(plan,bad)
check('read-back differences are named: choices, Required, a setting',any('Question 2: the choices' in x for x in d) and any('Question 3: the Required' in x for x in d) and any('One response per person' in x for x in d),d)
check('a missing or extra question is noticed',any('2 question' in x for x in F.differences(plan,{**good,'questions':good['questions'][:2]})))
check('the editor id is read from its address, and a missing id refused',C.form_id_of('https://forms.cloud.microsoft/Pages/DesignPageV2.aspx?subpage=design&id='+FID)==FID and refuses(lambda:C.form_id_of('https://forms.cloud.microsoft/Pages/DesignPageV2.aspx'),'without a Form id'))
os.environ['SF_FORBID_BROWSER']='1'
check('the browser guard refuses a live run in tests',refuses(lambda:C.run(plan),'switched off'))

# ---- the server job
guard_app(A,home);A.course_data=lambda:{'courses':[{'name':'Synthetic Class','grades':[10],'department':''}],'quarters':[{'label':'Q2','start':'2026-11-01','end':'2027-01-01'}],'school_year':'2026-27'}
A.load_standards=lambda:{}
r=A.save_assignment_record(rec);aid=r['id'];A.start_worker();seen=[]
def fake(request,authorize,progress):
 with authorize():
  seen.append(copy.deepcopy(request));progress({'form_id':FID})
 return {'verified':True,'form_id':FID,'link':F.response_link(FID),'edit_url':'https://forms.cloud.microsoft/Pages/DesignPageV2.aspx?subpage=design&id='+FID,'title':request['title'],'questions':len(request['questions'])}
A.FORMS_CREATE_RUNNER=fake
def wait(j):
 end=time.time()+10
 while time.time()<end and A.QUEUE.get(j['id'])['state'] in ('queued','running'):time.sleep(.05)
 return A.QUEUE.get(j['id'],with_results=True)
claims=lambda:A._read_json(A.APP_DATA/A.FORMS_CLAIMS,{})
check('confirmation and the current version are required',refuses(lambda:A.enqueue_forms_create_job({'assignment':aid,'version':r['version']}),'confirm') and refuses(lambda:A.enqueue_forms_create_job({'assignment':aid,'version':99,'confirm':True}),'confirm'))
linked=A.save_assignment_record({**rec,'title':'Has a link','design':{**rec['design'],'form':{'link':F.response_link(FID),'questions':Q}}})
check('refused when the assignment already has a Form link',refuses(lambda:A.enqueue_forms_create_job({'assignment':linked['id'],'version':linked['version'],'confirm':True}),'already has a Form link'))
job=wait(A.enqueue_forms_create_job({'assignment':aid,'version':r['version'],'confirm':True,'title':'INJECTED'}))
res=next((x['forms_create'] for x in job.get('drafts',[]) if 'forms_create' in x),{})
check('the job builds from the saved record only, and returns the checked Form',job['state']=='completed' and seen[0]=={'title':plan['title'],'questions':plan['questions']} and res.get('link')==F.response_link(FID),job.get('items'))
check('the Form is recorded for the assignment',claims().get(aid,{}).get('form_id')==FID)
check('a second Form is refused, naming the first one',refuses(lambda:A.enqueue_forms_create_job({'assignment':aid,'version':r['version'],'confirm':True}),'already made a Form'))
check('the job journal holds no question text',Q[0]['text'] not in json.dumps({k:v for k,v in A.QUEUE.get(job['id']).items() if k not in ('drafts','items')}))
job2=wait(A.enqueue_forms_create_job({'assignment':aid,'version':r['version'],'confirm':True,'again':True}))
check('asking again makes another one',job2['state']=='completed' and len(seen)==2)
# The saved assignment changes before the Form is made: nothing is made and the claim is released.
r2=A.save_assignment_record({**rec,'title':'Another task'})
def stale(request,authorize,progress):
 A.save_assignment_record({**r2,'design':{**r2['design'],'form':{'link':'','questions':Q[:1]}}},r2['version'])
 with authorize():raise AssertionError('must not make the Form')
A.FORMS_CREATE_RUNNER=stale
j=wait(A.enqueue_forms_create_job({'assignment':r2['id'],'version':r2['version'],'confirm':True}))
check('an edit saved before creation stops it, and the claim is released',any(i['state']=='failed' for i in j['items']) and r2['id'] not in claims())
# A failure after the Form exists keeps the claim, so a retry can't silently make a duplicate.
r3=A.save_assignment_record({**rec,'title':'Third task'})
def broke(request,authorize,progress):
 with authorize():progress({'form_id':FID});raise C.FormsError('The Form was made but doesn\'t match the plan after reloading.')
A.FORMS_CREATE_RUNNER=broke
j=wait(A.enqueue_forms_create_job({'assignment':r3['id'],'version':r3['version'],'confirm':True}))
err=next((i.get('error','') for i in j['items'] if i['state']=='failed'),'')
check('a failure after the Form was made says so and keeps its id',"doesn't match" in err and claims().get(r3['id'],{}).get('form_id')==FID,err)
check('so the next request is refused until asked again',refuses(lambda:A.enqueue_forms_create_job({'assignment':r3['id'],'version':r3['version'],'confirm':True}),'already made a Form'))
check('forms_create is never resumed automatically','forms_create' in A.NOT_RESUMABLE)

# ---- the Design button
A.FORMS_CREATE_RUNNER=fake
r4=A.save_assignment_record({**rec,'title':'UI make task'})
A.PORT=18871;A.ALLOWED_HOSTS={'127.0.0.1:18871','localhost:18871'}
http=ThreadingHTTPServer(('127.0.0.1',18871),A.Handler);threading.Thread(target=http.serve_forever,daemon=True).start()
with sync_playwright() as p:
 b=p.chromium.launch(**LAUNCH);pg=b.new_page();errs=[];pg.on('pageerror',lambda e:errs.append(str(e)))
 pg.route('**/api/models',lambda q:q.fulfill(content_type='application/json',body=json.dumps({'models':[{'id':'fake','name':'fake','engine':'Ollama'}],'default':'fake','offline':[]})))
 pg.goto('http://127.0.0.1:18871');pg.wait_for_timeout(1000);pg.on('dialog',lambda d:d.accept())
 pg.locator('#asg-pick').select_option(r4['id']);pg.wait_for_timeout(600);pg.locator('.step').nth(0).click()
 btn=pg.get_by_role('button',name='Create the Form in Microsoft Forms…',exact=True);btn.wait_for(timeout=15000)
 check('Submission setup shows Create the Form',btn.is_visible())
 n=len(seen);btn.click();dlg=pg.get_by_role('dialog',name='Create the Microsoft Form');dlg.wait_for(state='visible')
 txt=dlg.inner_text()
 check('the dialog lists the title and every question, and nothing is made before confirming','UI make task' in txt and '2. Which tools did you use?' in txt and 'choose any: Laser cutter / 3D printer' in txt and 'optional' in txt and len(seen)==n and dlg.get_by_role('button',name='Make the Form').is_disabled())
 dlg.get_by_role('checkbox').check();dlg.get_by_role('button',name='Make the Form').click()
 pg.wait_for_function("document.querySelector('dialog[aria-label=\"Create the Microsoft Form\"] [role=status]').textContent.startsWith('Made and checked in Forms')",timeout=20000)
 check('the Form is made once and its link filled in and saved',len(seen)==n+1 and 'filled in and saved' in dlg.inner_text())
 dlg.get_by_role('button',name='Close',exact=True).click();pg.wait_for_timeout(1500)
 saved=A.load_assignment_record(r4['id'])
 check('the saved assignment has the Form link',saved['design']['form']['link']==F.response_link(FID),saved['design'].get('form'))
 check('with a link, the Create button is hidden and the link field shows it',not btn.is_visible() and pg.get_by_label('Form link (for students)').input_value()==F.response_link(FID))
 check('no page errors',not errs,errs)
 b.close()
http.shutdown();A.QUEUE.stop()
print(f'{sum(checks)}/{len(checks)} checks passed')
sys.exit(0 if all(checks) else 1)
