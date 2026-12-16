/* Save to MySchool: one student or the whole class, on one engine (myschool_batch.py).
   Only the assignment's MySchool address is needed (remembered). MySchool is read in ONE Chrome session: the assignment's own
   title and course, the students on it (matched automatically by name), and each student's existing levels and comment. Saving
   needs your one confirmation, re-checks each student's approval at the moment of writing, never retries a Save, verifies by
   reopening MySchool, and stops at the first problem. Publishing is never changed. */
(() => {
  const $ = s => document.querySelector(s), el = (tag, text='') => { const e = document.createElement(tag); e.textContent = text; return e; };
  const aid = () => $('#asg-pick')?.value || '';
  const post = async b => (await fetch('/api/jobs', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(b)})).json();
  const pause = () => new Promise(r => setTimeout(r, 1200));
  const keepGet = k => { try { return localStorage.getItem(k) || ''; } catch(e) { return ''; } };
  const keepSet = (k, v) => { try { localStorage.setItem(k, v); } catch(e) {} };
  const dlg = el('dialog'); dlg.className = 'teams-dialog'; dlg.setAttribute('aria-label', 'MySchool posting');
  const title = el('h3'); dlg.append(title);
  const urlLabel = el('label', 'MySchool assignment address'); urlLabel.style.display = 'block';
  const url = el('input'); url.setAttribute('aria-label', 'MySchool assignment address');
  url.placeholder = 'https://rcs.myschoolmanagement.com/content/assignment/assignment_edit.php?exercise_id=…'; urlLabel.append(url); dlg.append(urlLabel);
  const gradedLabel = el('label'); gradedLabel.style.display = 'block';
  const graded = el('input'); graded.type = 'checkbox'; graded.checked = true; gradedLabel.append(graded, document.createTextNode(' Set each student’s status to Graded (MySchool does this itself whenever a level is chosen; untick only if a save is refused for another reason)')); dlg.append(gradedLabel);
  const where = el('p'); where.style.fontWeight = '600'; dlg.append(where);              // "From MySchool: course → title (published/unpublished)"
  const message = el('p'); message.setAttribute('role', 'status'); dlg.append(message);
  const excluded = el('p'); excluded.className = 'posting-exclusions'; dlg.append(excluded);
  const table = el('div'); table.className = 'myschool-bulk-rows'; dlg.append(table);
  const confirm = el('input'); confirm.type = 'checkbox'; const confirmText = el('span'); const confirmLabel = el('label'); confirmLabel.append(confirm, confirmText);
  const save = el('button', 'Save to MySchool'); save.type = 'button'; save.disabled = true;
  const stop = el('button', 'Stop'); stop.type = 'button'; stop.disabled = true;
  const again = el('button', 'Read MySchool'); again.type = 'button';
  const close = el('button', 'Close'); close.type = 'button'; close.onclick = () => dlg.close();
  dlg.append(confirmLabel, save, stop, again, close); document.body.append(dlg);
  dlg.addEventListener('cancel', e => { if(busy) e.preventDefault(); });
  let rows = [], generation = 0, busy = false, previewJob = '', curJob = '', header = null;
  const ws = () => window.feedbackWorkspace;
  // The address is remembered per assignment (its id), never by title: several courses share titles (the weekly EarMaster
  // reflections in Band 10, 11 and 12), and an address borrowed from another course points at the wrong MySchool assignment.
  const urlKey = () => 'myschool-address:' + (aid() || 'none');
  const remembered = () => aid() ? keepGet(urlKey()) : '';
  const cardOf = id => ws()?.cards().find(c => ws().payload(c).student_id === id);
  const current = id => { const c = cardOf(id); return !!c && ws().valid(c); };
  const recordedSave = id => { const w = ws(), c = cardOf(id), t = c && (w.posted.get(c) || {}).myschool; return !!t && w.tickMatches(c, 'myschool', t.bound); };
  const alreadySaved = id => recordedSave(id) && !ws().mySchoolLost?.(cardOf(id));     // a save MySchool no longer holds is offered again
  // After any MySchool read: every student with a save recorded here is checked against what MySchool holds now. A mark can be
  // cleared in MySchool after SF verified it (by hand, or by a change to the assignment), and the record alone would hide that.
  const LEVEL = {Emerging:'EMG', Developing:'DEV', Proficient:'PRF', Extending:'EXT'};
  const codeOf = l => { const m = /^(Emerging|Developing|Proficient|Extending)(\+?)$/.exec(l || ''); return m ? LEVEL[m[1]] + m[2] : ''; };
  const normName = n => (String(n || '').toLowerCase().match(/[a-z0-9]+/g) || []).sort().join(' ');
  const flat = t => String(t || '').replace(/\s+/g, ' ').trim();
  // Several criteria: one level dropdown per criterion, named as MySchool names it and set at first to the student's level in SF.
  // The assignment's criteria (names and allowed levels) and each student's choices are remembered per assignment, so the next
  // time the dropdowns are ready before MySchool is read. Choices are kept only while the criteria are the same, in the same order.
  const ALL_CODES = ['EXT+', 'EXT', 'PRF+', 'PRF', 'DEV+', 'DEV', 'EMG+', 'EMG'];
  const critKey = () => 'myschool-criteria:' + (aid() || 'none');
  const pickKey = id => 'myschool-levels:' + (aid() || 'none') + ':' + id;
  const readJSON = k => { try { return JSON.parse(keepGet(k) || 'null'); } catch(e) { return null; } };
  let crit = null;                                    // {labels:[...], scales:[[codes]...]} when the assignment has 2+ criteria
  const sameLabels = (a, b) => JSON.stringify(a || []) === JSON.stringify(b || []);
  function setCriteria(h) {                           // from a MySchool read; returns true when the criteria changed
    const labels = (h && h.criteria) || [], scales = (h && h.scales) || [];
    const next = labels.length > 1 ? {labels, scales:labels.map((_, i) => (scales[i] && scales[i].length ? scales[i] : ALL_CODES))} : null;
    const changed = !sameLabels(crit && crit.labels, next && next.labels);
    crit = next; keepSet(critKey(), next ? JSON.stringify(next) : '');
    return changed;
  }
  function buildPicks(r) {
    r.picks = [];
    if(!crit) return;
    const saved = readJSON(pickKey(r.id)), keep = saved && sameLabels(saved.labels, crit.labels) ? saved.codes : null;
    crit.labels.forEach((label, i) => {
      const sel = el('select'); sel.setAttribute('aria-label', 'MySchool level for ' + r.name + ', criterion ' + (i + 1));
      sel.append(new Option('Choose a level', ''), ...crit.scales[i].map(c => new Option(c, c)));
      const want = keep ? keep[i] : codeOf(r.level);
      sel.value = crit.scales[i].includes(want) ? want : '';
      sel.onchange = () => {
        keepSet(pickKey(r.id), JSON.stringify({labels:crit.labels, codes:r.picks.map(p => p.value)}));
        if(r.state !== 'saved') { r.state = ''; r.error = ''; r.preview = null; confirm.checked = false; draw(); }
      };
      r.picks.push(sel);
    });
  }
  const picked = r => r.picks.length > 0 && r.picks.every(p => p.value);
  const countError = e => /criteria on the MySchool page/i.test(e || '');
  function checkRecordedSaves(h) {
    const w = ws(); if(!w || !h || !Array.isArray(h.current)) return [];
    const now = new Map(); h.current.forEach(s => { const k = s.key || normName(s.name); now.set(k, now.has(k) ? null : s); });   // a repeated name can't be judged
    const lost = [];
    w.cards().forEach(c => {
      const p = w.payload(c); if(!p.student_id) return;
      if(!recordedSave(p.student_id)) { w.setMySchoolLost?.(p.student_id, ''); return; }
      const s = now.get(normName(p.name)); if(!s) return;                     // not found under this name: nothing to judge
      const codes = (s.codes || []).filter(Boolean), want = codeOf(p.level);
      const levelGone = !codes.length || (s.codes.length === 1 && want && codes[0] !== want);
      const commentGone = flat(s.comment) !== flat(p.myschool_comment);
      if(!levelGone && !commentGone) { w.setMySchoolLost?.(p.student_id, ''); return; }
      const what = 'MySchool shows ' + (codes.length ? codes.join(', ') : 'ungraded') + (commentGone ? (flat(s.comment) ? ', a different comment' : ', no comment') : '');
      w.setMySchoolLost?.(p.student_id, what); lost.push(p.name + ' (' + what + ')');
    });
    return lost;
  }
  window.checkMySchoolSaves = checkRecordedSaves;
  const ready = () => rows.filter(r => r.state === 'ready');
  function draw() {
    table.replaceChildren();
    rows.forEach(r => {
      const line = el('div'); line.style.margin = '8px 0';
      r.picks.forEach(p => { p.disabled = busy || r.state === 'saved'; });
      const status = r.state === 'saved' ? '✓ saved and verified in MySchool' : r.state === 'ready' ? 'ready: ' + r.preview.target_name + ' · ' + (r.preview.criteria || []).map(c => (c.existing || 'ungraded') + ' → ' + c.chosen).join(', ')
        : r.state === 'working' ? 'working…' : r.state === 'unattempted' ? 'Not attempted — ' + r.error : r.state === 'uncertain' ? 'Outcome uncertain — check MySchool before trying again. ' + r.error
        : r.state === 'error' ? (r.picks.length && countError(r.error) ? 'Choose a level for each criterion below, then click Read MySchool.' : 'Preview blocked — ' + r.error)
        : r.state === 'nolevel' ? (r.picks.length ? 'Choose a level for each criterion below, then click Read MySchool. Nothing will be saved until then.' : 'Needs a level — left out, nothing will be saved. Choose one in Draft & review, then open this again.')
        : r.picks.length ? 'Check the level for each criterion, then click Read MySchool.' : 'waiting';
      line.append(el('strong', r.name + ' — ' + (r.level || 'no level')), el('br'));
      if(r.picks.length) {
        const box = el('div'); box.className = 'myschool-criteria';
        r.picks.forEach((sel, i) => { const one = el('label'); one.className = 'myschool-criterion'; one.append(el('span', (i + 1) + '. ' + (crit.labels[i] || '(unnamed)')), sel); box.append(one); });
        line.append(box);
      }
      line.append(el('span', status));
      if(r.state === 'ready' && r.preview) {        // the whole change, as the one-student pilot always showed it
        const p = r.preview, det = el('details'); det.append(el('summary', 'Full preview'));
        (p.criteria || []).forEach((c, i) => det.append(el('div', (i + 1) + '. ' + (c.label || '(no label found)') + ': ' + (c.existing || 'ungraded') + ' → ' + c.chosen)));
        det.append(el('div', 'Comment — existing: ' + ((p.existing && p.existing.comment) || '(empty)')), el('div', 'Comment — will save: ' + (p.desired && p.desired.comment)),
          el('div', graded.checked ? 'Status will be set to Graded.' : 'Status will be preserved.'));
        line.append(det);
      }
      table.append(line);
    });
    const n = ready().length;
    confirmText.textContent = ' I checked the assignment, course and ' + (n === 1 ? 'this student' : 'these ' + n + ' students') + ' (levels and exact comments). Save ' + (n === 1 ? 'it' : 'them') + ' to MySchool' + (n > 1 ? ', one after another' : '') + '.';
    confirmLabel.hidden = !n; save.hidden = !n; save.disabled = busy || !n || !confirm.checked; stop.disabled = !busy; again.disabled = busy || !url.value.trim();
    gradedLabel.querySelector('input').disabled = busy; url.disabled = busy;
    where.textContent = header ? 'From MySchool: ' + header.course + ' → ' + header.title + (header.publication && header.publication !== '0' ? ' (published: saved results may be visible to students immediately; publication is not changed)' : ' (unpublished; it will stay unpublished)') + '. Check this is the right assignment.' : '';
  }
  confirm.onchange = draw;
  url.addEventListener('change', () => { if(url.value.trim()) keepSet(urlKey(), url.value.trim()); header = null; previewJob = ''; confirm.checked = false; rows.forEach(r => { if(r.state !== 'saved') { r.state = ''; r.preview = null; } }); draw(); });
  graded.addEventListener('change', () => { if(!busy) { rows.forEach(r => { if(r.state !== 'saved') { r.state = ''; r.preview = null; } }); confirm.checked = false; previewJob = ''; draw(); } });
  async function flush() { if(!await window.feedbackAssignment?.saveForPosting?.()) throw Error('Save the assignment and session, and resolve any conflict first.'); }
  async function follow(jobId, owner, token, onItem) {
    for(let i = 0; i < 900; i++) {
      if(token !== generation || owner !== aid()) throw Error('The assignment changed. Stopped.');
      const j = (await (await fetch('/api/jobs/' + jobId)).json()).job; if(!j) throw Error('Job not found. Check MySchool.');
      const drafts = new Map((j.drafts || []).map(d => [d.key, d.myschool_batch]));
      (j.items || []).forEach(it => onItem(it, drafts.get(it.key)));
      draw();
      if(['queued', 'running'].includes(j.state)) { message.textContent = 'Working in MySchool… Chrome is open for this one session; sign in there if asked.'; await pause(); continue; }
      if(j.state === 'waiting_for_sign_in') throw Error('MySchool needs you to sign in, in the Chrome window. Then try again.');
      return j;
    }
    throw Error('Timed out waiting for MySchool. Check MySchool before retrying.');
  }
  async function readMySchool() {
    if(busy) return; const owner = aid(), token = ++generation; busy = true; confirm.checked = false; previewJob = ''; header = null;
    // A student with no level (none chosen in the app, none typed here) is left out: the app refuses the whole preview otherwise.
    const hasLevel = r => r.picks.length ? picked(r) : !!r.level;
    rows.forEach(r => { if(r.state !== 'saved') { r.state = hasLevel(r) ? 'working' : 'nolevel'; r.error = ''; r.preview = null; } }); draw();
    try {
      await flush();
      const asked = rows.filter(r => r.state === 'working');
      if(!asked.length) { if(rows.some(r => r.state === 'nolevel')) message.textContent = rows.some(r => r.picks.length) ? 'Choose a level for each criterion first. Nothing was changed in MySchool.' : 'No student here has a level yet. Choose levels in Draft & review first. Nothing was changed in MySchool.'; return; }
      asked.forEach(r => { r.bound = JSON.stringify(ws().payload(cardOf(r.id))); });
      const d = await post({type:'myschool_batch', op:'inspect', assignment:owner, url:url.value.trim(), mark_graded:graded.checked,
        students: asked.map(r => ({student_id:r.id, ...(r.picks.length ? {levels:r.picks.map(p => p.value).join(', ')} : {})}))});
      if(d.error) throw Error(d.error); curJob = d.job.id;
      await follow(d.job.id, owner, token, (it, res) => {
        if(it.key === '@assignment') { if(it.state === 'done' && res) header = res; return; }
        const r = rows.find(x => x.id === it.key); if(!r || r.state === 'saved') return;
        if(it.state === 'done' && res) { r.state = 'ready'; r.preview = res; }
        else if(it.state === 'failed') { r.state = 'error'; r.error = it.error || 'MySchool did not return a result.'; }
      });
      previewJob = curJob; keepSet(urlKey(), url.value.trim());
      // MySchool's criteria decide the dropdowns. New or different criteria: rebuild them (set to each student's SF level) and
      // drop any preview made for other criteria, so the teacher checks the levels and reads again.
      let criteriaNote = '';
      if(header && setCriteria(header)) {
        rows.forEach(r => { if(r.state === 'saved') return; buildPicks(r);
          if(r.state === 'ready') { r.state = 'error'; r.preview = null; r.error = 'criteria on the MySchool page changed'; } });
        criteriaNote = crit ? ' This assignment has ' + crit.labels.length + ' criteria in MySchool: each is set to the student’s level from SF. Check them, then click Read MySchool again.'
          : ' The criteria in MySchool changed since last time: click Read MySchool again.';
      }
      const left = rows.filter(r => r.state === 'nolevel');
      const bad = rows.filter(r => r.state === 'error').length;
      const lost = checkRecordedSaves(header);
      message.textContent = ready().length + ' ready to save' + (bad ? ' · ' + bad + ' need attention (⚠, not saved)' : '') + (left.length ? ' · ' + left.length + ' left out with no level' : '') + '. Nothing was changed in MySchool.' + criteriaNote +
        (lost.length ? ' ⚠ Recorded as saved here, but no longer in MySchool: ' + lost.join('; ') + '. Their marks were changed or cleared in MySchool after SF verified them. ' + (lost.length === 1 ? 'It is' : 'They are') + ' offered again the next time you open Save to MySchool.' : '');
    } catch(e) { message.textContent = e.message; rows.forEach(r => { if(r.state === 'working') { r.state = 'error'; r.error = e.message; } }); }
    finally { busy = false; draw(); }
  }
  // Read-only: what MySchool holds now, compared with the saves recorded here. Lost saves can then be saved again from here.
  async function checkOnly(owner) {
    const token = ++generation; busy = true; header = null; message.textContent = 'No new student to save. Checking that the saves recorded here are still in MySchool…'; draw();
    try {
      const d = await post({type:'myschool_batch', op:'read', assignment:owner, url:url.value.trim()});
      if(d.error) throw Error(d.error); curJob = d.job.id;
      await follow(d.job.id, owner, token, (it, res) => { if(it.key === '@assignment' && it.state === 'done' && res) header = res; });
      if(!header) throw Error('MySchool could not be read. Nothing was changed.');
      keepSet(urlKey(), url.value.trim());
      const lost = checkRecordedSaves(header);
      busy = false; draw();
      if(!lost.length) { message.textContent = 'No new student to save. Every save recorded here is still in MySchool. Nothing was changed.'; return; }
      message.textContent = '⚠ Recorded as saved here, but no longer in MySchool: ' + lost.join('; ') + '. Their marks were changed or cleared in MySchool after SF verified them. Nothing was changed.';
      const ids = ws().cards().filter(c => ws().mySchoolLost?.(c)).map(c => ws().payload(c).student_id);
      const redo = el('button', 'Preview saving ' + (ids.length === 1 ? 'it' : 'them') + ' again'); redo.type = 'button';
      redo.onclick = () => { redo.remove(); postToMySchool(ids); };
      message.append(document.createTextNode(' '), redo);
    } catch(e) { message.textContent = e.message; }
    finally { busy = false; draw(); }
  }
  async function saveAll() {
    if(busy || !confirm.checked || !previewJob) return; const owner = aid(), token = ++generation; busy = true; const todo = ready();
    todo.forEach(r => { r.state = 'working'; }); draw();
    const done = []; let problem = '';
    try {
      await flush();
      if(todo.some(r => !current(r.id) || JSON.stringify(ws().payload(cardOf(r.id))) !== r.bound)) throw Error('A student is no longer reviewed. Read MySchool again.');
      const d = await post({type:'myschool_batch', op:'save', assignment:owner, url:url.value.trim(), preview_id:previewJob, confirm:true, students: todo.map(r => ({student_id:r.id}))});
      if(d.error) throw Error(d.error); curJob = d.job.id;
      await follow(d.job.id, owner, token, (it, res) => {
        const r = todo.find(x => x.id === it.key); if(!r || r.state === 'saved') return;
        if(it.state === 'done' && res && res.verified) { r.state = 'saved'; done.push(r.name); ws()?.markPosted?.(r.id, 'myschool', r.bound); }
        else if(it.state === 'failed') { r.error = it.error || 'No verified result.'; r.state = /^Not attempted/.test(r.error) ? 'unattempted' : 'uncertain'; if(!problem && !/Not attempted/.test(r.error)) problem = r.name + ': ' + r.error; }
      });
    } catch(e) { problem = problem || e.message; todo.forEach(r => { if(r.state === 'working') { r.state = 'uncertain'; r.error = e.message; } }); }
    finally { todo.forEach(r => { if(r.state === 'working') { r.state = 'uncertain'; r.error = 'The job ended without a verified result.'; } }); busy = false; confirm.checked = false; previewJob = ''; draw(); }
    const uncertain = todo.filter(r => r.state === 'uncertain').map(r => r.name), unattempted = todo.filter(r => r.state === 'unattempted').map(r => r.name);
    message.textContent = 'Verified saves: ' + done.length + '. ' + (problem ? 'Stopped — ' + problem + ' ' : '') +
      (uncertain.length ? 'Outcome uncertain: ' + uncertain.join(', ') + '. Check the saved levels and comment in MySchool before making a new preview. ' : '') +
      (unattempted.length ? 'Not attempted: ' + unattempted.join(', ') + '. These need a fresh preview before saving. ' : '') +
      (!uncertain.length && !unattempted.length ? 'All selected saves were verified.' : 'No automatic retries.');
    draw();
  }
  again.onclick = readMySchool; save.onclick = saveAll;
  stop.onclick = async () => { if(curJob) { try { await fetch('/api/jobs/' + curJob + '/cancel', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'}); } catch(e) {} } message.textContent = 'Stopping after the current student…'; };
  // ids: the students to save (one or several); null = every reviewed student not already saved. Reads MySchool by itself when the address is known.
  async function postToMySchool(ids) {
    const owner = aid(); generation++; busy = false; rows = []; previewJob = ''; header = null; crit = null; draw();
    excluded.textContent = ''; dlg.showModal(); title.textContent = 'Save to MySchool'; message.textContent = 'Loading reviewed students…';
    url.value = remembered();                 // this assignment's own address (or empty): never the last one typed for another
    if(!owner) { message.textContent = 'Open a saved assignment first.'; return; }
    try {
      await flush(); const d = await (await fetch('/api/myschool/approved?assignment=' + encodeURIComponent(owner))).json(); if(d.error) throw Error(d.error);
      const list = (d.students || []).filter(s => ids ? ids.includes(s.student_id) : !alreadySaved(s.student_id));
      const eligible = new Set((d.students || []).map(s => s.student_id));
      const omitted = ws().cards().map(c => ws().payload(c)).filter(p => !ids || ids.includes(p.student_id)).filter(p => !eligible.has(p.student_id) || (!ids && alreadySaved(p.student_id))).map(p => p.name + ': ' + (!eligible.has(p.student_id) ? 'not eligible — check student match, saved review, level and comment' : 'a current MySchool save is already recorded'));
      excluded.textContent = omitted.length ? 'Excluded from this preview: ' + omitted.join('; ') + '.' : 'All eligible students in this selection are included.';
      const known = readJSON(critKey());
      crit = known && Array.isArray(known.labels) && known.labels.length > 1 && Array.isArray(known.scales) ? known : null;
      rows = list.map(s => { const r = {id:s.student_id, name:s.name, level:s.level, picks:[], state:'', error:'', preview:null, bound:''}; buildPicks(r); return r; });
      title.textContent = rows.length === 1 ? 'Save to MySchool — ' + rows[0].name : 'Save to MySchool — ' + rows.length + ' students';
      if(!rows.length) {
        if(!url.value.trim()) { message.textContent = 'No reviewed student to save. Review and save first.'; draw(); return; }
        return checkOnly(owner);           // nothing new to save: still check that the saves recorded here are in MySchool
      }
      draw();
      if(url.value.trim()) readMySchool(); else message.textContent = 'Paste the MySchool assignment’s Assessment address, then click Read MySchool. It is remembered for this assignment.';
    } catch(e) { message.textContent = e.message; }
  }
  window.postToMySchool = postToMySchool; window.postToAllMySchool = () => postToMySchool(null); window.postOneMySchool = () => postToMySchool(null);
  $('#asg-pick')?.addEventListener('change', () => { generation++; busy = false; rows = []; header = null; draw(); message.textContent = 'Assignment changed. Reopen this dialog.'; });
  draw();
})();
