"""One-student MySchool prototype: invented DOM, temporary HOME, no live browser profile.
Uses an alternate local port; production Student Feedback and Ollama may keep running.
"""
import contextlib, copy, html, json, os, sys, tempfile, threading, time, urllib.request, urllib.error
from _common import APPDIR, LAUNCH, guard, guard_app
HOME=tempfile.mkdtemp();os.environ['HOME']=HOME;guard(HOME);sys.path.insert(0,APPDIR)
import app as A, myschool_post as M
from playwright.sync_api import sync_playwright
from http.server import ThreadingHTTPServer
ok=[]
def check(label, cond):
 ok.append(bool(cond));print(('PASS ' if cond else 'FAIL ')+label,flush=True)
def refuses(fn, text=''):
 try:fn();return False
 except (ValueError,PermissionError) as e:return not text or text in str(e)
URL='https://rcs.myschoolmanagement.com/content/assignment/assignment_edit.php?exercise_id=123'
REQ={'op':'inspect','url':URL,'title':'Synthetic Rhythm','course':'D Synthetic Band 10','target_name':'Example, Alex','code':'PRF','comment':'Your counted rest is clear. Next, compare both attempts.','mark_graded':True}
check('URL rejects off-host, credentials, HTTP, extra parameters and wrong paths',all(refuses(lambda u=u:M.canonical_url(u)) for u in ['https://evil.example/'+M.PATH,URL+'&token=x',URL.replace('https:','http:'),URL.replace('rcs.myschoolmanagement.com','user@rcs.myschoolmanagement.com'),URL.replace('assignment_edit.php','dashboard.php')]))
check('URL canonicalises expected assignment and ignores section fragment',M.canonical_url(URL+'#section_3')==URL)
check('teacher level mapping preserves plus',M.level_code('Proficient+')=='PRF+' and refuses(lambda:M.level_code('')))
check('browser-off guard prevents all live launches',refuses(lambda:M.run(REQ),'switched off'))

def base_state():
 return {'title':REQ['title'],'course':REQ['course'],'publication':'0','students':[{'id':'101','name':'Example, Alex','comment':'Old comment','status':'1','criteria':[{'input':'grade_101_501','selected':'','options':[{'code':'EMG','value':'1'},{'code':'DEV','value':'2'},{'code':'PRF','value':'3'},{'code':'EXT','value':'4'}]}]},{'id':'102','name':'Example, Bailey','comment':'Leave unchanged','status':'1','criteria':[{'input':'grade_102_501','selected':'2','options':[{'code':'EMG','value':'1'},{'code':'DEV','value':'2'},{'code':'PRF','value':'3'},{'code':'EXT','value':'4'}]}]}]}
state=base_state();posts=[]
def markup():
 esc=html.escape
 rows=[]
 for s in state['students']:
  def box(c, inline):
   return '<div class="assessment">'+('<label class="criterion_name">'+esc(c['label'])+'</label>' if inline and c.get('label') else '')+'<input type="hidden" name="grade['+s['id']+'][501]" id="'+c['input']+'" value="'+c['selected']+'">'+''.join('<span class="scale_option" value="'+o['value']+'">'+o['code']+'</span>' for o in c['options'])+'</div>'
  if state.get('layout')=='outcome_rows':   # the live page: the criterion's description sits beside its level buttons in one row
   assessments='<div class="row"><div class="col-sm-8">'+''.join('<div class="row learning_outcome_row"><div class="col-xs-12 learning_outcome_description col-sm-8">\n  '+esc(c.get('label',''))+'\n </div><div class="col-xs-12 col-sm-4">'+box(c,False)+'</div></div>' for c in s['criteria'])+'</div></div>'
  else:
   assessments=''.join(box(c,True) for c in s['criteria'])
  rows.append('<div class="evaluation_group"><img alt="'+esc(s['name'])+'">'+assessments+'<textarea id="submission_comment_'+s['id']+'">'+esc(s['comment'])+'</textarea><select id="submission_status_'+s['id']+'"><option value="1" '+('selected' if s['status']=='1' else '')+'>Not yet graded</option><option value="2" '+('selected' if s['status']=='2' else '')+'>Graded</option></select></div>')
 return '''<html><body><input id="exercise_label" value="'''+esc(state['title'])+'''"><div><input name="course_id" type="radio" checked>'''+esc(state['course'])+'''</div><select id="publication_status_id"><option value="0" selected>No</option></select><a href="#section_3">Assessment</a><div id="student_grid">'''+''.join(rows)+'''</div><button type="button" id="save">save</button><script>
 document.querySelectorAll('.scale_option').forEach(e=>e.onclick=()=>e.parentElement.querySelector('input').value=e.getAttribute('value'));
 document.querySelector('#save').onclick=async()=>{await fetch(location.href,{method:'POST',body:JSON.stringify([...document.querySelectorAll('.evaluation_group')].map(r=>({id:r.querySelector('textarea').id.replace('submission_comment_',''),comment:r.querySelector('textarea').value,status:r.querySelector('select').value,selected:[...r.querySelectorAll('.assessment input')].map(i=>i.value)})))});};
 </script></body></html>'''
def route(r):
 if r.request.method=='POST':
  data=json.loads(r.request.post_data);posts.append(data)
  for item in data:
   s=next(s for s in state['students'] if s['id']==item['id']);s['comment']=item['comment'];s['status']=item['status']
   for c,v in zip(s['criteria'],item['selected']):c['selected']=v
  return r.fulfill(status=200,body='ok')
 return r.fulfill(status=200,content_type='text/html',body=markup())
with sync_playwright() as p:
 browser=p.chromium.launch(**LAUNCH);page=browser.new_page();page.route('**/*',route)
 pre=M.operate(page,REQ)
 check('inspect returns current destination and sends no POST',pre['target_id']=='101' and pre['existing']['comment']=='Old comment' and not posts)
 check('preview retains unpublished state',pre['publication']=='0')
 check('wrong title stops',refuses(lambda:M.operate(page,{**REQ,'title':'Wrong'}),'title or course'))
 check('wrong course stops',refuses(lambda:M.operate(page,{**REQ,'course':'Wrong'}),'title or course'))
 check('unknown student stops',refuses(lambda:M.operate(page,{**REQ,'target_name':'Unknown'}),'student'))
 state['students'][0]['criteria'].append(copy.deepcopy(state['students'][0]['criteria'][0]))
 check('two criteria with one level given are refused instead of assigning a blanket level',refuses(lambda:M.operate(page,REQ),'2 criteria'))
 state=base_state()
 pre=M.operate(page,REQ);denied=[]
 @contextlib.contextmanager
 def deny():
  denied.append(True);raise M.PilotError('Approval changed');yield
 check('approval revoked just before save prevents edits and POST',refuses(lambda:M.operate(page,{**REQ,'op':'save','preview':pre},deny),'Approval changed') and not posts)
 state['students'][1]['comment']='Another teacher edited this'
 check('any remote change after preview refuses Save',refuses(lambda:M.operate(page,{**REQ,'op':'save','preview':pre}),'changed since') and not posts)
 state=base_state();pre=M.operate(page,REQ)
 check('expired preview refuses Save',refuses(lambda:M.operate(page,{**REQ,'op':'save','preview':{**pre,'read_at':time.time()-601}}),'expired'))
 allowed=[]
 @contextlib.contextmanager
 def allow():allowed.append(True);yield
 result=M.operate(page,{**REQ,'op':'save','preview':pre},allow)
 check('explicit save is read back and verified',result['verified'] and len(posts)==1 and allowed)
 check('approved level, comment and optional Graded status persist',state['students'][0]['criteria'][0]['selected']=='3' and state['students'][0]['comment']==REQ['comment'] and state['students'][0]['status']=='2')
 check('other students and publication unchanged',state['students'][1]==base_state()['students'][1] and state['publication']=='0')
 result=M.operate(page,{**REQ,'op':'save','preview':pre},allow)
 check('retry of exact saved values verifies without another Save',result['already_matching'] and len(posts)==1)
 # ---- several criteria: one explicit level per criterion, in page order
 def two():
  st_=base_state();crit=st_['students'][0]['criteria'][0];crit['label']='Skills';c2=copy.deepcopy(crit);c2['input']='grade_101_502';c2['label']='Make';c2['selected']='1'
  st_['students'][0]['criteria'].append(c2);return st_
 M2={**REQ,'codes':['PRF','EXT+']}
 state=two()
 check('codes parse: case, commas, plus; junk and empty refused',M.parse_codes('prf, ext+')==['PRF','EXT+'] and refuses(lambda:M.parse_codes('PRF, NYM')) and refuses(lambda:M.parse_codes('')) and refuses(lambda:M.parse_codes('PRF EXT++')))
 check('wrong number of levels is refused (three levels for two criteria)',refuses(lambda:M.operate(page,{**REQ,'codes':['PRF','EXT','DEV']}),'2 criteria'))
 check('a level that does not exist on the page is refused (EXT+ is not an option here)',refuses(lambda:M.operate(page,M2),'not available'))
 for crit in state['students'][0]['criteria']:crit['options'].append({'code':'EXT+','value':'5'})
 n=len(posts);pre2=M.operate(page,M2)
 check('multi-criterion preview shows each criterion label, existing and chosen level, and sends no POST',[(c['label'],c['existing'],c['chosen']) for c in pre2['criteria']]==[('Skills','','PRF'),('Make','EMG','EXT+')] and len(posts)==n)
 r2=M.operate(page,{**M2,'op':'save','preview':pre2},allow)
 check('multi-criterion save sets each criterion to its own level and is read back',r2['verified'] and [c['selected'] for c in state['students'][0]['criteria']]==['3','5'] and len(posts)==n+1)
 check('other students unchanged by the multi-criterion save',state['students'][1]==base_state()['students'][1])
 state=two()
 for crit in state['students'][0]['criteria']:crit['options'].append({'code':'EXT+','value':'5'})
 pre3=M.operate(page,M2);state['students'][0]['criteria'][1]['selected']='2'
 check('a change to any one criterion after the preview refuses Save',refuses(lambda:M.operate(page,{**M2,'op':'save','preview':pre3}),'changed since'))
 # ---- the live layout: criterion descriptions in .learning_outcome_row, outside .assessment
 LONG='Follows and adapts a plan independently, clearly describing each change and the reason for it'
 state=two();state['layout']='outcome_rows';state['students'][0]['criteria'][0]['label']=LONG;state['students'][0]['criteria'][1]['label']='Consistently follows safety procedures.'
 for crit in state['students'][0]['criteria']:crit['options'].append({'code':'EXT+','value':'5'})
 try:M.operate(page,REQ);msg=''
 except M.PilotError as e:msg=str(e)
 check('live layout: a level-count refusal names each criterion by its description, numbered and shortened',
       '2 criteria' in msg and '1. Follows and adapts a plan independently' in msg and '\u2026' in msg and '2. Consistently follows safety procedures.' in msg and '(unnamed)' not in msg)
 pre4=M.operate(page,M2)
 check('live layout: the preview labels each criterion with its description (whitespace tidied)',[c['label'] for c in pre4['criteria']]==[LONG[:80],'Consistently follows safety procedures.'])
 r4=M.operate(page,{**M2,'op':'save','preview':pre4},allow)
 check('live layout: save sets each criterion to its own level and is read back',r4['verified'] and [c['selected'] for c in state['students'][0]['criteria']]==['3','5'])
 check('a criterion with no description anywhere is still called (unnamed)',M.criterion_name({'label':''})=='(unnamed)' and M.criterion_name({'label':'  Short  name '})=='Short name')
 state=base_state();state['students'].append(copy.deepcopy(state['students'][0]))
 check('duplicate destination names are refused',refuses(lambda:M.operate(page,REQ),'repeated'))
 state=base_state();pre=M.operate(page,REQ);n=len(posts)
 def ignore_save(r):
  if r.request.method=='POST':posts.append('ignored');return r.fulfill(status=200,body='ok')
  return route(r)
 page.unroute('**/*');page.route('**/*',ignore_save)
 check('a save that does not persist is not reported as verified',refuses(lambda:M.operate(page,{**REQ,'op':'save','preview':pre},allow),'could not be verified') and len(posts)==n+1)
 browser.close()

# Server: real approval validation, stand-in MySchool runner.
guard_app(A,HOME);A.PORT=18865;A.ALLOWED_HOSTS={'127.0.0.1:18865','localhost:18865'}
A.course_data=lambda:{'courses':[{'name':'Synthetic Band 10','grades':[10],'sections':[{'id':'S1'}],'department':''}],'quarters':[{'label':'Q2','start':'2026-11-01','end':'2027-01-01'}],'school_year':'2026-27','source':'live','note':'Synthetic'}
A.load_standards=lambda:{};A.roster_for=lambda *a:[]
rec=A.save_assignment_record({'title':'Synthetic Rhythm','instructions':'Explain a rhythm.','course':{'name':'Synthetic Band 10','label':'Synthetic Band 10','sectionIds':['S1'],'schoolYear':'2026-27'},'grade':'Grade 10','term':'Q2','standards':[],'length':'paragraph'})
aid=rec['id'];st={'student_id':'CH-1','name':'Alex Example','grade':'Grade 10','work':'I counted the rest.','notes':'','level':'Proficient','feedback':'Your counted rest is clear.','myschool_comment':REQ['comment'],'posting':{}}
bound={k:st[k] for k in ['student_id','name','work','notes','level','grade','feedback','myschool_comment']};bound.update(assignment=rec['title'],instructions=rec['instructions'],course='Synthetic Band 10',school_year='2026-27',quarter='Q2',standards=[])
st['approval']={'bound':json.dumps(bound),'at':'2026-11-01'};A.save_session(aid,[st],None)
check('bulk automated posting remains disabled',refuses(lambda:A.approved_for_posting(aid),'disabled'))
check('pilot reads current server-validated approvals only',len(A.approved_for_posting(aid,destination='myschool_pilot'))==1)
calls=[];seen_reqs=[]
def fake(req,authorize):
 calls.append(req['op']);seen_reqs.append(req)
 if req['op']=='inspect':return {'snapshot':'synthetic','target_id':'101','read_at':time.time(),'existing':{'level':'','comment':'','status':'1'},'desired':{'level':'3','comment':req['comment'],'status':'2' if req['mark_graded'] else '1'},'publication':'0'}
 with authorize():return {'verified':True,'already_matching':False,'publication':'0'}
A.MYSCHOOL_RUNNER=fake;A.start_worker()
server=ThreadingHTTPServer(('127.0.0.1',18865),A.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
def call(method,path,data=None,origin=None):
 q=urllib.request.Request('http://127.0.0.1:18865'+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json',**({'Origin':origin} if origin else {})},method=method)
 try:
  with urllib.request.urlopen(q) as r:return r.status,json.load(r)
 except urllib.error.HTTPError as e:return e.code,json.load(e)
def wait_job(j):
 for _ in range(100):
  d=call('GET','/api/jobs/'+j['id'])[1]['job']
  if d['state'] in ('completed','failed'):return d
  time.sleep(.05)
 raise AssertionError('job timeout')
body={**REQ,'type':'myschool','assignment':aid,'student_id':'CH-1'}
_,out=call('POST','/api/jobs',body);j=wait_job(out['job']);pid=j['id']
check('preview job stores approved comment and target in sidecar',j['drafts'][0]['myschool']['comment']==REQ['comment'] and calls==['inspect'])
check('a preview with no codes uses the single approved level',seen_reqs[0]['codes']==['PRF'])
_,bad=call('POST','/api/jobs',{**body,'codes':'PRF, NYM'});check('invalid per-criterion levels are refused before any job exists','Levels must be' in bad.get('error',''))
_,out2=call('POST','/api/jobs',{**body,'codes':'prf, ext+'});j2=wait_job(out2['job'])
check('explicit per-criterion levels reach the reader as an ordered list and are stored only in the sidecar',seen_reqs[-1]['codes']==['PRF','EXT+'] and j2['drafts'][0]['myschool']['codes']==['PRF','EXT+'])
calls[:]=['inspect']
_,out=call('POST','/api/jobs',{'type':'myschool','op':'save','assignment':aid,'preview_id':pid})
check('Save without explicit confirmation refused', 'Confirm' in out.get('error',''))
check('cross-origin Save refused',call('POST','/api/jobs',body,'http://evil.example')[0]==403)
_,out=call('POST','/api/jobs',{'type':'myschool','op':'save','assignment':aid,'preview_id':pid,'confirm':True});j=wait_job(out['job'])
check('explicit Save job verifies with approval guard',j['drafts'][0]['myschool']['verified'] and calls==['inspect','save'])
_,out=call('POST','/api/jobs',{'type':'myschool','op':'save','assignment':aid,'preview_id':pid,'confirm':True})
check('reusing a consumed preview is refused', 'already used' in out.get('error',''))
_,out=call('POST','/api/jobs/'+j['id']+'/resume',{})
check('Save jobs never resume automatically or on generic resume', 'not resumed' in out.get('error',''))
saved=A.load_session(aid)['session'];changed=copy.deepcopy(saved['students']);changed[0]['myschool_comment']='Changed after approval';A.save_session(aid,changed,saved['version'])
_,out=call('POST','/api/jobs',body)
check('stale approval refused at enqueue', 'current approval' in out.get('error',''))
# Revoke approval while the simulated browser is open: the final guard must stop Save.
saved=A.load_session(aid)['session'];A.save_session(aid,[st],saved['version'])
_,out=call('POST','/api/jobs',body);preview=wait_job(out['job'])
old_runner=A.MYSCHOOL_RUNNER
saved_before=[]
def revoke_before_save(req,authorize):
 saved=A.load_session(aid)['session'];rows=copy.deepcopy(saved['students']);rows[0]['work']='Changed while the browser was open';A.save_session(aid,rows,saved['version'])
 with authorize():saved_before.append(True);return {'verified':True}
A.MYSCHOOL_RUNNER=revoke_before_save
_,out=call('POST','/api/jobs',{'type':'myschool','op':'save','assignment':aid,'preview_id':preview['id'],'confirm':True});revoked=wait_job(out['job'])
check('server rechecks approval immediately before browser Save',revoked['counts']['failed']==1 and not saved_before)
A.MYSCHOOL_RUNNER=old_runner
journal=A.APP_DATA/'jobs.sqlite'
check('job journal contains no student names or approved comment',REQ['comment'].encode() not in journal.read_bytes() and REQ['target_name'].encode() not in journal.read_bytes())
# Restore original, then exercise the GUI's review/save/preview path with synthetic local data.
saved=A.load_session(aid)['session'];A.save_session(aid,[st],saved['version'])
batch_calls=[]
def fake_batch(req,current,item,jid,queue,header):
 batch_calls.append(req['mode']);header({'course':REQ['course'],'title':REQ['title'],'publication':'0'})
 for e in req['students']:
  sid=e['student_id']
  if req['mode']=='inspect':item({'student_id':sid,'read_at':time.time(),'target_name':REQ['target_name'],'criteria':[{'label':'Skills','existing':'','chosen':'PRF'}],'existing':{'comment':''},'desired':{'comment':e['comment']}})
  else:current(sid);item({'student_id':sid,'verified':True})
 return ''
A.MYSCHOOL_BATCH_RUNNER=fake_batch
with sync_playwright() as p:
 b=p.chromium.launch(**LAUNCH);pg=b.new_page()
 pg.route('**/api/models',lambda r:r.fulfill(content_type='application/json',body=json.dumps({'models':[{'id':'fake','name':'fake','engine':'Ollama'}],'default':'fake','offline':[]})))
 pg.goto('http://127.0.0.1:18865/');pg.locator('#asg-pick').select_option(aid);time.sleep(1)
 pg.get_by_role('button',name='4 Draft & review').click();pg.get_by_role('button',name='Mark reviewed',exact=True).click();time.sleep(2.2)
 pg.get_by_role('button',name='5 Export & posting').click();pg.get_by_role('button',name='Preview MySchool batch…').click()
 dlg=pg.get_by_role('dialog',name='MySchool posting')
 dlg.get_by_text('Paste the MySchool assignment',exact=False).wait_for(timeout=15000)
 dlg.get_by_label('MySchool assignment address',exact=True).fill(URL);dlg.get_by_label('MySchool assignment address',exact=True).dispatch_event('change')
 dlg.get_by_role('button',name='Read MySchool',exact=True).click();dlg.get_by_text('1 ready to save',exact=False).wait_for(timeout=15000)
 dlg.get_by_text('Full preview',exact=True).click()
 shown=dlg.inner_text()
 check('GUI preview displays exact approved comment and destination',REQ['comment'] in shown and REQ['target_name'] in shown and REQ['title'] in shown,)
 save=dlg.get_by_role('button',name='Save to MySchool',exact=True)
 check('GUI Save disabled until explicit confirmation',save.is_disabled() and batch_calls==['inspect'])
 dlg.get_by_label('I checked the assignment',exact=False).check();save.click()
 dlg.get_by_text('Verified saves: 1.',exact=False).wait_for(timeout=15000)
 check('GUI shows verified receipt after one-student Save',batch_calls==['inspect','save'])
 # ---- two criteria: one dropdown per criterion, named as MySchool names it, set at first to the student's SF level
 sent=[]
 def fake_two(req,current,item,jid,queue,header):
  batch_calls.append(req['mode']);header({'course':REQ['course'],'title':REQ['title'],'publication':'0','criteria':['Plan independently','Safety'],'scales':[['EXT','PRF','DEV','EMG'],['EXT+','EXT','PRF','DEV','EMG']]})
  for e in req['students']:
   sid=e['student_id']
   if req['mode']=='inspect':
    sent.append(list(e['codes']))
    if len(e['codes'])!=2:item({'student_id':sid,'error':'This student has 2 criteria on the MySchool page (1. Plan independently; 2. Safety) but '+str(len(e['codes']))+' level(s) were given. Give one level per criterion, in that order. Nothing was saved.'});continue
    item({'student_id':sid,'read_at':time.time(),'target_name':REQ['target_name'],'criteria':[{'label':'Plan independently','existing':'','chosen':e['codes'][0]},{'label':'Safety','existing':'','chosen':e['codes'][1]}],'existing':{'comment':''},'desired':{'comment':e['comment']}})
   else:current(sid);item({'student_id':sid,'verified':True})
  return ''
 A.MYSCHOOL_BATCH_RUNNER=fake_two
 pg.evaluate("window.postToMySchool(['CH-1'])")
 dlg.get_by_text('This assignment has 2 criteria',exact=False).wait_for(timeout=15000)
 picks=[dlg.get_by_label('MySchool level for Alex Example, criterion '+str(i),exact=True) for i in (1,2)]
 shown=dlg.inner_text()
 check('two criteria: the first read finds them and shows one dropdown each, named, instead of a typed-codes box',
  all(p.count()==1 for p in picks) and '1. Plan independently' in shown and '2. Safety' in shown and dlg.locator('input[placeholder*="One level per criterion"]').count()==0,)
 check('each dropdown starts at the student level from SF (Proficient -> PRF), and nothing is ready to save yet',[p.input_value() for p in picks]==['PRF','PRF'] and '0 ready to save' in shown and sent==[['PRF']])
 check('a dropdown offers only that criterion\'s levels from MySchool',picks[0].locator('option').all_inner_texts()==['Choose a level','EXT','PRF','DEV','EMG'] and 'EXT+' in picks[1].locator('option').all_inner_texts())
 picks[1].select_option('DEV')
 dlg.get_by_role('button',name='Read MySchool',exact=True).click();dlg.get_by_text('1 ready to save',exact=False).wait_for(timeout=15000)
 check('Read MySchool sends one level per criterion, in order',sent[-1]==['PRF','DEV'] and 'ready: '+REQ['target_name'] in dlg.inner_text() and '→ DEV' in dlg.inner_text())
 picks[0].select_option('')
 check('changing a level drops the preview; an unset level keeps the student out of the next read',not dlg.get_by_role('button',name='Save to MySchool',exact=True).is_visible())
 n_sent=len(sent);dlg.get_by_role('button',name='Read MySchool',exact=True).click();dlg.get_by_text('Choose a level for each criterion first',exact=False).wait_for(timeout=15000)
 check('a student with an unchosen level is not sent to MySchool',len(sent)==n_sent and 'Choose a level for each criterion' in dlg.inner_text())
 picks[0].select_option('EXT')
 dlg.get_by_role('button',name='Close',exact=True).click()
 pg.evaluate("window.postToMySchool(['CH-1'])")
 dlg.get_by_text('1 ready to save',exact=False).wait_for(timeout=15000)
 check('choices and criteria are remembered for this assignment: reopening reads straight away with them',sent[-1]==['EXT','DEV'] and [p.input_value() for p in picks]==['EXT','DEV'])
 dlg.get_by_label('I checked the assignment',exact=False).check();dlg.get_by_role('button',name='Save to MySchool',exact=True).click()
 dlg.get_by_text('Verified saves: 1.',exact=False).wait_for(timeout=15000)
 check('two-criterion save goes through the same confirmed save',batch_calls[-1]=='save')
 b.close()
A.QUEUE._stop=True;server.shutdown()
print(f'{sum(ok)}/{len(ok)} checks passed');sys.exit(0 if all(ok) else 1)
