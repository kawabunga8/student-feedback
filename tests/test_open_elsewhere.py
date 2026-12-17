"""The same assignment open in two SF pages: both warn, and posting is paused until one is closed. Synthetic, temporary HOME."""
import json, os, sys, tempfile, threading, time
from _common import APPDIR, LAUNCH, guard, guard_app
home=tempfile.mkdtemp();os.environ['HOME']=home;guard(home);sys.path.insert(0,APPDIR)
import app as A
from playwright.sync_api import sync_playwright
from http.server import ThreadingHTTPServer
checks=[]
def check(label,v,extra=''):
 checks.append(bool(v));print(('PASS ' if v else 'FAIL ')+label+(('  | '+str(extra)[:200]) if extra and not v else ''),flush=True)
def refuses(fn,part=''):
 try:fn();return False
 except ValueError as e:return not part or part in str(e)
P=A.presence
check('one page alone: nobody else',P('tabAAAAAAAA','asg-1',now=100)==0)
check('a second page on the same assignment sees the first, and the first sees it',P('tabBBBBBBBB','asg-1',now=101)==1 and P('tabAAAAAAAA','asg-1',now=102)==1)
check('a page on another assignment doesn\'t count',P('tabCCCCCCCC','asg-2',now=103)==0 and P('tabAAAAAAAA','asg-1',now=104)==1)
check('switching assignment moves the page',P('tabBBBBBBBB','asg-2',now=105)==1 and P('tabAAAAAAAA','asg-1',now=106)==0)
P('tabBBBBBBBB','asg-1',now=107)
check('a closed page is gone at once',P('tabBBBBBBBB','',leaving=True,now=108)==0 and P('tabAAAAAAAA','asg-1',now=109)==0)
P('tabBBBBBBBB','asg-1',now=110)
check('a page not heard from for 30 s is gone',P('tabAAAAAAAA','asg-1',now=111)==1 and P('tabAAAAAAAA','asg-1',now=145)==0)
check('bad tab ids are refused',refuses(lambda:P('../x','asg-1')) and refuses(lambda:P('short','asg-1')))
A.PRESENCE.clear()

guard_app(A,home);A.course_data=lambda:{'courses':[{'name':'Synthetic Class','grades':[10],'department':''}],'quarters':[{'label':'Q2','start':'2026-11-01','end':'2027-01-01'}],'school_year':'2026-27'}
A.load_standards=lambda:{}
r=A.save_assignment_record({'title':'Synthetic task','instructions':'Do it.','design':{'teamsClass':'Synthetic Class','submission':{'type':'teams'}}})
r2=A.save_assignment_record({'title':'Other task','instructions':'Do that.','design':{'teamsClass':'Synthetic Class','submission':{'type':'teams'}}})
A.PORT=18873;A.ALLOWED_HOSTS={'127.0.0.1:18873','localhost:18873'}
http=ThreadingHTTPServer(('127.0.0.1',18873),A.Handler);threading.Thread(target=http.serve_forever,daemon=True).start()
URL='http://127.0.0.1:18873/'
warn="document.querySelector('.open-elsewhere')"
with sync_playwright() as p:
 b=p.chromium.launch(**LAUNCH);errs=[]
 def page(ctx):
  pg=ctx.new_page();pg.on('pageerror',lambda e:errs.append(str(e)))
  pg.route('**/api/models',lambda q:q.fulfill(content_type='application/json',body=json.dumps({'models':[{'id':'fake','name':'fake','engine':'Ollama'}],'default':'fake','offline':[]})))
  pg.goto(URL);pg.wait_for_timeout(800);return pg
 c1=b.new_context();one=page(c1);one.locator('#asg-pick').select_option(r['id']);one.wait_for_timeout(2500)
 check('one page: no warning',one.evaluate(warn+'.hidden'))
 c2=b.new_context();two=page(c2);two.locator('#asg-pick').select_option(r['id'])        # a second browser (separate context)
 two.wait_for_function(warn+'.hidden===false',timeout=5000)
 check('the second page warns as soon as it opens the same assignment','also open in another Student Feedback' in two.locator('.open-elsewhere').inner_text())
 one.wait_for_function(warn+'.hidden===false',timeout=12000)
 check('the first page warns too within its next check',not one.evaluate(warn+'.hidden'))
 msg=two.evaluate("window.feedbackAssignment.saveForPosting().then(()=> 'allowed', e => e.message)")
 check('posting is paused: the save-before-posting step refuses with the reason','Nothing was posted' in msg,msg)
 two.locator('#asg-pick').select_option(r2['id'])
 two.wait_for_function(warn+'.hidden===true',timeout=5000)
 check('switching to another assignment clears the warning on that page',True)
 one.wait_for_function(warn+'.hidden===true',timeout=12000)
 check('and the first page clears within its next check',True)
 two.locator('#asg-pick').select_option(r['id']);one.wait_for_function(warn+'.hidden===false',timeout=12000)
 two.close();c2.close()
 one.wait_for_function(warn+'.hidden===true',timeout=12000)
 check('closing the other page clears the warning',True)
 msg=one.evaluate("window.feedbackAssignment.saveForPosting().then(v => 'allowed:'+v, e => e.message)")
 check('and posting is allowed again (no refusal from this check)',msg.startswith('allowed'),msg)
 check('no page errors',not errs,errs)
 b.close()
http.shutdown()
print(f'{sum(checks)}/{len(checks)} checks passed');sys.exit(0 if all(checks) else 1)
