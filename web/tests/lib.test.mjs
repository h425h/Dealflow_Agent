import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import test from "node:test";
import { dealView, memoPieces, openRow, parseCsv } from "../src/lib.ts";

const root = join(import.meta.dirname, "..", "..");
const demo = JSON.parse(readFileSync(join(root, "web/public/demo.json"), "utf8"));

test("quoted cells can hold commas, quotes and line breaks", () => {
  assert.deepEqual(parseCsv('a,b\r\n"x, ""y""","1\n2"\n'), [["a", "b"], ['x, "y"', "1\n2"]]);
});

test("every piece of evidence in the example opens the right customer's row", () => {
  let n = 0;
  for (const s of demo.report.ladder.steps) for (const i of s.items) for (const ref of i.evidence) {
    const row = Object.fromEntries(openRow(demo.files, ref).cells);
    assert.equal(row.customer, i.customer, ref);
    n++;
  }
  assert.ok(n > 10);
  assert.equal(openRow(demo.files, "company.json:1"), null);
  assert.equal(openRow(demo.files, "bank.csv:99999"), null);
});

test("price maths agrees with the Python engine", () => {
  const code = `
from decimal import Decimal as D
import json
from tieout.deal import price, fund_view
p = price(D(38000000), D(9500000), D(3989200), D(2669200))
f = fund_view(D(300000000), D(9500000), p.ownership, D("0.4"), D(10), D("0.33"))
print(json.dumps([float(p.ownership), float(p.multiple_claimed), float(p.multiple_paid), float(p.same_multiple_pre), float(f.exit_for_fund)]))`;
  const [own, claimed, paid, same, exit] = JSON.parse(execFileSync("python3", ["-c", code], { cwd: root }).toString());
  const v = dealView({ pre: 38e6, invest: 9.5e6, fund: 300e6, dilution: 0.4, share: 0.33 }, 3989200, 2669200);
  assert.ok(Math.abs(v.ownership * 100 - own) < 0.05 && Math.abs(v.onClaimed - claimed) < 0.05 && Math.abs(v.onPaid - paid) < 0.051);
  assert.ok(Math.abs(v.samePre - same) < 1 && Math.abs(v.exitNeeded - exit) < 1);
});

test("memo figures carry their source, definitions do not", () => {
  const p = memoPieces("**Paid: {{arr.paid}}.** {{drop.pilot.meaning}}", demo.report.facts);
  assert.equal(p.find((x) => x.source)?.text, demo.report.facts["arr.paid"].text);
  assert.equal(p.filter((x) => x.source).length, 1);
});
