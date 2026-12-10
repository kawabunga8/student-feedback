// Late work at collection: a card with a no-submission record that gets a page with answers must be flagged so adding the
// page clears the record (after asking). A blank-template page, the same page, or a card with no record is not late work.
// The page's own helpers are cut out of ui/collect.js and run against stand-in cards, so no browser is needed.
const fs = require('fs'), assert = require('assert');
const src = fs.readFileSync(__dirname + '/../ui/collect.js', 'utf8');
const body = src.slice(src.indexOf('  function cardsFor'), src.indexOf('  // ---- several pages'));
const card = (name, work, rid, nosub) => ({dataset: {rid}, querySelector: q => q === '.name' ? {value: name} : q === '.nosub' ? {value: nosub || ''} : {value: work}});
function run(cards) {
  const roster = [{id: 'a', first: 'Ada', last: 'Test'}];
  const document = {querySelectorAll: () => cards};
  const window = {isBlankTemplate: t => /^BLANK/.test(t), findStudent: n => n.toLowerCase() === 'ada test' ? {status: 'match', s: roster[0]} : {status: 'none'}};
  const f = new Function('document', 'ROSTER', 'window', body + '; return (nm, text) => lateRecord(plan(nm, text), text);');
  return f(document, roster, window);
}
let r = 0; const t = (label, fn) => { fn(); r++; console.log('PASS ' + label); };
const NOTE = 'No submission found 2026-12-05 in: ClassNotebook';
t('empty card with a record + a page with work: late', () => assert.equal(run([card('Ada Test', '', 'a', NOTE)])('Ada Test', 'my answers'), NOTE));
t('blank-template card with a record + an answered page: late', () => assert.equal(run([card('Ada Test', 'BLANK page', 'a', NOTE)])('Ada Test', 'my answers'), NOTE));
t('the new page is still the blank template: not late', () => assert.equal(run([card('Ada Test', '', 'a', NOTE)])('Ada Test', 'BLANK page'), ''));
t('the same page again: not late', () => assert.equal(run([card('Ada Test', 'my answers', 'a', NOTE)])('Ada Test', 'my answers'), ''));
t('no record on the card: not late', () => assert.equal(run([card('Ada Test', '', 'a', '')])('Ada Test', 'my answers'), ''));
t('no card yet: not late', () => assert.equal(run([])('Ada Test', 'my answers'), ''));
console.log(`\n${r}/${r} passed`);
