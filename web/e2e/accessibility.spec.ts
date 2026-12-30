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
  const paths = [
    "/board",
    "/equipment",
    "/check-outs",
    "/bookings",
    "/people",
    "/activity",
    "/labels",
  ];
  for (const path of [...paths, "/settings"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expectNoBarriers(page);
  }
});

test("dialogs have no barriers", async ({ demo: page }) => {
  await page.getByRole("button", { name: "Check out" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  // The fade has to finish first, or the colors are measured halfway.
  await page.waitForTimeout(400);
  await expectNoBarriers(page);
});
