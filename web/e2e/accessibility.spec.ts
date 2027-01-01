import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { expect, test } from "./session";

async function expectNoBarriers(page: Page): Promise<void> {
  // That rule wants the letters on a tag, such as "AM", in the item's name. But they stand for
  // a person, and the name has that person in full.
  const axe = new AxeBuilder({ page }).disableRules("label-content-name-mismatch");
  const { violations } = await axe.analyze();
  const found = violations.map(({ id, nodes }) => `${id}: ${nodes[0]?.html}`);
  expect(found).toEqual([]);
}

for (const path of ["/", "/sign-in", "/sign-up"]) {
  test(`${path} has no barriers @phone`, async ({ page }) => {
    await page.goto(path);
    await expectNoBarriers(page);
  });
}

test("the pages behind the sign-in have no barriers @phone", async ({ demo: page }) => {
  test.slow(); // There are many of them.
  const paths = [
    "/board",
    "/board/storeroom",
    "/equipment",
    "/check-outs",
    "/bookings",
    "/people",
    "/activity",
    "/labels",
    "/rentals",
    "/shop",
    "/money",
    "/map",
    "/reports",
    "/check-outs?show=risky",
    "/manuals?q=battery",
  ];
  for (const path of [...paths, "/settings"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expectNoBarriers(page);
  }
});

test("an answer has no barriers @phone", async ({ demo: page }) => {
  await page.goto("/ask");
  await expectNoBarriers(page);
  await page.getByRole("button", { name: "Book a drone for Friday" }).click();
  // The workers may still be busy with the new demo.
  await expect(page.getByRole("button", { name: "Do it" })).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("Press the button")).toBeVisible();
  await expectNoBarriers(page);
});

test("a shop has no barriers for its customers @phone", async ({ demo: page }) => {
  await page.goto("/rentals");
  await page.getByRole("link", { name: "Ananya Bose" }).click();
  const rental = page.getByRole("link", { name: "See what the customer sees" });
  const invoice = page.getByRole("link", { name: /^Invoice/ });
  const paths = [await rental.getAttribute("href"), await invoice.getAttribute("href")];
  await page.goto("/shop");
  const shop = await page.getByRole("link", { name: "Visit the shop" }).getAttribute("href");
  const inTwoDays = new Date(Date.now() + 2 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  const days = `?from=${inTwoDays}&until=${inTwoDays}`;
  for (const path of [...paths, shop, `${shop}${days}`, `${shop}/canon-c70${days}`]) {
    await page.goto(path ?? "");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expectNoBarriers(page);
  }
  await page.getByRole("button", { name: "Add Canon C70" }).click();
  await page.getByRole("link", { name: "Rent 1 item" }).click();
  await expect(page.getByRole("button", { name: /^Continue to pay ₹/ })).toBeVisible();
  await expectNoBarriers(page);
});

test("dialogs have no barriers", async ({ demo: page }) => {
  await page.getByRole("button", { name: "Check out" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  // The fade has to finish first, or the colors are measured halfway.
  await page.waitForTimeout(400);
  await expectNoBarriers(page);
  await page.keyboard.press("Escape");
  await page.getByRole("button", { name: "Find anything" }).click();
  await page.getByRole("combobox").fill("drone");
  await expect(page.getByRole("option").first()).toBeVisible();
  await expectNoBarriers(page);
});
