import { expect, test } from "./session";

function day(daysAhead: number): string {
  const now = Date.now() + daysAhead * 24 * 60 * 60 * 1000;
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(now);
}

test("a whole shelf gets its prices at once @phone", async ({ demo: page }) => {
  await page.goto("/shop");
  await page.getByRole("link", { name: "Set prices for many at once" }).click();
  await expect(page.getByRole("heading", { name: "What isn't for rent yet" })).toBeVisible();

  await page.getByLabel("₹ a day for Audio mixer").fill("450");
  await page.keyboard.press("Enter");
  await expect(page.getByLabel("₹ a day for Boom pole")).toBeFocused();
  await page.keyboard.type("150");
  await page.getByLabel("₹ deposit for Boom pole").fill("lots");
  await expect(page.getByText("2 products are ready.")).toBeVisible();
  await page.getByRole("button", { name: "Put them in the shop" }).click();
  await expect(page.getByText("Enter an amount.")).toBeVisible();
  await expect(page.getByLabel("₹ deposit for Boom pole")).toBeFocused();
  await page.getByLabel("₹ deposit for Boom pole").fill("500");
  await page.getByRole("button", { name: "Put them in the shop" }).click();

  await expect(page.getByText("2 products are in your shop now.")).toBeVisible();
  const mixer = page.getByRole("row", { name: /Audio mixer/ });
  await expect(mixer).toContainText("₹450");
  await expect(mixer).toContainText("2 items");

  await page.getByRole("link", { name: "Visit the shop" }).click();
  await expect(page.getByRole("link", { name: "Boom pole" })).toBeVisible();
});

test("nobody comes on a day when the shop is closed", async ({ demo: page }) => {
  await page.goto("/shop");
  await page.getByRole("button", { name: "Shop settings" }).click();
  const settings = page.getByRole("dialog");
  await settings.getByLabel("Closed on").fill(day(9));
  await settings.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("The shop is open.", { exact: true })).toBeVisible();

  await page.getByRole("link", { name: "Visit the shop" }).click();
  await expect(page.getByText(/Closed on \d+ \w+\./)).toBeVisible();
  const shop = page.url().replace(/\?.*/, "");

  // The browser says it before anything is sent.
  await page.getByLabel("Pick up").fill(day(9));
  const problem = await page
    .getByLabel("Pick up")
    .evaluate((field: HTMLInputElement) => field.validationMessage);
  expect(problem).toContain("The shop is closed on");
  // Whoever comes on the day before can't bring it back on the next one.
  await page.getByLabel("Bring back").fill("");
  await page.getByLabel("Pick up").fill(day(8));
  await expect(page.getByLabel("Bring back")).toHaveValue(day(10));

  // An old link still has the closed day in it.
  await page.goto(`${shop}?from=${day(9)}&until=${day(10)}`);
  const problemOnPage = page.getByRole("main").getByRole("alert");
  await expect(problemOnPage).toContainText("The shop is closed on");

  // A rental can go past it.
  await page.goto(`${shop}?from=${day(8)}&until=${day(10)}`);
  await expect(page.getByRole("heading", { name: /^Free/ })).toBeVisible();
  await page.getByRole("link", { name: "Field recorder" }).click();
  await expect(page.getByRole("cell", { name: /closed$/ })).toHaveCount(1);
});
