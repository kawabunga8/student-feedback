/* Local workflow shell. Reviewed snapshots are exports, not posting authorization. */
(() => {
  const main = document.querySelector('main');
  const make = (tag, cls, text) => { const e = document.createElement(tag); e.className = cls; if(text) e.textContent = text; return e; };
  const header = make('header', 'workspace-header');
  header.innerHTML = '<div><span class="eyebrow">TEACHER WORKSPACE</span><h1>Student Feedback</h1><p>From student work to feedback you have reviewed.</p></div><span class="local-badge">● Local processing</span>';
  main.querySelector('h1').remove(); main.querySelector('.sub').remove();
  main.prepend(header);
  const nav = make('nav', 'steps'); nav.setAttribute('aria-label', 'Assessment workflow'); header.after(nav);
  const STEPS = [['design','Design assignment'], ['setup','Setup'], ['collect','Collect'], ['review','Draft & review'], ['delivery','Export & posting'], ['messages','Message students']];
  const panels = STEPS.map(([key, label], i) => {
    const section = make('section', 'workflow-panel'); section.id = 'step-' + key; section.dataset.panel = key;
    const h = make('h2', '', label); section.append(h); main.append(section);
    const b = make('button', 'step', (i + 1) + '  ' + label); b.type = 'button'; b.onclick = () => select(i); nav.append(b);
    return section;
  });
  const setupCards = [...main.children].filter(e => e.classList.contains('card'));
  setupCards.forEach(e => panels[1].append(e));
  const collect = panels[2];
  collect.append(make('p', 'hint', 'Load saved work or upload files, then check each student match in Draft & review.'));
  const imports = make('div', 'card import-tools'); collect.append(imports);
  ['addall','files','filepick','split','assess'].forEach(id => imports.append(document.getElementById(id)));
  const notebook = make('div', 'card onenote-card');
  notebook.innerHTML = '<h3>OneNote collection</h3><span class="badge">Typed pages, read-only</span><p>Click <strong>Collect from OneNote\u2026</strong>, paste any page address from the class notebook, then choose <strong>Collect whole class</strong>: the app opens each student\u2019s Homework section, finds this assignment\u2019s page and reads it. You can also paste one student\u2019s page address. Handwriting and pictures are not read.</p><p>You can also use saved Assessment files or upload collected work above. \u201c+ Add whole class\u201d only adds the class list.</p>';
  collect.append(notebook);
  const review = panels[3];
  const toolbar = make('div', 'review-toolbar'); review.append(toolbar);
  ['add','go'].forEach(id => toolbar.append(document.getElementById(id)));
  const pause = make('button', '', 'Stop after current student'); pause.disabled = true; toolbar.append(pause);
  const markAll = make('button', '', 'Mark all reviewed'); markAll.type = 'button'; toolbar.append(markAll);
  const unmarkAll = make('button', '', 'Unreview all'); unmarkAll.type = 'button'; toolbar.append(unmarkAll);
  const noWork = make('button', '', 'Record no submission…'); noWork.type = 'button'; noWork.title = 'Select students with no submission, record the sources you checked, and review a shared comment.'; toolbar.append(noWork);
  const teamBtn = make('button', '', 'Team assessment…'); teamBtn.type = 'button'; teamBtn.title = 'Give the members of a group project the same level and comment, from one piece of group work you assessed yourself.'; toolbar.append(teamBtn);
  const postAll = make('button', 'primary', 'Preview Teams posting…'); postAll.type = 'button'; postAll.title = 'Preview reviewed feedback for Teams; posting requires a separate confirmation.'; toolbar.append(postAll);
  const search = make('input', 'student-search'); search.placeholder = 'Find a student…'; search.setAttribute('aria-label','Find a student'); toolbar.append(search);
  const actionGroup=(label,controls)=>{const group=make('div','review-action-group');group.setAttribute('role','group');group.setAttribute('aria-label',label);group.append(make('span','review-action-label',label),...controls);toolbar.append(group);};
  actionGroup('Draft feedback',[document.getElementById('add'),document.getElementById('go'),pause]);
  actionGroup('Review assessments',[markAll,unmarkAll,noWork,teamBtn]);
  actionGroup('Teams posting',[postAll]);
  toolbar.append(search);
  review.append(document.getElementById('students'));
  const skip = document.getElementById('skipret').closest('label'); review.insertBefore(skip, document.getElementById('students'));
  review.insertBefore(document.getElementById('teamsnote'), document.getElementById('students'));
  const summary = make('div', 'summary'); header.after(summary);
  const delivery = panels[4];
  delivery.append(make('p','hint','Review every draft and select each level yourself. CSV exports support manual entry; they do not post to either system.'));
  const exports = make('div','card export-tools'); delivery.append(exports);
  ['dl','dlteams'].forEach(id => exports.append(document.getElementById(id)));
  const save = make('button', '', 'Save reviewed snapshot (.json)'); exports.append(save);
  const deliveryStatus = make('p','status'); exports.append(deliveryStatus);
  const targets = make('div','destination-grid');
  for(const name of ['Teams Assignments','MySchool']) {
    const isTeams=name==='Teams Assignments';
    const card = make('div','card'); card.append(make('h3','',name),make('span','badge',isTeams?'Feedback + Return':'Levels + comment'),make('p','',isTeams?'Preview reviewed feedback, confirm Post and Return, then check the saved feedback in Teams. Return may notify students.':'Preview reviewed levels and comments, confirm Save, then check the result in MySchool. Publication settings are preserved.')); targets.append(card);
  }
  delivery.append(targets);

  // Posting controls launch destination-specific previews. Manual ticks remain available as a fallback.
  const LEVEL_CODE = {Emerging:'EMG', Developing:'DEV', Proficient:'PRF', Extending:'EXT'};
  const levelCode = l => { const m = /^(Emerging|Developing|Proficient|Extending)(\+?)$/.exec(l || ''); return m ? LEVEL_CODE[m[1]] + m[2] : ''; };
  const HOSTS = {teams:['teams.microsoft.com','teams.cloud.microsoft'], myschool:['rcs.myschoolmanagement.com']};
  const DEFAULT = {teams:'https://teams.microsoft.com/v2/', myschool:'https://rcs.myschoolmanagement.com/content/common/dashboard.php'};
  const NAMES = {teams:'Teams', myschool:'MySchool'};
  const safeUrl = (kind, v) => { try { const u = new URL(v); return u.protocol === 'https:' && HOSTS[kind].includes(u.hostname) ? u.href : ''; } catch(e) { return ''; } };
  const keep = {get:k=>{try{return localStorage.getItem(k)||''}catch(e){return ''}}, set:(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}}};
  // Remembered per assignment id, not title: assignments in different courses often share a title.
  const linkKey = kind => 'posting-link:' + kind + ':' + ((document.querySelector('#asg-pick') || {}).value || 'none');
  const posting = make('div','card posting'); delivery.append(posting);
  posting.append(make('h3','','Post reviewed assessments'), make('p','hint','Choose Teams or MySchool below. Each action opens a preview and requires confirmation before writing. Completion is recorded separately for each destination; exports do not post anything.'));
  // "Before you post": what Teams and MySchool posting need, checked up front with a button that fixes each one.
  const ready = make('div','posting-ready'); ready.setAttribute('role','status'); posting.append(ready);
  const hubWarn = make('p','hub-warning'); hubWarn.hidden = true; hubWarn.style.display = 'none';   // kept for older callers
  let hubMsg = '', linkBlocked = true;
  async function checkHub() {
    let msg = '';
    try {
      try { await window.rosterReady; } catch(e) {}   // don't judge the class list before its first load finishes
      const d = await (await fetch('/api/courses')).json();
      if(d.error || d.source !== 'live') msg = 'Course Hub isn’t running or can’t be reached, so Teams student names can’t be filled in.';
      else if(typeof ROSTER !== 'undefined' && !ROSTER.length) msg = 'Course Hub is running, but the class list isn’t loaded in this page.';
    } catch(e) { msg = 'Couldn’t reach Course Hub.'; }
    hubMsg = msg; drawReady();
  }
  function drawReady() {
    const fa = window.feedbackAssignment, st = fa && fa.teamsState ? fa.teamsState() : 'none', info = fa && fa.teamsInfo ? fa.teamsInfo() : {};
    const item = (ok, text, btn) => { const r = make('div','',''); r.style.cssText = 'display:flex;gap:10px;align-items:center;margin:4px 0;flex-wrap:wrap';
      r.append(make('span','',(ok ? '✓ ' : '⚠ ') + text)); if(btn) r.append(btn); return r; };
    const linkBtn = (label, fn) => { const b = make('button','',label); b.type = 'button'; b.onclick = fn; return b; };
    const rows = [];
    rows.push(st === 'ok' ? item(true, 'Linked to Teams: ' + info.className + ' → ' + info.title)
      : st === 'unsaved' ? item(false, 'Linked to Teams, but not saved yet. Save the assignment so posting can use the link.', linkBtn('Save assignment', async () => { await fa.saveNow(); drawReady(); }))
      : item(false, 'This assignment isn’t linked to its Teams assignment, so Teams posting can’t start.', linkBtn('Link to Teams assignment…', () => fa && fa.openTeams && fa.openTeams())));
    const classOk = !hubMsg && typeof ROSTER !== 'undefined' && ROSTER.length;
    rows.push(classOk ? item(true, 'Class list loaded (' + ROSTER.length + ' students): Teams names fill in by themselves.')
      : item(false, (hubMsg || 'The class list isn’t loaded.') + ' Start Course Hub, then reload; your work is saved first.', linkBtn('Save and reload this page', async () => { try { await window.feedbackAssignment?.saveForPosting?.(); } catch(e) {} location.reload(); })));
    ready.replaceChildren(make('strong','','Before you post'), ...rows);
    ready.style.cssText = 'border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin:10px 0';
    const was = linkBlocked; linkBlocked = st !== 'ok';
    try { bPostTeams.title = linkBlocked ? 'Link this assignment to its Teams assignment first (see “Before you post”).' : ''; if(was !== linkBlocked) { tableSig = ''; renderPostTable(); } } catch(e) {}
  }
  window.checkHub = checkHub; document.addEventListener('sf-teams-state', drawReady); checkHub();
  const postSummary = make('p','posting-summary'); postSummary.setAttribute('role','status'); posting.append(postSummary);
  const postActions = make('div','posting-actions'); posting.append(postActions);
  const bPostTeams = make('button','primary','Preview Teams batch…'); bPostTeams.type = 'button'; bPostTeams.onclick = () => { if(window.postToAll) window.postToAll(); };
  const bCheck = make('button','','Refresh Teams statuses'); bCheck.type = 'button'; bCheck.title = 'Read who is already Returned in Teams (read-only); this does not verify saved feedback.';
  bCheck.onclick = () => { const b = document.getElementById('teams-status-read'); if(b) b.click(); else postSummary.textContent = 'Open or save an assignment first.'; };
  const bPostMs = make('button','','Preview MySchool batch…'); bPostMs.type = 'button'; bPostMs.onclick = () => window.postToMySchool?.(null);
  postActions.append(bPostTeams, bCheck, bPostMs);
  const postTable = make('table','posting-table'); posting.append(postTable);
  const manual = make('details','posting-manual'); manual.append(make('summary','','Do it by hand (copy and tick)')); posting.append(manual);
  const links = make('div','posting-links'); posting.append(links);
  const linkInputs = {};
  for(const [kind, label, help] of [
    ['teams','Teams link (optional)','Leave empty to open Teams, then go to Assignments → this assignment → the first student, and use the arrows to move between students.'],
    ['myschool','MySchool link (optional)','Paste the address of this assignment\u2019s Assessment tab in MySchool, or leave empty to open the MySchool dashboard.']]) {
    const l = make('label','',label), i = make('input',''), h = make('span','hint',help);
    i.placeholder = DEFAULT[kind]; l.append(i,h); links.append(l); linkInputs[kind] = i;
    i.addEventListener('change',() => { const v = i.value.trim();
      h.textContent = v && !safeUrl(kind,v) ? 'That isn\u2019t a ' + NAMES[kind] + ' address, so it won\u2019t be opened.' : help;
      keep.set(linkKey(kind), v); });
  }
  let linksFor = null;
  const loadLinks = () => { linksFor = linkKey('teams'); for(const k in linkInputs) linkInputs[k].value = keep.get(linkKey(k)); };
  document.getElementById('atitle').addEventListener('change', loadLinks); document.addEventListener('change', e => { if(e.target && e.target.id === 'asg-pick') loadLinks(); }); loadLinks();   // the picker is built later, by assignment.js
  const openSystem = kind => window.open(safeUrl(kind, linkInputs[kind].value.trim()) || DEFAULT[kind], 'feedback-' + kind, 'noopener');
  const postTools = make('div','posting-tools'); posting.append(postTools);
  for(const kind of ['teams','myschool']) { const b = make('button','','Open ' + NAMES[kind]); b.type = 'button'; b.onclick = () => openSystem(kind); postTools.append(b); }
  const postProgress = make('span','posting-progress'); postTools.append(postProgress);
  const postList = make('div','posting-list'); manual.append(links, postTools, postList);   // the copy-and-tick list is the fallback, kept out of the way
  const posted = new WeakMap();   // card -> {teams:{bound, at}, myschool:{bound, at}}
  const rows = new WeakMap();
  const surname = n => { n = (n || '').trim(); return (n.includes(',') ? n.split(',')[0] : n.split(/\s+/).pop() || '').toLowerCase(); };
  const copy = async (text, btn) => { try { await navigator.clipboard.writeText(text); const was = btn.textContent; btn.textContent = 'Copied'; setTimeout(() => btn.textContent = was, 1200); }
                                      catch(e) { const was = btn.textContent; btn.textContent = 'Copy failed'; setTimeout(() => btn.textContent = was, 2000); } };
  // A "done" mark records what was posted. Teams gets the feedback, so a later change to the MySchool comment or the level must not
  // make a Teams post look out of date (and the other way round for MySchool).
  const TICK_IGNORES = {teams:['myschool_comment','level'], myschool:[]};
  function tickMatches(c, kind, bound) {
    try { const a = JSON.parse(bound), b = payload(c); (TICK_IGNORES[kind] || []).forEach(k => { delete a[k]; delete b[k]; }); return JSON.stringify(a) === JSON.stringify(b); }
    catch(e) { return false; }
  }
  function postState(c, kind) {
    const d = (posted.get(c) || {})[kind];
    if(!d) return {done:false, text:'', stale:false};
    const stale = !tickMatches(c, kind, d.bound);
    return {done:true, stale, at:d.at, text: stale ? 'Changed after posting: update it in ' + NAMES[kind] + ', then tick again'
                                                    : 'Completion recorded ' + new Date(d.at).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'})};
  }
  function makeRow(c) {
    const row = make('div','posting-row'), who = make('div','posting-who');
    const name = make('strong',''), lvl = make('span','posting-level'); who.append(name, lvl);
    const dest = {};
    for(const kind of ['teams','myschool']) {
      const box = make('div','posting-dest'), head = make('span','posting-dest-name', NAMES[kind]);
      const cp = make('button','', kind === 'teams' ? 'Copy feedback' : 'Copy comment'); cp.type = 'button';
      cp.onclick = () => { const p = payload(c); copy(kind === 'teams' ? p.feedback : p.myschool_comment, cp); };
      const tick = make('label','posting-tick'), cb = make('input',''); cb.type = 'checkbox';
      // Record on click: the page refreshes on the checkbox's input event, which fires before change.
      cb.addEventListener('click', () => { const all = posted.get(c) || {};
        if(cb.checked) all[kind] = {bound:JSON.stringify(payload(c)), at:new Date().toISOString()}; else delete all[kind];
        posted.set(c, all); refresh(); });
      tick.append(cb, document.createTextNode(' Done in ' + NAMES[kind]));
      const st = make('span','posting-state'); box.append(head, cp, tick, st); dest[kind] = {cp, cb, st};
    }
    const dests = make('div','posting-dests');
    dests.append(...['teams','myschool'].map(k => dest[k].cp.parentElement));
    row.append(who, dests);
    const r = {row, name, lvl, dest}; rows.set(c, r); return r;
  }
  let lastOrder = '';
  function renderPosting() {
    const shown = cards().filter(c => valid(c) || posted.get(c)).sort((a,b) => surname(payload(a).name).localeCompare(surname(payload(b).name)));
    const order = shown.map(c => (rows.get(c) ? '' : 'new') + payload(c).student_id).join('|');
    if(order !== lastOrder) { postList.replaceChildren(...shown.map(c => (rows.get(c) || makeRow(c)).row)); lastOrder = shown.map(c => payload(c).student_id).join('|'); }
    if(!shown.length) postList.replaceChildren(make('p','hint','No reviewed students yet. Mark students reviewed in Draft & review first.'));
    let doneT = 0, doneM = 0;
    for(const c of shown) {
      const r = rows.get(c), p = payload(c), ok = valid(c);
      r.name.textContent = p.name || 'Unnamed student';
      r.lvl.textContent = p.level ? 'Level: ' + p.level + (levelCode(p.level) ? ' (' + levelCode(p.level) + ')' : '') : 'No level';
      r.row.classList.toggle('not-reviewed', !ok);
      for(const kind of ['teams','myschool']) {
        const d = r.dest[kind], s = postState(c, kind);
        d.cb.checked = s.done && !s.stale;   // out-of-date ticks show unticked, so one click re-confirms
        d.cp.disabled = !ok || (kind === 'myschool' && !p.myschool_comment.trim());
        d.cp.title = !ok ? 'Review this student again first' : (kind === 'myschool' && !p.myschool_comment.trim()) ? 'No MySchool comment written' : '';
        d.st.textContent = !ok && !s.done ? 'Review again first' : s.text;
        d.st.classList.toggle('stale', s.stale);
        if(s.done && !s.stale) kind === 'teams' ? doneT++ : doneM++;
      }
    }
    const reviewed = cards().filter(valid).length;
    postProgress.textContent = reviewed ? `Teams ${doneT} of ${reviewed}   ·   MySchool ${doneM} of ${reviewed}` : '';
    renderPostTable();
  }
  // The at-a-glance view: one line per student with where their feedback stands in Teams (and MySchool when there is a comment).
  const hhmm = at => new Date(at).toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
  function teamsChip(c) {
    const s = postState(c, 'teams');
    if(!valid(c)) return ['Not reviewed', 'muted'];
    if(s.done && !s.stale) return ['Posted · recorded ' + hhmm(s.at), 'good'];
    if(s.stale) return ['Changed after posting', 'warn'];
    if(c.dataset.tstatus === 'Returned') return ['Returned · feedback not verified here', 'soft'];
    return ['Reviewed · preview Teams posting', 'ready'];
  }
  // A save recorded here that MySchool no longer holds (found on the last MySchool read): the record alone isn't trusted.
  const msLost = new WeakMap();
  function msChip(c) {
    const s = postState(c, 'myschool'), p = payload(c);
    if(!valid(c)) return ['Not reviewed', 'muted'];
    if(s.done && !s.stale && msLost.get(c)) return ['Saved ' + hhmm(s.at) + ' · not in MySchool now (' + msLost.get(c) + ')', 'warn'];
    if(s.done && !s.stale) return ['Saved · recorded ' + hhmm(s.at), 'good'];
    if(s.stale) return ['Changed after saving', 'warn'];
    if(!p.myschool_comment.trim()) return ['No comment yet', 'muted'];
    return [p.level ? 'Ready to save' : 'Needs a level', p.level ? 'ready' : 'warn'];
  }
  let tableSig = '';
  function renderPostTable() {
    const all = cards().filter(c => c.querySelector('.work').value.trim() || c.querySelector('.nosub')?.value.trim()).sort((a,b) => surname(payload(a).name).localeCompare(surname(payload(b).name)));
    const showMs = all.some(c => valid(c) && payload(c).myschool_comment.trim());
    const data = all.map(c => ({id:payload(c).student_id, name:payload(c).name || 'Unnamed student', level:payload(c).level, t:teamsChip(c), m:msChip(c), ts:c.dataset.tstatus || ''}));
    const sig = JSON.stringify([showMs, data]);
    if(sig === tableSig) return; tableSig = sig;
    const n = data.length, count = (arr, f) => arr.filter(f).length;
    const done = count(data, d => d.t[1] === 'good'), returned = count(data, d => d.t[1] === 'soft'), ready = count(data, d => d.t[1] === 'ready'), waiting = count(data, d => d.t[1] === 'muted'), changed = count(data, d => d.t[1] === 'warn');
    postSummary.textContent = n ? 'Teams: ' + done + ' of ' + n + ' posts recorded · ' + ready + ' ready for preview' + (returned ? ' · '+returned+' Returned (feedback not verified here)' : '') + (waiting ? ' · ' + waiting + ' not reviewed' : '') + (changed ? ' · ' + changed + ' changed since posting' : '') +
      (showMs ? ' · MySchool: ' + count(data, d => d.m[1] === 'good') + ' of ' + n + ' saves recorded' : '') : 'No students yet. Load work or add the class list first.';
    bPostTeams.disabled = (!ready && !changed) || linkBlocked; bPostMs.disabled = !showMs;
    const th = (t) => { const e = make('th','',t); e.scope = 'col'; return e; };
    const head = make('tr'); head.append(th('Student'), th('Level'), th('Teams')); if(showMs) head.append(th('MySchool')); head.append(th(''));
    const chip = ([t, k]) => { const td = make('td'); td.append(make('span','chip ' + k, t)); return td; };
    const body = data.map(d => { const tr = make('tr'); tr.append(make('td','', d.name), make('td','posting-lvl', d.level ? d.level + (levelCode(d.level) ? ' (' + levelCode(d.level) + ')' : '') : '—'), chip(d.t)); if(showMs) tr.append(chip(d.m));
      const act = make('td','posting-act');   // post just this student (the same engine as Post to all)
      if(d.id && (d.t[1] === 'ready' || d.t[1] === 'warn')) { const b = make('button','','Post'); b.type = 'button'; b.title = linkBlocked ? 'Link this assignment to its Teams assignment first.' : 'Post only this student to Teams'; b.disabled = linkBlocked; b.onclick = () => { if(window.postToTeams) window.postToTeams([d.id]); }; act.append(b); }
      if(d.id && showMs && (d.m[1] === 'ready' || d.m[1] === 'warn') && d.m[0] !== 'Needs a level') { const b2 = make('button','','MySchool'); b2.type = 'button'; b2.title = 'Save only this student to MySchool'; b2.onclick = () => { if(window.postToMySchool) window.postToMySchool([d.id]); }; act.append(b2); }
      tr.append(act); return tr; });
    postTable.replaceChildren(make('thead','')); postTable.firstChild.append(head); const tb = make('tbody',''); tb.append(...body); postTable.append(tb);
  }
  function postingSummary(c) {
    const out = {};
    for(const kind of ['teams','myschool']) { const s = postState(c, kind); out[kind] = s.done ? {done_at:s.at, changed_since:s.stale} : null; }
    return out;
  }
  const status = document.getElementById('status'); status.setAttribute('role','status'); main.append(status);
  // Remove the original action container after relocating its controls.
  [...main.children].filter(e => e.classList.contains('bar')).forEach(e => e.remove());
  function select(i) { if(STEPS[i][0] === 'delivery' && window.checkHub) window.checkHub(); panels.forEach((p,n) => p.hidden = n !== i); [...nav.children].forEach((b,n) => { b.classList.toggle('active',n===i); b.setAttribute('aria-current',n===i?'step':'false'); }); }
  const cards = () => [...document.querySelectorAll('.student')];
  const approvals = new WeakMap();
  function payload(c) {
    return {student_id:c.dataset.rid || '', name:c.querySelector('.name').value,
      work:c.querySelector('.work').value, nosub:c.querySelector('.nosub')?.value || '', notes:c.querySelector('.notes').value,
      level:c.querySelector('.level').value, grade:c.querySelector('.sgrade').value || document.getElementById('grade').value,
      feedback:c.querySelector('.out:not(.err)')?.innerText || '', myschool_comment:c.querySelector('.myschool-comment').value,
      assignment:document.getElementById('atitle').value, instructions:document.getElementById('rubric').value,
      course:document.getElementById('course').selectedOptions[0]?.textContent || '', school_year:SCHOOL_YEAR,
      quarter:document.getElementById('quarter').value, department:document.getElementById('doc').value,
      standards:[...document.querySelectorAll('.std:checked')].map(e=>({id:e.value,label:e.closest('label').textContent.trim()})),
      rubric:rubricSetting()};
  }
  function valid(c) { const a = approvals.get(c); return !!a && a.bound === JSON.stringify(payload(c)); }
  // Each draft remembers the instructions and standards it was written against. If those change later, the
  // draft is flagged as possibly outdated (its review mark is voided anyway, because the review binds them).
  const draftBasis = new WeakMap();
  const rubricSetting = () => (window.feedbackAssignment && window.feedbackAssignment.setting()) || {use: false, canon: ''};
  const basisNow = () => JSON.stringify([document.getElementById('rubric').value,
    [...document.querySelectorAll('.std:checked')].map(e => e.closest('label').textContent.trim()), rubricSetting()]);
  function flagOutdated(c) {
    const out = c.querySelector('.out:not(.err)');
    let note = c.querySelector('.draft-note');
    if(!out) { if(note) note.remove(); c.classList.remove('outdated'); return; }
    if(!draftBasis.has(out)) draftBasis.set(out, basisNow());
    const stale = draftBasis.get(out) !== 'imported' && draftBasis.get(out) !== basisNow();   // 'imported': written outside the app, so no basis to compare
    c.classList.toggle('outdated', stale);
    if(stale && !note) {
      note = make('p', 'draft-note', 'The instructions, criteria or Teams rubric setting changed after this draft was written. Regenerate it, or check it still fits, before reviewing. ');
      const fits = make('button', '', 'It still fits'); fits.type = 'button';       // the teacher's own check: keeps this draft, stops the warning
      fits.onclick = () => { draftBasis.set(out, basisNow()); refresh(); };
      note.append(fits); out.before(note);
    }
    if(!stale && note) note.remove();
  }
  // The MySchool comment defaults to the student's feedback (it can be edited on its own). While it still equals what the
  // app put there, it follows later edits to the feedback; once the teacher types in it, it stays theirs.
  function syncMsComment(c) {
    const box = c.querySelector('.myschool-comment'), out = c.querySelector('.out:not(.err)');
    if(!box || !out) return;
    const fb = out.innerText.trim();
    if(box.value === '' && fb) { box.value = fb; c.dataset.msAuto = '1'; c.dataset.msLast = fb; return; }   // a comment is required: an empty one is filled
    if(c.dataset.msAuto === undefined) { c.dataset.msAuto = (box.value === '' || box.value === fb) ? '1' : '0'; c.dataset.msLast = box.value; }
    if(c.dataset.msAuto !== '1' || !fb) return;
    if(box.value !== c.dataset.msLast) { c.dataset.msAuto = '0'; return; }          // edited since the app last set it
    if(box.value !== fb) { box.value = fb; c.dataset.msLast = fb; }
  }
  // Level check: a level set earlier (an older draft, a hand edit) can be higher than the page's answered spaces support. The
  // server counts (level_check in app.py); the card says so, and reviewing it asks first. Only too-high levels are flagged.
  const RANK = {'Emerging':1, 'Developing':3, 'Proficient':5, 'Proficient+':6, 'Extending':7};
  const rank = v => RANK[v] || (RANK[String(v).replace(/\+$/, '')] || 0) + (/\+$/.test(v) ? 1 : 0);
  const checks = new WeakMap();   // card -> {sig, result}
  let checking = null;
  const checkSig = c => [c.querySelector('.work').value, document.getElementById('rubric').value, document.getElementById('worksheet')?.value || ''].join('\u0000');
  function checkLevels() {
    if(checking) return checking.then(checkLevels);
    const todo = cards().filter(c => c.querySelector('.work').value.trim() && (c.querySelector('.level').value || c.querySelector('.nosub')?.value.trim()) && checks.get(c)?.sig !== checkSig(c)).slice(0, 40);
    if(!todo.length) return Promise.resolve();
    const sigs = todo.map(checkSig);
    checking = fetch('/api/level-check', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({
        rubric:document.getElementById('rubric').value, worksheet:document.getElementById('worksheet')?.value || '',
        students:todo.map((c, i) => ({key:String(i), work:c.querySelector('.work').value}))})})
      .then(r => r.json()).then(d => { if(d.results) todo.forEach((c, i) => checks.set(c, {sig:sigs[i], result:d.results[String(i)]})); })
      .catch(() => {}).finally(() => { checking = null; });
    return checking;
  }
  function levelWarning(c) {
    const k = checks.get(c), level = c.querySelector('.level').value;
    if(!k || k.sig !== checkSig(c) || !k.result?.max || !level || rank(level) <= rank(k.result.max)) return '';
    const r = k.result;
    const found = r.state === 'none' ? 'the page has no answers' : r.prompts ? r.answered + ' of ' + r.prompts + ' answer spaces are filled' : 'little of the page is answered';
    const rule = r.state === 'some' ? 'your rules suggest no level' : r.state === 'substantial' ? '' : 'your rules go up to ' + r.max;
    return 'Check the level: ' + level + ', but ' + found + (rule ? ' (' + rule + ')' : '') + '. Table answers may not be counted.';
  }
  function refresh() {
    checkLevels();
    cards().forEach(c => {
      flagOutdated(c);
      if(!c.querySelector('.review-controls')) {
        const box = make('div','review-controls'); const label = make('label','','MySchool comment (review separately)');
        const nosub = make('input','nosub'); nosub.placeholder = 'No submission confirmed: sources checked and date (leave empty when there is work)'; nosub.setAttribute('aria-label','No submission confirmed'); nosub.style.width = '100%'; box.append(nosub);
        const comment = make('textarea','myschool-comment'); label.append(comment);
        // Typing here ends the default: from then on the MySchool comment is the teacher's own text.
        comment.addEventListener('input', () => { if(comment.value !== c.dataset.msLast) c.dataset.msAuto = '0'; });
        const approve = make('button','review-toggle','Mark reviewed'); approve.type = 'button';
        const note = make('span','review-state');
        const warning = make('p','level-warn warn'); warning.setAttribute('role','status'); box.append(warning);
        // Late work: a no-submission record is still on the card, but the card now holds real work (collected afterwards).
        const late = make('div','late-work warn'); late.setAttribute('role','status'); late.hidden = true;
        const lateText = make('span','late-work-text'); const lateBtn = make('button','late-work-clear','Clear no-submission record'); lateBtn.type = 'button';
        lateBtn.onclick = () => {
          if(!confirm('Clear ' + (c.querySelector('.name').value.trim() || 'this student') + '\'s no-submission record? This clears the note, level, feedback, MySchool comment and review mark. The work stays. Anything already posted to Teams or MySchool stays there until you post again.')) return;
          clearNoSubmission(c); note.textContent = 'No-submission record cleared. Draft feedback from the work, then review it.'; refresh();
        };
        late.append(lateText, ' ', lateBtn); box.append(late);
        approve.onclick = async () => {
          if(valid(c)) { approvals.delete(c); note.textContent = ''; refresh(); return; }   // already reviewed: this click un-reviews
          const p = payload(c);
          if(!p.student_id || !p.feedback.trim() || !(p.work.trim() || p.nosub.trim())) { note.textContent = 'Match a Course Hub student and draft feedback first.'; return; }   // a level is optional (feedback only); MySchool posting asks for one
          if(cards().some(other => other !== c && other.dataset.rid === c.dataset.rid)) { note.textContent = 'Resolve duplicate student cards before review.'; return; }
          await checkLevels();
          if(lateWork(c)) { approvals.delete(c); refresh(); note.textContent = 'This card has work and a no-submission record. Clear the record and draft from the work first.'; return; }
          const high = levelWarning(c);
          if(high && !confirm(high + '\n\nMark reviewed with this level anyway?')) { refresh(); return; }
          approvals.set(c,{bound:JSON.stringify(payload(c)),reviewed_at:new Date().toISOString()}); refresh();
        };
        // Per-student fixes. Redraft writes this one student's feedback again from their work; Reset puts the card back to
        // "collected, nothing decided": draft, MySchool comment, no-submission note, level and review mark are cleared. The work
        // text and the student match stay. Neither touches Teams or MySchool: anything already posted stays posted.
        const redraft = make('button','','Redraft'); redraft.type = 'button'; redraft.title = 'Write this student\'s feedback again from their work';
        const reset = make('button','','Reset student'); reset.type = 'button'; reset.title = 'Clear this student\'s draft, comment, level and review mark (the work stays)';
        const who = () => c.querySelector('.name').value.trim() || 'this student';
        redraft.onclick = async () => {
          const work = c.querySelector('.work').value;
          if(!work.trim()) { note.textContent = 'There is no work to draft from.'; return; }
          const rubric = document.getElementById('rubric').value.trim(), stds = [...document.querySelectorAll('.std:checked')].map(e => e.value);
          if(!rubric && !stds.length) { note.textContent = 'Add an assignment description or tick a learning standard first.'; return; }
          if(lateWork(c)) {                                       // the no-submission level must not steer the new draft
            if(!confirm(who() + ' has work and a no-submission record. Clear the record (note, level, feedback and MySchool comment) and draft from the work?')) return;
            clearNoSubmission(c);
          }
          if(c.querySelector('.out:not(.err)') && !confirm('Replace ' + who() + '\'s draft with a new one? Edits you made to the current draft are lost.')) return;
          redraft.disabled = reset.disabled = true; note.textContent = 'Writing…';
          try {
            const r = await fetch('/api/generate', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({
              model:document.getElementById('model').value, rubric, worksheet:document.getElementById('worksheet')?.value || '', doc:document.getElementById('doc').value, standards:stds,
              grade:c.querySelector('.sgrade').value || document.getElementById('grade').value,
              term:document.getElementById('quarter').value ? SCHOOL_YEAR + ' ' + document.getElementById('quarter').value : '',
              length:document.getElementById('length').value, title:document.getElementById('atitle').value, label:who(),
              work, notes:c.querySelector('.notes').value, level:c.querySelector('.level').value,
              assignment:(document.querySelector('#asg-pick')||{}).value||'',
              use_rubric:!!(document.querySelector('#use-rubric')&&document.querySelector('#use-rubric').checked),
              ai_level:!!(document.querySelector('#ai-level')&&document.querySelector('#ai-level').checked)})});
            const d = await r.json();
            if(d.error) throw new Error(d.error);
            approvals.delete(c);                                   // a new draft has not been read: the review mark goes
            c.querySelector('.myschool-comment').value = ''; delete c.dataset.msAuto; delete c.dataset.msLast;   // the comment follows the new draft
            if(window.insertDraft) window.insertDraft(c, d.feedback, basisNow());
            if(window.applySignal) window.applySignal(c, d);
            note.textContent = 'Redrafted. Read it, then mark it reviewed.';
          } catch(err) { note.textContent = 'Could not redraft: ' + err.message; }
          redraft.disabled = reset.disabled = false; refresh();
        };
        reset.onclick = () => {
          if(!confirm('Reset ' + who() + '? This clears their draft, MySchool comment, no-submission note, level and review mark. Their work stays. Anything already posted to Teams or MySchool stays posted.')) return;
          clearNoSubmission(c);
          note.textContent = 'Reset. Use Redraft or Generate feedback to write a new draft.'; refresh();
        };
        box.append(label,approve,redraft,reset,note); c.append(box);
      }
      syncMsComment(c);
      const lw = c.querySelector('.level-warn'), high = levelWarning(c); if(lw.textContent !== high) lw.textContent = high; lw.hidden = !high;
      const lt = c.querySelector('.late-work'), isLate = lateWork(c); lt.hidden = !isLate;
      if(isLate) {
        const sent = ['teams', 'myschool'].filter(k => postState(c, k).done).map(k => k === 'teams' ? 'Teams' : 'MySchool');
        const txt = 'Work was added after the no-submission record (“' + c.querySelector('.nosub').value.trim().slice(0, 80) + '”). Its level, feedback and comment are still on this card. Clear the record, then draft from the work.' +
          (sent.length ? ' The no-submission feedback already in ' + sent.join(' and ') + ' stays there until you post again.' : '');
        const t = lt.querySelector('.late-work-text'); if(t.textContent !== txt) t.textContent = txt;
      }
      const a = approvals.get(c), ok = valid(c);
      c.querySelector('.review-toggle').textContent = ok ? 'Unreview' : 'Mark reviewed';
      if(a) c.querySelector('.review-state').textContent = ok ? 'Reviewed · edits require review again' : 'Changed · review again';
      c.classList.toggle('reviewed',ok);
      c.hidden = !c.querySelector('.name').value.toLowerCase().includes(search.value.toLowerCase());
    });
    const all = cards(), loaded = all.filter(c=>c.querySelector('.work').value.trim()).length;
    const drafted = all.filter(c=>c.querySelector('.out:not(.err)')).length, reviewed = all.filter(valid).length;
    const text = `${loaded} submissions loaded   /   ${drafted} drafts   /   ${reviewed} reviewed`;
    if(summary.textContent !== text) summary.textContent = text;
    save.disabled = !reviewed;
    const toReview = all.filter(reviewable).length; markAll.textContent = toReview ? 'Mark all ' + toReview + ' reviewed' : 'Mark all reviewed'; markAll.disabled = !toReview; unmarkAll.disabled = !reviewed; postAll.disabled = !reviewed;
    pause.disabled = !document.getElementById('go').disabled;
    if(linksFor !== null && linksFor !== linkKey('teams')) loadLinks();   // another assignment is open: show its own links
    renderPosting();
  }
  // True when the page holds only the teacher's template (title/date header, consent blurb, headings, numbered prompts) and no
  // answer. Mirrors substantive_work in app.py; tests/test_blank_reflection.js checks the two agree. Lines it does not
  // recognise count as the student's own words, so an unfamiliar page is never called blank.
  function blankTemplate(work) {
    const NO_CONTENT = /^\s*([A-Za-z][\w \-']{0,60}\s*[–—-]\s*(week of|wk of).*|(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+\d{1,2},?\s*\d{0,4}|(january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},\s*\d{4}|\d{1,2}:\d{2}\s*(am|pm)?)\s*$/i;
    const HEADING = /^\s*(before\s+you\s+practi[sz]e|after\s+you\s+practi[sz]e|during\s+the\s+week|at\s+the\s+end\s+of\s+the\s+week|look(ing)?\s+back(\s+at\s+last\s+week)?)\s*:?\s*$/i;
    const QUESTION = /^(what|which|why|how|did|do|does|where|when|who|is|are|can|could|will|would|have|has)\b/i;
    const IMPERATIVE = /^(set|compare|write|list|describe|choose|pick|explain|name|think|look|open|record|add|tell|share|reflect|rate)\b/i;
    const READER = /\b(you|your|our|this week|next week|last week)\b/i;
    const TITLE = /^\s*[A-Za-z][\w &'\u2019\-]{0,60}\s+reflection\s*:?\s*$/i;        // "Christmas Vibes Reflection"
    const promptBody = body => {
      if(body.split(/\s+/).length < 4) return false;
      if(QUESTION.test(body)) return body.includes('?');
      return IMPERATIVE.test(body) && READER.test(body);
    };
    const prompt = line => {
      const m = /^\s*\d{1,2}[.)]\s*([A-Za-z].*)$/.exec(line); if(!m) return false;      // "1. What…" and "1.What…"
      const body = m[1].trim(); if(promptBody(body)) return true;
      const lab = /^([A-Za-z][\w &'\u2019/]{0,40}?)\s+[\u2013\u2014-]\s+(\S.*)$/.exec(body);   // "The moment — Describe…"
      if(!lab || lab[1].split(/\s+/).length > 5) return false;
      const rest = lab[2].trim(); if(promptBody(rest)) return true;
      const asks = rest.split(/(?<=[.?!])\s+/).filter(x => QUESTION.test(x) && x.trimEnd().endsWith('?'));
      return asks.length > 0 && READER.test(rest);
    };
    const text = String(work || '').replace(/about\s+this\s+reflection\b[\s\S]*?type\s+yes\s+or\s+no\s*:?[^\n]*/i, '');
    return !text.split('\n').map(l => l.trim()).filter(Boolean)
      .filter(l => !NO_CONTENT.test(l) && !/^\s*(yes|no)[.!]?\s*$/i.test(l) && !HEADING.test(l) && !TITLE.test(l) && !prompt(l)).length;
  }
  const hasRealWork = c => { const w = c.querySelector('.work').value; return !!w.trim() && !blankTemplate(w); };
  // A no-submission record belongs on a card whose Work is empty, the blank template, or only the instructions. Anything else
  // means work arrived after the record was made: the record (and its level and comment) is out of date.
  const pageNone = new WeakMap();   // card -> the Work text the server judged to hold only the instructions
  const instructionsOnlyPage = c => { const w = c.querySelector('.work').value, k = checks.get(c);
    return pageNone.get(c) === w || (!!k && k.sig === checkSig(c) && k.result?.state === 'none'); };
  const lateWork = c => !!c.querySelector('.nosub')?.value.trim() && hasRealWork(c) && !instructionsOnlyPage(c);
  // Back to "collected, nothing decided": draft, MySchool comment, no-submission note, level and review mark go; the work stays.
  function clearNoSubmission(c) {
    approvals.delete(c);
    c.querySelector('.result').replaceChildren();
    const ms = c.querySelector('.myschool-comment'); if(ms) ms.value = ''; delete c.dataset.msAuto; delete c.dataset.msLast;
    const nosub = c.querySelector('.nosub'); if(nosub) nosub.value = '';
    const lvl = c.querySelector('.level'); lvl.value = ''; lvl.dispatchEvent(new Event('change', {bubbles:true}));
  }
  window.clearNoSubmission = clearNoSubmission;
  window.isBlankTemplate = blankTemplate;
  const reviewable = c => { const p = payload(c); return !!p.student_id && !!p.feedback.trim() && !!(hasRealWork(c) || p.nosub.trim()) && !valid(c) && !lateWork(c) &&
    !cards().some(o => o !== c && o.dataset.rid === c.dataset.rid); };
  markAll.onclick = async () => {
    await checkLevels();
    const all = cards().filter(reviewable), todo = all.filter(c => !levelWarning(c)), held = all.length - todo.length;
    const heldNote = held ? held + (held === 1 ? ' card has a level' : ' cards have levels') + ' higher than the page supports: check ' + (held === 1 ? 'it' : 'them') + ' one by one.' : '';
    if(!todo.length) { markAll.title = heldNote || 'Nothing left to review'; if(heldNote) alert(heldNote); return; }
    if(!confirm('Mark ' + todo.length + ' draft' + (todo.length === 1 ? '' : 's') + ' as reviewed? Only do this once you have read them.' + (heldNote ? '\n\n' + heldNote : ''))) return;
    const at = new Date().toISOString(); todo.forEach(c => approvals.set(c, {bound:JSON.stringify(payload(c)), reviewed_at:at})); refresh();
  };
  // One step for students who handed in nothing: a recorded 'no submission' note (sources checked, date), the level and comment you choose, then marked reviewed. Work stays empty: it is evidence, not feedback.
  // Nothing is posted here; posting still asks for its own confirmation. Only matched students with empty Work are offered.
  const NO_WORK_TEXT = 'Not submitted';
  const reviewableIdentity = c => !!c.dataset.rid && !cards().some(o => o !== c && o.dataset.rid === c.dataset.rid);
  // For drafts made without a default level: the same answer-based suggestion a new draft gets (SIGNAL_LEVEL in app.py), on
  // cards with no level only. Feedback is untouched and nothing is marked reviewed. "some" and "unknown" pages get none.
  const SUGGEST = {none:'Emerging', most:'Developing', all:'Proficient', complete:'Proficient+', substantial:'Extending'};
  const fill = make('button', '', 'Fill suggested levels…'); fill.type = 'button';
  fill.title = 'Suggests a level from how much of the page is answered, not how good it is. Only fills cards with no level.';
  noWork.after(fill);
  fill.onclick = async () => {
    const todo = cards().filter(c => c.querySelector('.work').value.trim() && !c.querySelector('.level').value).map(c => ({c, work:c.querySelector('.work').value}));
    if(!todo.length) { alert('Every card with work already has a level.'); return; }
    fill.disabled = true; const found = [];
    try {
      for(let i = 0; i < todo.length; i += 100) {
        const part = todo.slice(i, i + 100);
        const d = await (await fetch('/api/level-check', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({
          rubric:document.getElementById('rubric').value, worksheet:document.getElementById('worksheet')?.value || '',
          students:part.map((x, n) => ({key:String(n), work:x.work}))})})).json();
        if(!d.results) throw Error(d.error || 'No result.');
        part.forEach((x, n) => { const level = SUGGEST[d.results[n]?.state]; if(level && [...x.c.querySelector('.level').options].some(o => o.value === level || o.textContent === level)) found.push({...x, level}); });
      }
    } catch(e) { alert('Couldn’t check the pages: ' + e.message); return; }
    finally { fill.disabled = false; }
    if(!found.length) { alert('No suggestion for the ' + todo.length + ' card(s) without a level: too little is answered, or the page can’t be compared with the instructions.'); return; }
    const counts = {}; found.forEach(x => { counts[x.level] = (counts[x.level] || 0) + 1; });
    const left = todo.length - found.length;
    if(!confirm('Fill ' + found.length + ' level(s): ' + Object.entries(counts).map(([k, v]) => v + ' ' + k).join(', ') + '.' + (left ? '\n' + left + ' card(s) get no suggestion.' : '') +
      '\n\nThese measure how much was answered, not how good it is. Check each one before marking it reviewed.')) return;
    found.forEach(x => { const l = x.c.querySelector('.level');
      if(!l.value && x.c.querySelector('.work').value === x.work) { l.value = x.level; l.dispatchEvent(new Event('change', {bubbles: true})); } });
    refresh();
  };
  // Pages the server judges to hold only the assignment's instructions (the same check drafting uses). Never ticked for you.
  async function instructionOnlyPages() {
    const found = new Map(), todo = cards().filter(c => reviewableIdentity(c) && c.querySelector('.work').value.trim());
    for(let i = 0; i < todo.length; i += 100) {
      const part = todo.slice(i, i + 100).map(c => ({c, work:c.querySelector('.work').value}));
      try {
        const d = await (await fetch('/api/level-check', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({
          rubric:document.getElementById('rubric').value, worksheet:document.getElementById('worksheet')?.value || '',
          students:part.map((x, n) => ({key:String(n), work:x.work}))})})).json();
        part.forEach((x, n) => { if(d.results?.[n]?.state === 'none') found.set(x.c, x.work); });
      } catch(e) { /* without the check, only blank pages are listed */ }
    }
    return found;
  }
  noWork.onclick = async () => {
    refresh(); // New cards need their evidence and review fields before bulk editing.
    const instructionsOnly = await instructionOnlyPages();
    instructionsOnly.forEach((w, c) => pageNone.set(c, w));
    const onlyInstructions = c => instructionsOnly.get(c) === c.querySelector('.work').value;   // an edit since the check drops it
    // Empty Work with no draft, or Work that is only the blank template (a page opened but never answered): the template page may already carry a draft, which Apply replaces.
    const noWorkCandidate = c => { const w = c.querySelector('.work').value; return reviewableIdentity(c) && (w.trim() ? blankTemplate(w) || onlyInstructions(c) : !c.querySelector('.out:not(.err)')); };
    const empties = cards().filter(noWorkCandidate);
    const dlg = make('dialog', 'teams-dialog no-work-dialog'); const h = make('h3', '', 'No work found');
    const list = make('div'); const picks = empties.map(c => { const l = make('label'); l.style.display = 'block'; const cb = make('input'); cb.type = 'checkbox'; cb.checked = false; l.append(cb, ' ' + c.querySelector('.name').value + (!c.querySelector('.work').value.trim() ? '' : blankTemplate(c.querySelector('.work').value) ? ' (page has no answers; any draft is replaced)' : ' (page looks like instructions only: check it first; any draft is replaced)')); list.append(l); return {c, cb}; });
    if(!empties.length) list.textContent = 'Every matched student already has work or feedback.';
    const lvl = make('select'); const src = cards()[0]; [...(src ? src.querySelectorAll('.level option') : [])].forEach(o => { const x = make('option', '', o.textContent); x.value = o.value || o.textContent; if(!o.value && o.textContent.startsWith('No level')) x.value = ''; lvl.append(x); }); lvl.value = 'Emerging';   // defaults to Emerging for a non-submitter; change it in this dialog before applying
    const checked = make('div'); const sourceBoxes = ['ClassNotebook', 'Teams attachments and links', 'Code.org'].map(n => { const l = make('label'); l.style.display = 'block'; const cb = make('input'); cb.type = 'checkbox'; cb.checked = false; l.append(cb, ' I checked ' + n); checked.append(l); return {n, cb}; });
    const txt = make('textarea'); txt.value = NO_WORK_TEXT; txt.rows = 4; txt.style.width = '100%';
    const notice = make('p'); notice.setAttribute('role', 'status');
    const apply = make('button', 'primary', 'Apply and mark reviewed'); apply.type = 'button'; apply.disabled = !empties.length;
    const close = make('button', '', 'Close'); close.type = 'button'; close.onclick = () => { dlg.close(); dlg.remove(); };
    apply.onclick = () => {
      const chosen = picks.filter(x => x.cb.checked).map(x => x.c); if(!chosen.length) { notice.textContent = 'Select at least one student.'; return; }
      if(!txt.value.trim()) { notice.textContent = 'Enter the comment you have reviewed.'; return; }
      if(chosen.some(c => !noWorkCandidate(c))) { notice.textContent = 'A selected student changed. Close this window and check the selection again.'; return; }
      const stamp = new Date().toISOString().slice(0, 10), used = sourceBoxes.filter(x => x.cb.checked).map(x => x.n);
      if(!used.length) { notice.textContent = 'Tick at least one source you checked.'; return; }
      chosen.forEach(c => {
        const l = c.querySelector('.level'); l.value = lvl.value; l.dispatchEvent(new Event('change', {bubbles: true}));
        if(window.insertDraft) window.insertDraft(c, txt.value.trim(), null);
        const m = c.querySelector('.myschool-comment'); if(m) { m.value = txt.value.trim(); m.dispatchEvent(new Event('input', {bubbles: true})); }
        const n = c.querySelector('.nosub'); if(n) { n.value = 'No submission found ' + stamp + ' in: ' + used.join(', '); n.dispatchEvent(new Event('input', {bubbles: true})); }
      });
      refresh();
      const at = new Date().toISOString(); chosen.filter(reviewable).forEach(c => approvals.set(c, {bound: JSON.stringify(payload(c)), reviewed_at: at})); refresh();
      dlg.close(); dlg.remove();
    };
    dlg.append(h, make('p', '', 'Records that no submission was found (what you checked and when), sets the level and comment you choose for the students ticked, and marks them reviewed. Read the shared comment before applying it. Posting is a separate step with its own preview and confirmation.'), list, checked, make('label', '', 'Level (starts as Emerging; change it or choose No level before applying)'), lvl, make('label', '', 'Comment (Teams and MySchool)'), txt, notice, apply, close);
    document.body.append(dlg); dlg.showModal();
  };
  // Team assessment: one piece of group work (for example a team video) that the teacher assessed, one level and one comment for
  // each member. Each member keeps their own card and their own approval, so posting is unchanged and an edit to one member's
  // card voids only that member's review. Nothing is posted here. No level is chosen for you, and the comment is yours: you can
  // write it, or draft it from a transcript of the team's video and the assignment's criteria (the local model, words only, no
  // names) and then edit it. Students who already have work or feedback are listed but never overwritten. The team name (the
  // members' first names unless you type another) and what was assessed go into each member's Work, so the record is true and
  // editing it voids the review as any edit does. The window closes with the x, Esc, a click outside it or Close, filled in or not.
  const firstName = n => { n = (n || '').trim(); const i = n.indexOf(','); return (i >= 0 ? n.slice(i + 1) : n).trim().split(/\s+/)[0] || ''; };   // 'Last, First' and 'First Last' both give First
  const joinNames = a => a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1];
  teamBtn.onclick = () => {
    refresh();
    const why = c => !c.dataset.rid ? 'not matched to Course Hub' : !reviewableIdentity(c) ? 'listed twice' : c.querySelector('.work').value.trim() ? 'already has work' : c.querySelector('.out:not(.err)') ? 'already has feedback' : '';
    const dlg = make('dialog', 'team-dialog teams-dialog'); const h = make('h3', '', 'Team assessment');
    const x = make('button', '', '×'); x.type = 'button'; x.setAttribute('aria-label', 'Close without applying'); x.style.cssText = 'float:right;font-size:20px;line-height:1;padding:2px 10px';
    const list = make('div');
    const field = (label, el) => { const l = make('label', '', label); l.style.display = 'block'; el.style.width = '100%'; return [l, el]; };
    const teamName = make('input'); teamName.placeholder = 'the first names of the students ticked, or type your own'; teamName.setAttribute('aria-label', 'Team name');
    let nameTyped = false;
    const ticked = () => picks.filter(p => p.cb.checked).map(p => p.c);
    const defaultName = chosen => joinNames(chosen.map(c => firstName(c.querySelector('.name').value)).filter(Boolean));
    teamName.oninput = () => { nameTyped = teamName.value.trim() !== ''; };
    // Only this assignment's class: the Teams class names its block ("RCS - B - ..."), and each class-list student carries the block they are in.
    // Students from other blocks are left out of the list, so a comment cannot be applied to a student who is not in this class. Unknown block: all are listed.
    const tc = [...document.querySelectorAll('label')].filter(l => l.textContent.trim().startsWith('Intended Teams class')).map(l => ((l.querySelector('select') || (l.parentElement && l.parentElement.querySelector('select'))) || {}).value || '').find(v => v) || '';
    const wantBlock = (/^\s*RCS\s+-\s+([A-Za-z0-9]+)\s+-/.exec(tc) || [])[1] || '';
    const blockOf = c => (typeof ROSTER !== 'undefined' && ROSTER.find(r => String(r.id) === String(c.dataset.rid)) || {}).block || '';
    const otherBlock = c => !!wantBlock && !!blockOf(c) && blockOf(c).toLowerCase() !== wantBlock.toLowerCase();
    const hiddenCount = cards().filter(otherBlock).length;
    const picks = cards().filter(c => !otherBlock(c)).map(c => { const r = why(c), l = make('label'), cb = make('input'); l.style.display = 'block'; cb.type = 'checkbox'; cb.disabled = !!r; if(r) l.style.opacity = '0.6'; l.append(cb, ' ' + c.querySelector('.name').value + (r ? ' (' + r + ')' : '')); list.append(l);
      cb.onchange = () => { if(!nameTyped) teamName.value = defaultName(ticked()); }; return {c, cb, r}; });
    const eligible = picks.filter(x => !x.r).length;
    if(hiddenCount) { const n = make('p', 'status', 'Showing class ' + wantBlock + ' only (' + hiddenCount + ' student' + (hiddenCount === 1 ? '' : 's') + ' from other classes left out).'); list.prepend(n); }
    if(!picks.length) list.textContent = 'No students are loaded.'; else if(!eligible) list.append(make('p', '', 'Every student already has work or feedback, or is not matched.'));
    const evidence = make('input'); evidence.placeholder = 'optional: what you assessed, for example the file name and the date you watched it'; evidence.setAttribute('aria-label', 'What was assessed');
    const vids = make('select'); vids.setAttribute('aria-label', 'Downloaded videos'); vids.style.width = '100%';
    const vOpt = (t, v) => { const o = make('option', '', t); o.value = v; return o; };
    vids.append(vOpt('Load evidence list…', ''));
    vids.onfocus = vids.onmousedown = async () => {
      if(vids.dataset.loaded) return; vids.dataset.loaded = '1';
      try {
        const d = await (await fetch('/api/team-videos')).json(), mine = new Set(ticked().map(c => c.querySelector('.name').value.trim().toLowerCase()));
        const slug = t => t.toLowerCase().replace(/[^a-z0-9]+/g, '-'), at = slug((document.querySelector('#atitle') || {value: ''}).value).split('-').slice(0, 2).join('-');
        let all = d.videos || []; const near = all.filter(v => at.length > 2 && slug(v.folder).includes(at)); if(near.length) all = near;   // this assignment's folders when they can be told apart
        vids.replaceChildren(vOpt(all.length ? 'Choose a downloaded video (' + all.length + ')…' : 'No downloaded videos found', ''));
        all.forEach(v => { const w = v.student.split(/\s+/), key = (w.slice(-1)[0] + ', ' + w.slice(0, -1).join(' ')).toLowerCase(), plain = v.student.toLowerCase();   // cards may read 'Last, First' or 'First Last'
          vids.append(vOpt((mine.has(key) || mine.has(plain) ? '★ ' : '') + v.student + ' · ' + v.file, v.file)); });
      } catch(e) { vids.replaceChildren(vOpt('Could not load the list', '')); delete vids.dataset.loaded; }
    };
    vids.onchange = () => { if(vids.value) evidence.value = 'group video ' + vids.value; };
    const lvl = make('select'); const src = cards()[0]; [...(src ? src.querySelectorAll('.level option') : [])].forEach(o => { const o2 = make('option', '', o.textContent); o2.value = o.value || o.textContent; if(!o.value && o.textContent.startsWith('No level')) o2.value = ''; lvl.append(o2); });   // any level, none chosen for you
    const txt = make('textarea'); txt.rows = 5; txt.setAttribute('aria-label', 'Comment (Teams and MySchool)');
    const transcript = make('textarea'); transcript.rows = 4; transcript.setAttribute('aria-label', 'Transcript of the team\'s video'); transcript.placeholder = 'optional: paste the transcript, or choose its .txt file below';
    const fileIn = make('input'); fileIn.type = 'file'; fileIn.accept = '.txt,text/plain'; fileIn.setAttribute('aria-label', 'Transcript file'); let transcriptName = '';
    const draftBtn = make('button', '', 'Draft comment from transcript'); draftBtn.type = 'button'; draftBtn.disabled = true;
    const draftNote = make('p'); draftNote.setAttribute('role', 'status');
    transcript.oninput = () => { draftBtn.disabled = !transcript.value.trim(); };
    fileIn.onchange = async () => { const f = fileIn.files[0]; if(!f) return; transcript.value = await f.text(); transcriptName = f.name.replace(/\.txt$/i, ''); draftBtn.disabled = !transcript.value.trim(); draftNote.textContent = ''; };
    const notice = make('p'); notice.setAttribute('role', 'status');
    const apply = make('button', 'primary', 'Apply and mark reviewed'); apply.type = 'button'; apply.disabled = !eligible;
    const close = make('button', '', 'Close'); close.type = 'button';
    const shut = () => { if(dlg.open) dlg.close(); };
    dlg.addEventListener('close', () => dlg.remove());
    dlg.addEventListener('click', e => { if(e.target === dlg) shut(); });
    close.onclick = shut; x.onclick = shut;
    draftBtn.onclick = async () => {
      const q = s => { const e = document.querySelector(s); return e ? e.value : ''; };
      const rubric = q('#rubric').trim(), stds = [...document.querySelectorAll('.std:checked')].map(c => c.value);
      if(!rubric && !stds.length) { draftNote.textContent = 'Add the assignment description (or tick a learning standard) in Setup first, so the comment can use the criteria.'; return; }
      if(txt.value.trim() && !confirm('Replace the comment you have written with a new draft?')) return;
      draftBtn.disabled = true; draftNote.textContent = 'Drafting on this computer from the transcript and the criteria…';
      try {
        const r = await fetch('/api/team-draft', {method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({model: q('#model'), rubric, doc: q('#doc'), standards: stds, grade: q('#grade'), term: q('#quarter') ? (typeof SCHOOL_YEAR !== 'undefined' ? SCHOOL_YEAR : '') + ' ' + q('#quarter') : '',
                                length: q('#length'), title: q('#atitle'), assignment: q('#asg-pick'), use_rubric: !!(document.querySelector('#use-rubric') && document.querySelector('#use-rubric').checked), transcript: transcript.value})});
        const d = await r.json();
        if(!dlg.isConnected) return;
        if(d.error) throw new Error(d.error);
        txt.value = String(d.feedback || '').replace(/\*\*/g, '');
        draftNote.textContent = 'Drafted by the local model from the transcript (words only, no names). It cannot see the video: read it against what you watched and edit it before applying.';
      } catch(e) { if(dlg.isConnected) draftNote.textContent = 'No draft: ' + (e.message || 'the model could not be reached') + '. You can still write the comment yourself.'; }
      if(dlg.isConnected) draftBtn.disabled = !transcript.value.trim();
    };
    apply.onclick = () => {
      const chosen = ticked(), name = teamName.value.trim() || defaultName(chosen), text = txt.value.trim();
      let ev = evidence.value.trim(); if(!ev && transcript.value.trim()) ev = 'group video' + (transcriptName ? ' (transcript ' + transcriptName + ')' : ' (transcript)');
      if(!chosen.length) { notice.textContent = 'Select at least one student.'; return; }
      if(!text) { notice.textContent = 'Enter the comment you have reviewed, or draft one from a transcript.'; return; }
      if(!window.insertDraft) { notice.textContent = 'The page is still loading. Close this window and try again.'; return; }
      if(chosen.some(c => why(c))) { notice.textContent = 'A selected student changed. Close this window and check the selection again.'; return; }
      const work = 'Team ' + name + (ev ? ': ' + ev : '');
      chosen.forEach(c => {
        const w = c.querySelector('.work'); w.value = work; w.dispatchEvent(new Event('input', {bubbles: true}));
        const l = c.querySelector('.level'); l.value = lvl.value; l.dispatchEvent(new Event('change', {bubbles: true}));
        window.insertDraft(c, text, null);
        const m = c.querySelector('.myschool-comment'); if(m) { m.value = text; m.dispatchEvent(new Event('input', {bubbles: true})); }
      });
      refresh();
      const at = new Date().toISOString(); chosen.filter(reviewable).forEach(c => approvals.set(c, {bound: JSON.stringify(payload(c)), reviewed_at: at})); refresh();
      shut();
    };
    dlg.append(x, h, make('p', '', 'Gives each member ticked the same level and comment, and records what you assessed as their work. Only the comment is needed: the team name is the members\' first names unless you type one, and the rest is optional. Read the comment before applying it. Each member keeps their own card, so you can still change one member afterwards. Posting is a separate step with its own preview and confirmation.'), list, ...field('Team name', teamName), ...field('What was assessed', evidence), vids,
      make('label', '', 'Level (optional; none is chosen for you)'), lvl,
      make('label', '', 'Transcript of the team\'s video (optional)'), transcript, fileIn, draftBtn, draftNote,
      make('label', '', 'Comment (Teams and MySchool)'), txt, notice, apply, close);
    document.body.append(dlg); dlg.showModal();
  };
  unmarkAll.onclick = () => { cards().forEach(c => approvals.delete(c)); refresh(); };
  postAll.onclick = () => { if(window.postToAll) window.postToAll(); };
  search.oninput = refresh;
  main.addEventListener('input',refresh); main.addEventListener('change',() => setTimeout(refresh,0));
  save.onclick = async () => {
    const records = [];
    for(const c of cards().filter(valid)) {
      const p = payload(c), approval = approvals.get(c);
      const digest = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(p.work));
      records.push({...p, source_sha256:[...new Uint8Array(digest)].map(b=>b.toString(16).padStart(2,'0')).join(''), reviewed_at:approval.reviewed_at, posting:postingSummary(c)});
    }
    // Recheck after asynchronous hashing: edits must not slip into a reviewed export.
    if(records.some(r=>!cards().some(c=>valid(c) && JSON.stringify(payload(c)) === JSON.stringify(Object.fromEntries(Object.entries(r).filter(([k])=>!['source_sha256','reviewed_at','posting'].includes(k))))))) {
      deliveryStatus.textContent = 'Work changed during export. Review again.'; return;
    }
    const blob = new Blob([JSON.stringify({version:1, purpose:'reviewed snapshot; not posting authorization',records},null,2)],{type:'application/json'});
    const url = URL.createObjectURL(blob), a = document.createElement('a'); a.href = url; a.download = 'reviewed-feedback.json'; a.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
    deliveryStatus.textContent = `${records.length} reviewed records exported. Store this file with the assignment work. This workspace does not automatically save student data; keep the page open until you export.`;
  };
  pause.onclick = () => { window.feedbackStopRequested = true; pause.disabled = true; };
  document.getElementById('go').addEventListener('click',() => { window.feedbackStopRequested = false; select(3); });
  const notice = make('p','hint','Student work and review marks stay in this page until you export. Reloading loses them.'); review.prepend(notice);
  window.addEventListener('beforeunload',e=>{ if(cards().some(c=>c.querySelector('.work').value.trim())) { e.preventDefault(); e.returnValue=''; } });
  // Lets the session saver (assignment.js) read and restore this page's state.
  // A verified post records the same "done" tick the teacher would tick by hand: bound to the exact reviewed values.
  const markPosted = (sid, kind, expectedBound) => { const c = cards().find(x => payload(x).student_id === sid); if(!c || !valid(c) || (expectedBound && expectedBound !== JSON.stringify(payload(c)))) return false;
    const t = posted.get(c) || {}; t[kind] = {bound:JSON.stringify(payload(c)), at:new Date().toISOString()}; posted.set(c, t); if(kind === 'myschool') msLost.delete(c); refresh(); return true; };
  const setMySchoolLost = (sid, what) => { const c = cards().find(x => payload(x).student_id === sid); if(!c) return; if(what) msLost.set(c, what); else msLost.delete(c); tableSig = ''; refresh(); };
  const mySchoolLost = c => msLost.get(c) || '';
  window.feedbackWorkspace = {cards, payload, valid, approvals, posted, draftBasis, basisNow, refresh, markPosted, tickMatches, lateWork, clearNoSubmission, setMySchoolLost, mySchoolLost};
  setInterval(refresh,1000); select(1); refresh();
})();
