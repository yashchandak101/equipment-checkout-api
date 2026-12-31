// Takes a picture of every dashboard of a running copy: node dashboards.mjs [folder]
import { chromium } from "@playwright/test";

const folder = process.argv[2] ?? "test-results";
const browser = await chromium.launch({ channel: "chrome" });
const page = await browser.newPage({ viewport: { width: 1500, height: 1250 } });
for (const name of ["promises", "api", "tracking", "background"]) {
  await page.goto(`http://localhost:3001/d/${name}?kiosk&from=now-15m&to=now`);
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(3000);
  await page.screenshot({ path: `${folder}/dashboard-${name}.jpg`, type: "jpeg", quality: 70 });
}
await browser.close();
