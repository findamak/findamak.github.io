const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(require('node:path').join(__dirname, '../btci.html'), 'utf8');
const script = html.match(/<script>([\s\S]*?)<\/script>/)[1];
const elements = {};
const context = { Intl, document: { getElementById(id) { return elements[id] ||= {}; } }, fetch() { return new Promise(() => {}); } };
vm.createContext(context);
vm.runInContext(script, context);
vm.runInContext(`renderDistributionTable({ distributions: [
  {date:'2026-11-02', price_date:'2026-10-30', monthly_distribution_pct:1, etf:'BTCI', distribution:1.23456, close:42.12, annualized_distribution_pct:12},
  {date:'2026-11-02', price_date:'2026-10-30', monthly_distribution_pct:1, etf:'BITO', distribution:0.5, close:12, annualized_distribution_pct:12}
] })`, context);
assert.match(elements.distributionTable.innerHTML, /<td>\$1\.2346<\/td>/);
assert.match(elements.distributionTable.innerHTML, /<td>\$0\.5000<\/td>/);
assert.match(elements.distributionTable.innerHTML, /<td>\$42\.12<\/td>/);
assert.match(elements.distributionTable.innerHTML, /<td>\$12\.00<\/td>/);
assert.match(html, /<th>Ex-dividend date<\/th>/);
assert.match(html, /<th>Price date<\/th>/);
for (const ticker of ['BTCI', 'BITO']) {
  assert.ok(elements.distributionTable.innerHTML.includes(`<tr data-etf="${ticker}">`));
  assert.ok(html.includes(`#distributionTable tr[data-etf="${ticker}"]`));
}
assert.equal(html.includes('<th>Monthly distribution yield</th>'), false);
assert.match(elements.distributionTable.innerHTML, /30 Oct 2026/);
assert.doesNotMatch(elements.distributionTable.innerHTML, /[+]1\.00%/);
assert.equal((elements.distributionTable.innerHTML.match(/<td[ >]/g) || []).length, 12);
context.data = {distributions:[{etf:'BITO',date:'2026-12-23',price_date:'2026-12-22',distribution:0.031322,source:'ProShares',close:12.45,annualized_distribution_pct:3.02}]};
vm.runInContext('renderDistributionTable(data)', context);
assert.match(elements.distributionTable.innerHTML, /ProShares/);
assert.ok(elements.distributionTable.innerHTML.includes('$0.031322'));
vm.runInContext('renderDistributionTable({distributions:[]})', context);
assert.match(elements.distributionTable.innerHTML, /colspan="6"/);
console.log('PASS: distribution precision, pricing date, six-column layout and empty state.');
