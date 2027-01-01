import { readFile } from "node:fs/promises";
import { expect, seeAs, test } from "./session";

test("the reports say what gets used and what comes back late", async ({ demo: page }) => {
  await page.goto("/board");
  await page.getByRole("link", { name: "Reports" }).click();
  await expect(page.getByRole("heading", { name: "Reports", level: 1 })).toBeVisible();

  // The newest month first, and then back with the arrow keys.
  const months = page.getByRole("figure").filter({ hasText: "Brought back late" });
  await months.getByRole("button").last().focus();
  await page.keyboard.press("ArrowLeft");
  await expect(months.locator(":focus")).toHaveAccessibleName(/^\w+ 202\d: \d+% late: \d+ of \d+$/);

  const used = page.getByRole("heading", { name: "What gets used" }).locator("..");
  const before = await used.innerText();
  await page.getByRole("button", { name: "30 days" }).click();
  await expect(used).not.toHaveText(before, { useInnerText: true });
  await expect(used).toContainText("Cameras");

  await page.getByRole("button", { name: /^Show all \d+ products$/ }).click();
  await expect(page.getByRole("row", { name: /Mapping drone/ })).toContainText("₹24,000");
});

test("the numbers come as an Excel file too @phone", async ({ demo: page }) => {
  await page.goto("/reports");
  await page.getByRole("button", { name: "12 months" }).click();
  const saved = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download as Excel" }).click();
  const file = await saved;
  expect(file.suggestedFilename()).toMatch(/^Kitroom 20\d\d-\d\d-\d\d, 365 days\.xlsx$/);
  // Excel files are zip files, and those begin with the letters PK.
  expect((await readFile(await file.path())).subarray(0, 2).toString()).toBe("PK");
  await expect(page).toHaveURL(/\/reports$/);
});

test("members don't get to see them", async ({ demo: page }) => {
  await seeAs(page, /Asha/);
  await expect(page.getByRole("link", { name: "Board" })).toBeVisible();
  await expect(page.getByRole("link", { name: "Reports" })).toHaveCount(0);
  await page.goto("/reports");
  await expect(page.getByRole("heading", { level: 1 })).not.toHaveText("Reports");
});
