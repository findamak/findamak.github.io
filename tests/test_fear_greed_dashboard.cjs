const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const html = fs.readFileSync(`${__dirname}/../dashboard.html`, 'utf8');
assert.equal((html.match(/class="price-card\b/g)||[]).length, 3);
assert.doesNotMatch(html, /cfgi|btc-fg|eth-fg/i);
const nodes = {};
for (const [, id] of html.matchAll(/id="(cmc-[^"]+)"/g)) nodes[id] = {style:{setProperty(){}}};
const ctx = {document:{getElementById:id=>nodes[id]}};
vm.runInNewContext(html.slice(html.indexOf('const FEAR_GREED_URL'), html.indexOf('// Initial fetch',html.indexOf('const FEAR_GREED_URL'))), ctx);
const data = JSON.parse(fs.readFileSync(`${__dirname}/../fear-greed.json`));
data.now.timestamp = Math.floor(Date.now()/1000);
ctx.renderCMC(data);
for(const key of ['now','yesterday','lastWeek','lastMonth','yearlyHigh','yearlyLow']) {
    assert.equal(String(nodes['cmc-'+key].textContent), String(data[key].score));
}
assert.match(nodes['cmc-yearlyLow-date'].textContent, /20[0-9]{2}/);
data.now.timestamp -= 172800;
ctx.renderCMC(data);
assert.match(nodes['cmc-updated'].textContent, /Stale/);
ctx.renderCMC(null);
assert.match(nodes['cmc-updated'].textContent, /unavailable/);
assert.equal(nodes['cmc-now'].textContent, '--');
console.log('CMC card tests passed');
