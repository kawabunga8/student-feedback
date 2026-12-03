/* Step 6, Message students: a short Teams chat to each student, either "marks posted in MySchool" or "assignment is not complete".
   The exact text per student is shown, then one confirmation, then the messages go one after another and each
   is checked in Teams. No automatic retries; a message is never resent. */
(() => {
  const $ = s => document.querySelector(s);
  const el = (tag, text = '', cls = '') => { const e = document.createElement(tag); if(text) e.textContent = text; if(cls) e.className = cls; return e; };
  const panel = $('#step-messages'); if(!panel) return;
  const ws = () => window.feedbackWorkspace;
  const aid = () => $('#asg-pick')?.value || '';
  const post = async body => (await fetch('/api/jobs', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)})).json();
  const store = {get:k => { try { return localStorage.getItem(k) || ''; } catch(e) { return ''; } }, set:(k, v) => { try { localStorage.setItem(k, v); } catch(e) {} }};
  let view = store.get('msg-view') || 'incomplete';   // which students are shown: incomplete | marks | all
  const KINDS = {marks:'Marks posted in MySchool', incomplete:'Assignment is not complete'};
  const DEFAULTS = {
    marks: 'Hi {first}, your marks for {assignment} have been posted in MySchool. Please have a look, and let me know if you have any questions.',
    incomplete: 'Hi {first}, your {assignment} is not complete yet. Please finish it and turn it in, and let me know if you need help.'};
  const defaultName = sid => { const r = (typeof ROSTER !== 'undefined' ? ROSTER : []).find(x => x.id === sid); return r ? r.last + ', ' + r.first : ''; };
  const firstName = n => { n = (n || '').trim(); return n.includes(',') ? n.split(',')[1].trim() : n.split(/\s+/)[0] || ''; };
  const sentKey = (sid, kind, text) => 'msg-sent:' + aid() + ':' + sid + ':' + kind + ':' + text.length + ':' + [...text].reduce((h, ch) => (h * 31 + ch.charCodeAt(0)) | 0, 7);

  panel.append(el('p', 'Send each student a short Teams chat: either that their marks are posted in MySchool, or that the assignment is not complete. The exact text for each selected student is shown below. Sending needs your confirmation, and students are notified. Each chat’s recipient is checked just before typing, and the run stops at the first problem. Send one student first and check it in Teams.', 'hint'));
  const warn = el('p', '', 'hub-warning'); warn.hidden = true; panel.append(warn);
  const tmplBox = el('div', '', 'card'); panel.append(tmplBox);
  tmplBox.append(el('h3', 'Message wording'), el('p', 'Use {first} for the student’s first name and {assignment} for the assignment title. Edit freely; the exact text for each student is shown in the list below.', 'hint'));
  const tmpl = {};
  for(const kind of Object.keys(KINDS)) {
    const l = el('label', KINDS[kind]); const t = el('textarea'); t.rows = 3; t.value = store.get('msg-template:' + kind) || DEFAULTS[kind]; t.setAttribute('aria-label', KINDS[kind] + ' message');
    t.oninput = () => { store.set('msg-template:' + kind, t.value); invalidate(); draw(); }; l.append(t); tmplBox.append(l); tmpl[kind] = t;
  }
  const reset = el('button', 'Restore default wording'); reset.type = 'button'; reset.onclick = () => { for(const k in tmpl) { tmpl[k].value = DEFAULTS[k]; store.set('msg-template:' + k, DEFAULTS[k]); } invalidate(); draw(); }; tmplBox.append(reset);

  const listCard = el('div', '', 'card'); panel.append(listCard);
  const summary = el('p', '', 'posting-summary'); summary.setAttribute('role', 'status');
  const tools = el('div', '', 'posting-actions');
  const bStop = el('button', 'Stop'); bStop.type = 'button'; bStop.disabled = true;
  const bRead = el('button', 'Read Teams statuses'); bRead.type = 'button'; bRead.title = 'Reads each student’s status from Teams (read-only) to limit the list to this assignment’s class and show each status.';
  const showLabel = el('label', 'Show: '); const showSel = el('select'); showSel.setAttribute('aria-label', 'Which students to show');
  [['incomplete', 'Not turned in'], ['marks', 'Marks posted'], ['all', 'Everyone']].forEach(([v, t]) => { const o = el('option', t); o.value = v; showSel.append(o); }); showSel.value = view; showLabel.append(showSel);
  showSel.onchange = () => { view = showSel.value; store.set('msg-view', view); invalidate(); draw(); };
  const addLabel = el('label', 'Add a student: '); const addSel = el('select'); addSel.setAttribute('aria-label', 'Add a student who has not submitted'); addLabel.append(addSel);
  const bAdd = el('button', 'Add to “not complete”'); bAdd.type = 'button';
  bAdd.onclick = () => { if(!addSel.value) return; manualIds.add(addSel.value); view = view === 'marks' ? 'all' : view; showSel.value = view; build(); const r = rows.find(x => String(x.sid) === addSel.value); if(r) { r.kind = 'incomplete'; r.on = true; } invalidate(); draw(); };
  tools.append(bStop, bRead, showLabel, addLabel, bAdd);
  const listNote = el('p', '', 'hint'); listNote.setAttribute('role', 'status');
  const table = el('div'); const message = el('p', '', 'hint'); message.setAttribute('role', 'status');
  const confirmLabel = el('label', '', 'posting-tick'); const confirm = el('input'); confirm.type = 'checkbox'; confirmLabel.append(confirm); const confirmText = el('span'); confirmLabel.append(confirmText);
  const bSend = el('button', 'Send messages', 'primary'); bSend.type = 'button';
  listCard.append(el('h3', 'Students'), summary, listNote, tools, table, message, confirmLabel, bSend);

  let rows = [], busy = false, curJob = '', generation = 0;

  function classify(c) {
    const w = ws(), p = w.payload(c);
    if(!w.valid(c) || !p.student_id) return null;
    const ms = (w.posted.get(c) || {}).myschool, msDone = !!ms && w.tickMatches(c, 'myschool', ms.bound);
    const noWork = !c.querySelector('.work').value.trim();
    return {sid:p.student_id, name:p.name || 'Unnamed student', kind: noWork ? 'incomplete' : msDone ? 'marks' : '', msDone, noWork};
  }
  // A student counts as NOT turned in until the app has found their work (collected from Teams / ClassNotebook). Teams' own status is shown
  // for information only: "Turned in" / "Returned" are not proof, and the teacher verifies. They have no review, so they only get "not complete".
  function notSubmitted() {
    const roster = typeof ROSTER !== 'undefined' ? ROSTER : [], cards = ws() ? ws().cards() : [];
    const withWork = new Set(cards.filter(c => c.querySelector('.work')?.value.trim()).map(c => String(c.dataset.rid || '')));
    const t = typeof TEAMS !== 'undefined' ? TEAMS : null, tOk = !!(t && t.assignment_id === aid() && t.students);
    const out = {list:[], loaded:withWork.size, rosterOk:roster.length > 0, teams:tOk, counts:{}, outside:0};
    if(!out.rosterOk || !withWork.size) return out;            // nothing collected yet (or no class list): do not call everyone "not turned in"
    const status = new Map();
    if(tOk && typeof findStudent === 'function') t.students.forEach(x => { out.counts[x.status] = (out.counts[x.status] || 0) + 1; const m = findStudent(x.name); if(m && m.status === 'match' && m.s) status.set(String(m.s.id), x); });
    roster.forEach(x => {
      const id = String(x.id); if(withWork.has(id)) return;
      if(tOk && !status.has(id)) { out.outside++; return; }      // not in this Teams assignment's class: another section
      const ts = status.get(id); if(ts && ts.status === 'Excused') return;
      out.list.push({sid:x.id, name:x.last + ', ' + x.first, kind:'incomplete', msDone:false, noWork:true, teamsStatus: ts ? ts.status : ''});
    });
    return out;
  }
  let lastNot = {list:[], loaded:0, rosterOk:false, teams:false, counts:{}, outside:0};
  const manualIds = new Set();   // students the teacher added by hand after checking Teams / ClassNotebook themselves
  function manualRows() { return [...manualIds].map(id => (typeof ROSTER !== 'undefined' ? ROSTER : []).find(x => String(x.id) === id)).filter(Boolean).map(x => ({sid:x.id, name:x.last + ', ' + x.first, kind:'incomplete', msDone:false, noWork:true})); }
  const textFor = r => (r.kind ? tmpl[r.kind].value : '').replaceAll('{first}', firstName(r.name)).replaceAll('{assignment}', ($('#atitle')?.value || '').trim() || 'assignment').replace(/\s+/g, ' ').trim();
  function build() {
    const w = ws(); if(!w) return;
    const old = new Map(rows.map(r => [r.sid, r]));
    lastNot = notSubmitted(); const base = w.cards().map(classify).filter(Boolean), have = new Set(base.map(c => c.sid));
    lastNot.list.forEach(c => have.add(c.sid)); const manual = manualRows().filter(c => !have.has(c.sid)); base.forEach(c => have.add(c.sid));
    rows = base.concat(lastNot.list.filter(c => !base.some(b => b.sid === c.sid)), manual).sort((a, b) => a.name.localeCompare(b.name)).map(c => {
      const prev = old.get(c.sid);
      const r = prev || {sid:c.sid, name:c.name, kind:c.kind, on:!!c.kind, state:'', error:'', nameInput:el('input')};
      r.name = c.name; r.teamsStatus = c.teamsStatus || ''; if(!prev) { r.nameInput.value = defaultName(c.sid); r.nameInput.placeholder = 'Last, First — as the Teams roster shows it'; r.nameInput.setAttribute('aria-label', 'Teams name for ' + c.name); r.nameInput.onchange = () => { invalidate(); draw(); }; }
      else if(!r.nameInput.value) r.nameInput.value = defaultName(c.sid);
      const sent = r.kind && store.get(sentKey(r.sid, r.kind, textFor(r))); if(sent && r.state !== 'sent') { r.state = 'sent'; r.at = sent; r.on = false; }
      return r;
    });
  }
  function invalidate() { if(busy) return; confirm.checked = false; }
  // Which students are shown (and so can be selected or sent). Default: only those who haven't turned in.
  const vis = r => view === 'all' || (view === 'incomplete' ? r.kind === 'incomplete' : r.kind === 'marks');
  const chosen = () => rows.filter(r => vis(r) && r.on && r.kind && r.state !== 'sent');
  const ready = () => chosen().filter(r => r.state !== 'uncertain' && r.state !== 'working');   // "uncertain" may already have been sent: never re-send without the teacher re-choosing

  function draw() {
    table.replaceChildren();
    if(!rows.filter(vis).length) { table.append(el('p', view === 'incomplete' ? 'Nobody is listed as not turned in. Click “Read who hasn’t turned in” to check Teams, or switch Show to “Marks posted” or “Everyone”.' : 'No students here yet. Reviewed students appear after you mark them reviewed in Draft & review.', 'hint')); }
    rows.filter(vis).forEach(r => {
      const line = el('div'); line.style.cssText = 'display:grid;grid-template-columns:auto minmax(150px,1fr) 190px minmax(180px,1fr);gap:10px;align-items:center;padding:8px 0;border-top:1px solid var(--line)';
      const cb = el('input'); cb.type = 'checkbox'; cb.checked = r.on && r.state !== 'sent'; cb.disabled = busy || r.state === 'sent' || !r.kind; cb.setAttribute('aria-label', 'Message ' + r.name);
      cb.onchange = () => { r.on = cb.checked; invalidate(); draw(); };
      const sel = el('select'); sel.disabled = busy || r.state === 'sent'; sel.setAttribute('aria-label', 'Message type for ' + r.name);
      const none = el('option', '— no message —'); none.value = ''; sel.append(none);
      for(const k of Object.keys(KINDS)) { const o = el('option', KINDS[k]); o.value = k; sel.append(o); }
      sel.value = r.kind; sel.onchange = () => { r.kind = sel.value; r.on = !!r.kind; if(r.state !== 'sent') r.state = ''; r.error = ''; invalidate(); draw(); };
      r.nameInput.disabled = busy || r.state === 'sent';
      const status = r.state === 'sent' ? '✓ sent, verified in Teams' + (r.at ? ' · ' + new Date(r.at).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'}) : '')
        : r.state === 'ready' ? 'chat opens to this student — ready' : r.state === 'working' ? 'working…'
        : r.state === 'error' ? 'Blocked — ' + r.error : r.state === 'unattempted' ? 'Not attempted — ' + r.error
        : r.state === 'uncertain' ? 'Outcome uncertain — check this chat in Teams before trying again. ' + r.error
        : !r.kind ? 'Marks not posted in MySchool and work was handed in: no message by default' : '';
      const who = el('strong', r.name); const stat = el('span', status);
      if(r.kind === 'incomplete' && r.teamsStatus && !status) stat.textContent = 'Teams shows: ' + r.teamsStatus + ' — no work found by this app';
      line.append(cb, who, sel, r.nameInput);
      const wrap = el('div'); wrap.append(line);
      if(r.on && r.kind && r.state !== 'sent') { const t = el('div', textFor(r)); t.style.cssText = 'font-size:13px;color:var(--mute);margin:0 0 6px 28px'; wrap.append(t); }
      if(status || stat.textContent) { const s = el('div'); s.style.cssText = 'font-size:13px;margin:0 0 6px 28px'; s.append(stat); wrap.append(s); }
      if(r.state === 'uncertain') { const b = el('button', 'I checked this chat in Teams — allow sending again'); b.type = 'button'; b.style.cssText = 'margin:0 0 8px 28px'; b.onclick = () => { r.state = ''; r.error = ''; r.on = true; invalidate(); draw(); }; wrap.append(b); }
      table.append(wrap);
    });
    listNote.textContent = !lastNot.rosterOk ? 'The class list isn’t loaded, so students can’t be listed. Open Setup, or reload with Course Hub running.'
      : !lastNot.loaded ? 'No student work has been collected yet, so nobody can be judged “not turned in”. Collect first; until then only reviewed students are listed.'
      : 'A student counts as not turned in until the app has found their work in Teams or ClassNotebook: ' + lastNot.list.length + ' listed below.'
        + (lastNot.teams ? (lastNot.outside ? ' ' + lastNot.outside + ' on the class list but not in this Teams assignment were left out.' : '') + ' Teams’ own status is shown on each row for information only: “Turned in” or “Returned” doesn’t prove work exists, so check in Teams or ClassNotebook before sending.'
          : ' Click “Read Teams statuses” to limit this to the students in this Teams assignment and see their status.');
    const listed = new Set(rows.map(r => String(r.sid))); const roster = typeof ROSTER !== 'undefined' ? ROSTER : [];
    addSel.replaceChildren(...[['', roster.length ? 'Choose from the class list…' : 'Class list not loaded']].concat(roster.filter(x => !listed.has(String(x.id))).map(x => [String(x.id), x.last + ', ' + x.first])).map(([v, t]) => { const o = el('option', t); o.value = v; return o; }));
    bAdd.disabled = busy;
    const n = ready().length, missing = chosen().filter(r => !r.nameInput.value.trim()).length;
    summary.textContent = rows.length ? n + ' selected · ' + rows.filter(r => r.state === 'sent').length + ' sent' : '';
    confirmText.textContent = ' I checked the ' + n + ' student' + (n === 1 ? '' : 's') + ' and the exact message for each. Send ' + (n === 1 ? 'this message' : 'these ' + n + ' messages, one after another') + '; students are notified.';
    confirmLabel.hidden = !n; bSend.hidden = !n; bSend.disabled = busy || !n || !confirm.checked || missing > 0; bSend.title = missing ? 'Every selected student needs the name Teams shows.' : ''; bStop.disabled = !busy;
    const unnamed = chosen().filter(r => !r.nameInput.value.trim()).length;
    warn.hidden = !unnamed; warn.textContent = unnamed ? 'The class list isn’t loaded, so ' + unnamed + ' Teams name' + (unnamed === 1 ? ' is' : 's are') + ' empty. Usually Course Hub wasn’t running when this page loaded: start Course Hub and reload, or type each name as Teams shows it (Last, First).' : '';
  }
  confirm.onchange = draw;

  async function flush() { if(!await window.feedbackAssignment?.saveForPosting?.()) throw Error('Save the assignment and session, and resolve any conflict first.'); }
  async function follow(jobId, owner, token, onItem) {
    for(let i = 0; i < 900; i++) {
      if(token !== generation || owner !== aid()) throw Error('The assignment changed. Stopped.');
      const j = (await (await fetch('/api/jobs/' + jobId)).json()).job; if(!j) throw Error('Job not found. Check Teams.');
      const drafts = new Map((j.drafts || []).map(d => [d.key, d.teams_chat]));
      (j.items || []).forEach(it => onItem(it, drafts.get(it.key))); draw();
      if(['queued', 'running'].includes(j.state)) { message.textContent = 'Working in Chrome (Teams). Leave that window alone…'; await new Promise(r => setTimeout(r, 1500)); continue; }
      if(j.state === 'waiting_for_sign_in') throw Error('Teams needs you to sign in, in the Chrome window. Then try again.');
      return j;
    }
    throw Error('Timed out waiting for Teams. Check Teams before retrying.');
  }
  const payloadFor = list => list.map(r => ({student_id:r.sid, target_name:r.nameInput.value.trim(), kind:r.kind, message:textFor(r)}));

  async function send() {
    if(busy || !confirm.checked) return; const owner = aid(), token = ++generation; busy = true; const todo = ready(); todo.forEach(r => { r.state = 'working'; }); draw();
    const done = []; let problem = ''; let started = false;
    try {
      await flush();
      const d = await post({type:'teams_chat', op:'send', assignment:owner, confirm:true, students:payloadFor(todo)}); if(d.error) throw Error(d.error);
      curJob = d.job.id; started = true;
      await follow(d.job.id, owner, token, (it, res) => { const r = todo.find(x => x.sid === it.key); if(!r || r.state === 'sent') return;
        if(it.state === 'done' && res && res.verified) { r.state = 'sent'; r.at = new Date().toISOString(); r.on = false; store.set(sentKey(r.sid, r.kind, textFor(r)), r.at); done.push(r.name); }
        else if(it.state === 'failed') { r.error = it.error || 'No verified result.'; r.state = /^Not attempted/.test(r.error) ? 'unattempted' : /Nothing was sent/.test(r.error) ? 'error' : 'uncertain'; if(!problem && !/^Not attempted/.test(r.error)) problem = r.name + ': ' + r.error; } });
      message.textContent = 'Verified sent: ' + done.length + '. ' + (problem ? 'Stopped — ' + problem + ' ' : '') + 'No automatic retries.';
    } catch(e) {
      // Refused before any job started: nothing reached Teams, so do not call it "uncertain".
      if(!started) { message.textContent = e.message.replace(/^ValueError:\s*/, '') + ' Nothing was sent.'; todo.forEach(r => { if(r.state === 'working') { r.state = ''; r.error = ''; } }); }
      else { message.textContent = e.message; todo.forEach(r => { if(r.state === 'working') { r.state = 'uncertain'; r.error = e.message; } }); }
    }
    finally { busy = false; confirm.checked = false; draw(); }
  }
  bSend.onclick = send;
  bRead.onclick = async () => {
    const btn = $('#teams-status-read'); if(!btn) { message.textContent = 'Open Collect once so the Teams status reader is available, then try again.'; return; }
    const before = typeof TEAMS !== 'undefined' ? TEAMS : null; bRead.disabled = true; message.textContent = 'Reading Teams (a Chrome window opens; leave it alone)…'; btn.click();
    for(let i = 0; i < 200; i++) {
      await new Promise(r => setTimeout(r, 1500));
      const t = typeof TEAMS !== 'undefined' ? TEAMS : null;
      if(t && t !== before) { build(); draw(); message.textContent = 'Teams statuses read.'; bRead.disabled = false; return; }
      const m = $('.teams-status-msg')?.textContent || ''; if(/Couldn.t read|Waiting for you|no saved Teams|lost track|gave no statuses|first/i.test(m)) { message.textContent = m; break; }
    }
    bRead.disabled = false;
  };
  bStop.onclick = async () => { if(curJob) { try { await fetch('/api/jobs/' + curJob + '/cancel', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'}); } catch(e) {} } message.textContent = 'Stopping after the current student…'; };
  $('#asg-pick')?.addEventListener('change', () => { generation++; busy = false; rows = []; build(); draw(); });
  // Rebuild from the current reviewed students each time the step is opened.
  new MutationObserver(() => { if(!panel.hidden && !busy) { build(); draw(); } }).observe(panel, {attributes:true, attributeFilter:['hidden']});
  build(); draw();
})();
