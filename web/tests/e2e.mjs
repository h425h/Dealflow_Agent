// Drives the built site in a real browser under the production security headers.
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { chromium } from "playwright-core";

const web = join(import.meta.dirname, "..");
const demo = JSON.parse(readFileSync(join(web, "public/demo.json"), "utf8"));
const server = spawn("node", [join(web, "scripts/serve.mjs"), "4188"], { stdio: "ignore" });
await new Promise((r) => setTimeout(r, 700));
const browser = await chromium.launch({ channel: "chrome", args: ["--no-sandbox"] });
try {
  const page = await browser.newPage({ viewport: { width: 1360, height: 900 } });
  const trouble = [], elsewhere = [];
  page.on("pageerror", (e) => trouble.push(String(e)));
  page.on("console", (m) => m.type() === "error" && trouble.push(m.text()));
  page.on("request", (r) => { if (!r.url().startsWith("http://localhost:4188") && !/^(data|blob):/.test(r.url())) elsewhere.push(r.url()); });
  const posts = [];
  page.on("request", (r) => r.method() !== "GET" && posts.push(r.url()));

  await page.goto("http://localhost:4188/");
  await page.getByRole("heading", { level: 1 }).filter({ hasText: "Lintel reports" }).waitFor();
  await page.getByRole("button", { name: "Invoiced, overdue" }).click();
  await page.locator(".paper summary").first().click();
  assert.match(await page.locator(".paper .row").first().innerText(), /invoices\.csv, row \d+/);
  await page.getByLabel("Pre-money", { exact: true }).fill("20");
  assert.match(await page.locator(".results").innerText(), /5\.0x/);

  // The same files, chosen by hand, must give the same answer from Python running in the tab.
  const dir = mkdtempSync(join(tmpdir(), "tieout-"));
  await page.getByRole("button", { name: "Check your own files" }).click();
  assert.ok(await page.getByRole("button", { name: "Check these files" }).isDisabled());
  for (const name of ["contracts.csv", "invoices.csv", "bank.csv", "arr_schedule.csv"]) {
    writeFileSync(join(dir, name), demo.files[name]);
    await page.locator(`input[type=file][id$="${name}"]`).setInputFiles(join(dir, name));
  }
  await page.getByLabel("Company", { exact: true }).fill("Hand Check");
  await page.getByLabel("Reporting date").fill(demo.report.as_of);
  await page.getByLabel("ARR", { exact: true }).fill(String(demo.report.ladder.claimed));
  await page.getByRole("button", { name: "Check these files" }).click();
  // This room uses US dollars and we gave no rate, so it must say so and not guess.
  await page.locator(".upload .bad").filter({ hasText: "no exchange rate for USD" }).waitFor({ timeout: 60000 });
  await page.getByLabel(/Exchange rates/).fill("USD 1.5");
  await page.getByRole("button", { name: "Check these files" }).click();
  await page.getByRole("heading", { level: 1 }).filter({ hasText: "Hand Check reports" }).waitFor({ timeout: 60000 });
  const paid = Math.round(demo.report.ladder.paid).toLocaleString("en-AU");
  assert.equal((await page.locator(".sheet .last .num").innerText()).trim(), paid);

  // Dropping the whole folder at once works too.
  await page.getByRole("button", { name: "Check your own files" }).click();
  writeFileSync(join(dir, "company.json"), demo.files["company.json"].replace('"Lintel"', '"Dropped In"'));
  const all = [...["contracts.csv", "invoices.csv", "bank.csv", "arr_schedule.csv", "costs.csv"], "company.json"];
  writeFileSync(join(dir, "costs.csv"), demo.files["costs.csv"]);
  const texts = all.map((n) => [n, readFileSync(join(dir, n), "utf8")]);
  const drop = await page.evaluateHandle((t) => {
    const d = new DataTransfer();
    for (const [n, x] of t) d.items.add(new File([x], n));
    return d;
  }, texts);
  await page.locator(".upload fieldset").first().dispatchEvent("drop", { dataTransfer: drop });
  await page.getByRole("button", { name: "Check these files" }).click();
  await page.getByRole("heading", { level: 1 }).filter({ hasText: "Dropped In reports" }).waitFor({ timeout: 60000 });
  assert.equal((await page.locator(".sheet .last .num").innerText()).trim(), paid);

  for (const width of [360, 768]) {
    await page.setViewportSize({ width, height: 800 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `sideways scroll at ${width}`);
  }
  assert.deepEqual(trouble, []);
  assert.deepEqual(elsewhere, [], "the page contacted another site");
  assert.deepEqual(posts, [], "the page sent something");
  console.log("browser check passed");
} finally {
  await browser.close();
  server.kill();
}
