// node tests/js/dmy_date_test.js : the DD/MM/YYYY reading of every date box (ei_ui_theme/static/src/common/dmy_date.js), run on its
// own source (the two pure functions are cut out of the file, so the test can never drift from the code the browser runs).
const fs = require('fs');
const path = require('path');
const src = fs.readFileSync(path.join(__dirname, '../../addons/ei_ui_theme/static/src/common/dmy_date.js'), 'utf8');
const body = src.slice(src.indexOf('const pad'), src.indexOf('export class')).replace(/export /g, '');
const { parseDmy, isoToDmy } = new Function(`${body}; return { parseDmy, isoToDmy };`)();
const today = new Date(2026, 11, 7);
const cases = [
  ['DEC07-016', '07/12/2026', '2026-12-07'], ['DEC07-017', '02/01/2027', '2027-01-02'], ['DEC07-018', '12/07/2026', '2026-07-12'],
  ['DEC07-019', '31/02/2027', null], ['DEC07-019', '29/02/2027', null], ['DEC07-019', '13/13/2026', null], ['DEC07-019', '00/12/2026', null],
  ['DEC07-020', '7/12', '2026-12-07'], ['DEC07-020', '7/12/26', '2026-12-07'], ['DEC07-020', '07122026', '2026-12-07'], ['DEC07-020', '0712', '2026-12-07'],
  ['DEC07-020', '7.12.2026', '2026-12-07'], ['DEC07-020', '7-12-2026', '2026-12-07'], ['DEC07-023', '2026-12-07', '2026-12-07'],
  ['DEC07-017', '29/02/2028', '2028-02-29'], ['DEC07-017', '31/12/2026', '2026-12-31'], ['DEC07-005', '', ''], ['DEC07-019', 'abc', null],
];
let fail = 0;
for (const [id, input, want] of cases) {
  const got = parseDmy(input, today);
  const ok = got === want;
  if (!ok) { fail += 1; }
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  ${id} "${input}" -> ${got === null ? 'refused' : got || '(empty)'}${ok ? '' : `  (expected ${want})`}`);
}
for (const [iso, want] of [['2026-12-07', '07/12/2026'], ['2027-01-02', '02/01/2027'], ['', '']]) {
  const ok = isoToDmy(iso) === want; if (!ok) { fail += 1; }
  console.log(`  ${ok ? 'PASS' : 'FAIL'}  DEC07-021 shown ${iso || '(empty)'} as ${isoToDmy(iso) || '(empty)'}`);
}
console.log(fail ? `${fail} failed` : `all ${cases.length + 3} passed`);
process.exit(fail ? 1 : 0);
