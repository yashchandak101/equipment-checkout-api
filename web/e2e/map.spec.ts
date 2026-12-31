import type { Page } from "@playwright/test";
import { addItem, expect, test } from "./session";

test.beforeEach(async ({ demo: page }) => {
  const me = await (await page.request.get("/api/v1/me/")).json();
  test.skip(!me.has_tracking, "This installation can't follow trackers. Start it with full.env.");
});

/** Says where something is, the way that a tracker does. */
async function report(page: Page, address: string, key: string, lat: number, lon: number) {
  const at = new Date().toISOString();
  await expect(async () => {
    const answer = await page.request.post(address, {
      headers: { Authorization: `Bearer ${key}` },
      data: { positions: [{ at, lat, lon, battery: 80 }] },
    });
    // A gateway hears about a new tracker within seconds.
    expect(answer.status()).toBe(202);
  }).toPass({ timeout: 20_000 });
}

test("a tracker on an item shows where it is, and warns when nobody checked it out", async ({
  demo: page,
}) => {
  const tag = await addItem(page);
  await page.getByLabel("Search").fill(tag);
  await page.getByRole("link", { name: tag }).click();
  await page.getByRole("button", { name: "Put a tracker on it" }).click();
  const dialog = page.getByRole("dialog", { name: "The tracker's key" });
  const key = await dialog.getByLabel("The key").inputValue();
  const [address = ""] = (await dialog.locator("pre").innerText()).match(/http\S+/) ?? [];
  await dialog.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText("It hasn't said anything yet.")).toBeVisible();

  await page.goto("/map");
  await expect(page.getByRole("heading", { name: "Away" })).toBeVisible();
  // From the gateway through Kafka and PostgreSQL to this page, which nobody reloads.
  await report(page, address, key, 22.72, 75.86);
  const pin = page.getByRole("button", { name: new RegExp(`^${tag}`) });
  await expect(pin.first()).toBeVisible({ timeout: 20_000 });

  // Once can be a mistake. The second time, it's an alert.
  await report(page, address, key, 22.721, 75.861);
  const alerts = page.getByRole("region", { name: "Needs a look" });
  const mine = alerts.getByRole("listitem").filter({ hasText: tag });
  await expect(mine).toContainText("nobody checked it out", { timeout: 20_000 });
  await mine.getByRole("button", { name: "I'll look into it" }).click();
  await expect(mine).toContainText("You're looking into it.");
});

test("the demo's vans leave a trail @phone", async ({ demo: page }) => {
  await page.goto("/map");
  const away = page.getByRole("region", { name: "Away" });
  await away.getByRole("button", { name: /^VEH/ }).first().click({ timeout: 30_000 });
  const card = page.getByRole("region", { name: /van|car/ });
  await expect(card).toContainText(/has it\./);
  await expect(card.getByText(/^[\d.]+ km$/)).toBeVisible();
  await card.getByRole("slider").press("PageDown");
  // It says when that was, in the company's time zone.
  await expect(card).toContainText(/\d{1,2}:\d{2} (am|pm)/);
});

test("places can be drawn, moved and removed", async ({ demo: page }) => {
  await page.goto("/map");
  await page.getByRole("button", { name: "Add a place" }).click();
  await page.getByLabel("Name").fill("Film set");
  await page.getByLabel("Coordinates of the middle").fill("22.80000, 75.90000");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved Film set.")).toBeVisible();

  await page.getByRole("button", { name: "Edit Film set" }).click();
  await expect(page.getByLabel("Coordinates of the middle")).toHaveValue("22.80000, 75.90000");
  await page.getByRole("group", { name: /^Map/ }).press("ArrowRight");
  await expect(page.getByLabel("Coordinates of the middle")).not.toHaveValue(/75\.90000$/);
  await page.getByRole("button", { name: "Remove" }).click();
  await expect(page.getByText("Removed Film set.")).toBeVisible();
});
