// Run with: node --test tests/comparacion_csv.test.cjs
const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {join} = require("node:path");
const vm = require("node:vm");

const html = readFileSync(join(__dirname, "../docs/index.html"), "utf8");
const code = html.match(/<script>([\s\S]*?)<\/script>/)[1]
  .replace(/\n    refresh\(\);\n    setInterval\(refresh, REFRESH_MS\);/, "");
const stamp = Date.parse("2026-12-14T19:05:00Z");
const cmp = {rows: [{term: "30D", tna: 28.7}, {term: "7D", tna: 25.8}]};
const market = {quality: "partial", as_of: {"30D": new Date(stamp).toISOString()},
  last_30d: 28.7, last_7d: 25.8, observed_terms: {"30D": 30, "7D": 7}};

function setup(demo = false) {
  const fields = new Map();
  const id = name => {
    if (!fields.has(name)) fields.set(name, {
      value: name === "cmpProfile" ? "gross" : "", checked: true, dataset: {},
      handlers: {}, addEventListener(event, cb) { this.handlers[event] = cb; },
    });
    return fields.get(name);
  };
  const files = [];
  let now = stamp;
  let blob;
  class Clock extends Date { static now() { return now; } }
  const context = vm.createContext({
    Date: Clock, Blob, setTimeout: f => f(), setInterval() {},
    URL: {createObjectURL(file) { blob = file; return "blob:mock"; }, revokeObjectURL() {}},
    document: {
      getElementById: id, addEventListener() {},
      body: {dataset: demo ? {demo: "synthetic"} : {}, appendChild() {}},
      createElement: () => ({click() { files.push({name: this.download, blob}); }, remove() {}}),
    },
    localStorage: {getItem: () => null, setItem() {}},
  });
  vm.runInContext(code, context);
  return {context, id, files, setNow(value) { now = value; }};
}

test("Exports only visible fresh rows and leaves missing metrics blank", async () => {
  const {context, id, files} = setup();
  context.renderComparison(cmp, market, false);
  assert.equal(id("cmpDownload").disabled, false);
  id("cmpDownload").handlers.click();
  assert.equal(files[0].name, "caucionar-comparacion.csv");
  const [, row, end] = (await files[0].blob.text()).split("\r\n");
  assert.equal(row, "Caución BYMA,30,28.70,2.36,,bruto,,,Lectura de mercado");
  assert.equal(end, "");
});

test("Rechecks freshness at click time and disables stale downloads", () => {
  const {context, id, files, setNow} = setup();
  context.renderComparison(cmp, market, false);
  setNow(stamp + 25 * 60 * 1000);
  id("cmpDownload").handlers.click();
  assert.equal(files.length, 0);
  assert.equal(id("cmpDownload").disabled, true);
});

test("Uses the synthetic clock and exports the displayed net estimate without fee inputs", async () => {
  const {context, id, files, setNow} = setup(true);
  setNow(Date.parse("2026-12-19T12:00:00Z")); // Actual wall clock: Saturday.
  context.renderFreshness({comparison: cmp, kpis: {...market, checked_at: new Date(stamp).toISOString()}});
  id("cmpProfile").value = "custom";
  id("cmpProfile").handlers.change();
  assert.equal(id("cmpDownload").disabled, true); // Missing cost inputs.
  id("cmpFee").value = "0,60";
  id("cmpMarket").value = "0,03";
  id("cmpVat").value = "10";
  id("cmpVat").handlers.change();
  assert.match(id("cmpBox").innerHTML, /2\.29%/);
  id("cmpDownload").handlers.click();
  assert.equal(files[0].name, "caucionar-comparacion-demo.csv");
  assert.match(await files[0].blob.text(), /Caución BYMA,30,28\.70,2\.36,2\.29,neto,,,DEMO: datos sintéticos/);
});
