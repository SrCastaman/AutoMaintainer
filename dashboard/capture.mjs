import { readFileSync } from "node:fs";
const httpCredentials = { username: "am", password: readFileSync(0, "utf8") };
import { chromium } from "playwright-core";
const browser = await chromium.launch({ channel: "msedge", headless: true });
try {
  const page = await browser.newPage({
    httpCredentials,
    viewport: { width: 1280, height: 940 },
    locale: "en-US",
    timezoneId: "UTC",
  });
  for (let i = 0; i < 40; i++) {
    try {
      await page.goto("http://127.0.0.1:" + Number(process.argv[2]));
      break;
    } catch {
      await page.waitForTimeout(500);
    }
  }
  await page.getByText("All runs · 5").waitFor();
  await page.getByText("10/20", { exact: true }).waitFor();
  await page.getByText("POLICY_CHECK", { exact: true }).first().waitFor();
  await page.screenshot({ path: "docs/monitor.png", fullPage: true });
  await page.getByText("Approvals · 1").click();
  await page.getByText(/Human review/).waitFor();
  await page.screenshot({ path: "docs/approval.png", fullPage: true });
} finally {
  await browser.close();
}
