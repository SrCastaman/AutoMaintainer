import { readFileSync } from "node:fs";
const httpCredentials = { username: "am", password: readFileSync(0, "utf8") };
import { chromium } from "playwright-core";
import assert from "node:assert/strict";
import { pathToFileURL } from "node:url";
const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  const p = await browser.newPage({ httpCredentials });
  p.setDefaultTimeout(8000);
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  const url = process.argv[2];
  for (let i = 0; i < 30; i++) {
    try {
      await p.goto(url);
      break;
    } catch {
      await p.waitForTimeout(500);
    }
  }
  await p.getByText("10/20", { exact: true }).waitFor();
  await p.getByText("Approvals · 1").click();
  await p.getByText(/Human review/).waitFor();
  assert.equal(await p.locator("img").count(), 0);
  await p.getByText("Active · 1").click();
  p.once("dialog", (d) => d.accept());
  await p.getByText("Request cancellation").click();
  await p.getByText(/Cancellation requested for/).waitFor();
  await p.getByRole("heading", { name: "Cancellation requested" }).waitFor();
  await p.setViewportSize({ width: 375, height: 800 });
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  await p.goto(pathToFileURL("../arquitectura.html").href);
  await p.locator("#panel").waitFor({ state: "attached" });
  for (const index of [0, 1]) {
    await p.locator("#vista15").selectOption({ index });
    await p.locator("#foto15").scrollIntoViewIfNeeded();
    await p.locator("#foto15").evaluate((img) => img.decode());
    assert.match(
      await p.locator("#zoom15").getAttribute("href"),
      index ? /approval.png$/ : /monitor.png$/,
    );
  }
  const score = p.locator("#total16");
  assert.match(await score.textContent(), /0,4700$/);
  await p.locator("#lex16").press("End");
  await p.locator("#sem16").press("Home");
  assert.match(await score.textContent(), /0,1000$/);
  for (const [index, expected] of [
    "WAITING_FOR_APPROVAL",
    "WAITING_FOR_APPROVAL",
    "401",
    "INFRA_ERROR",
    "REJECTED",
  ].entries()) {
    await p.locator("#caso17").selectOption({ index });
    assert(
      (await p.locator("#respuesta17").textContent()).startsWith(expected),
    );
  }
  for (const [index, expected] of [
    "Dependencias",
    "Gitleaks",
    "Bandit",
    "CodeQL",
    "CycloneDX",
  ].entries()) {
    await p.locator("#caso18").selectOption({ index });
    assert(
      (await p.locator("#respuesta18").textContent()).startsWith(expected),
    );
  }
  const popup = p.waitForEvent("popup");
  await p.locator("#panel a").evaluate((a, url) => (a.href = url), url);
  await p.locator("#panel a").click();
  const monitor = await popup;
  await monitor.getByText("10/20", { exact: true }).waitFor();
  assert.deepEqual(errors, []);
  console.log("Edge smoke passed");
} finally {
  await browser.close();
}
