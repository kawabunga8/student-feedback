/* Loading an Assessment folder is refused when another assignment is open (its autosave would take the cards).
   Runs the real "Load from Assessment folder" handler from app.py with stand-ins. No app or browser. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../app.py'),'utf8');
const handler=src.slice(src.indexOf('$("#assess").onchange = async e => {'),src.indexOf('function csvCell('));
assert.ok(handler.length>100,'handler not found');
async function run(own,folder){
 const errs=[],fetched=[];
 const el={value:'',textContent:''},c=vm.createContext({
  window:{feedbackAssignment:own===undefined?undefined:{sessionFolder:()=>own}},
  $:()=>el, showErr:m=>errs.push(m), fetch:async(u,o)=>{fetched.push(JSON.parse(o.body).path);return {json:async()=>({error:'stand-in stops here'})};}});
 vm.runInContext(handler,c);
 await el.onchange({target:{value:folder}});
 return {errs,fetched};
}
(async()=>{
 let r=await run(null,'2026-27/Q1/ICT 9/Task 3');
 assert.deepEqual(r.fetched,['2026-27/Q1/ICT 9/Task 3']);                      // no assignment open: loads
 r=await run('2026-27/Q1/ICT 9/Task 3','2026-27/Q1/ICT 9/task 3');
 assert.equal(r.fetched.length,1);                                              // the open assignment's own folder: loads
 r=await run('2026-27/Q1/ICT 9/Task 2','2026-27/Q1/ICT 9/Task 3');
 assert.equal(r.fetched.length,0); assert.match(r.errs[0],/Not loaded.*Task 3.*Task 2/);   // another assignment's folder: refused, nothing read
 r=await run('','2026-27/Q1/ICT 9/Task 3');
 assert.equal(r.fetched.length,0); assert.match(r.errs[0],/still opening/);     // session not open yet: refused
 r=await run(undefined,'2026-27/Q1/ICT 9/Task 3');
 assert.equal(r.fetched.length,1);                                              // assignment bar not loaded at all: unchanged behaviour
 console.log('PASS 5 folder-load cases: none open, own folder, other assignment, still opening, no assignment bar');
})().catch(e=>{console.error(e);process.exitCode=1});
