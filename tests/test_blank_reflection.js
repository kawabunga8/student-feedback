// The page's own rule for "this page holds only the blank template" (blankTemplate in ui/workspace.js) must give the same
// answers as the server's substantive_work. The function is cut out of the page and run on the cases that
// test_blank_reflection.py writes (run that first). No browser needed.
const fs = require('fs'), assert = require('assert');
const src = fs.readFileSync(__dirname + '/../ui/workspace.js', 'utf8');
const body = src.slice(src.indexOf('  function blankTemplate'), src.indexOf('  const hasRealWork'));
const blankTemplate = new Function(body + '; return blankTemplate;')();
const cases = JSON.parse(fs.readFileSync(__dirname + '/_blank_cases.json', 'utf8'));
let n = 0;
for (const c of cases) { assert.equal(!blankTemplate(c.text), c.substantive, c.name); n++; console.log('PASS ' + c.name); }
console.log(`\n${n}/${n} passed`);
