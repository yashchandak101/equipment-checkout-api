import type { Page } from "@playwright/test";
import { expectNoBarriers } from "./barriers";
import { checkId, drawSignature, handOverWithPapers } from "./papers";
import { ONE_RED_DOT } from "./pictures";
import { expect, test } from "./session";

/** In every demo, she comes tomorrow for a camera. */
async function openRental(page: Page, customer = "Kavya Menon") {
  await page.goto("/rentals");
  await page.getByRole("link", { name: customer }).first().click();
  await expect(page.getByRole("heading", { level: 1, name: customer })).toBeVisible();
}

test("a customer signs at home, and nobody waits at the counter", async ({
  demo: page,
  browser,
}) => {
  await openRental(page);
  const address = await page
    .getByRole("link", { name: "See what the customer sees" })
    .getAttribute("href");

  const customer = await (
    await browser.newContext({ viewport: { width: 390, height: 844 } })
  ).newPage();
  await customer.goto(address ?? "");
  await customer.getByRole("link", { name: "Sign the agreement" }).click();
  await expect(customer.getByText("With 2 batteries, Charger, Handle and Body cap")).toBeVisible();
  await expectNoBarriers(customer);
  await expect(customer.getByRole("button", { name: "Sign it" })).toBeDisabled();
  await drawSignature(customer);
  await customer.getByRole("button", { name: "Sign it" }).click();
  await expect(customer).toHaveURL(address ?? "");
  await expect(customer.getByRole("link", { name: "Sign the agreement" })).toHaveCount(0);
  await customer.getByRole("link", { name: "What you signed" }).click();
  await expect(customer.getByText(/^Signed by Kavya Menon on .* on their own page$/)).toBeVisible();
  await expect(customer.getByRole("img", { name: "Signature of Kavya Menon" })).toBeVisible();
  await expectNoBarriers(customer);

  // The shop's page hears about it by itself.
  await expect(page.getByText(/signed by Kavya Menon .* on their own page/)).toBeVisible({
    timeout: 15_000,
  });
  await page.getByRole("button", { name: "Hand over" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Next" }).click();
  await checkId(page, "Kavya Menon");
  await expect(page.getByText("With the customer")).toBeVisible();
  await expect(page.getByText("Driving licence ending in 4821, seen by Meera Iyer")).toBeVisible();
});

test("what didn't come back is on the bill", async ({ demo: page }) => {
  await openRental(page);
  await page.getByRole("button", { name: "Hand over" }).click();
  const items = page.getByRole("dialog");
  // A typo shows up before anyone signs for it.
  await items.getByLabel("Sony FX3", { exact: true }).fill("CAM-999");
  await items.getByRole("button", { name: "Next" }).click();
  await expect(items.getByText("There's no item with the tag CAM-999.")).toBeVisible();
  await items.getByLabel("Sony FX3", { exact: true }).fill("cam-008");
  await items.getByLabel("Handle").uncheck();
  await handOverWithPapers(page, "Kavya Menon");
  await expect(page.getByText("With 2 batteries, Charger and Body cap")).toBeVisible();

  await page.getByRole("button", { name: "Return" }).click();
  const giveBack = page.getByRole("dialog");
  await giveBack.getByLabel("Charger").uncheck();
  await expect(giveBack.getByText("Missing: Charger.")).toBeVisible();
  await giveBack.getByRole("button", { name: "Return" }).click();
  await expect(page.getByText("Missing: Charger", { exact: true })).toBeVisible();

  await page.getByRole("button", { name: "Check and close" }).click();
  const close = page.getByRole("dialog", { name: "Is everything in order?" });
  await expect(close.getByText(/^Missing: Charger of CAM-/)).toBeVisible();
  await close.getByLabel("Damage and missing things, in rupees").fill("4500");
  await close.getByRole("button", { name: "Close and pay back ₹25,500" }).click();
  await expect(page.getByText("Closed", { exact: true })).toBeVisible();
});

test("the history says who opened the photo of an ID", async ({ demo: page }) => {
  await openRental(page);
  await page.getByRole("link", { name: "Kavya Menon" }).first().click();
  await page.getByRole("button", { name: "Check their ID" }).click();
  const check = page.getByRole("dialog", { name: "Check the ID of Kavya Menon" });
  await check.getByLabel("What they showed you").selectOption("Passport");
  await check.getByLabel("Last four characters").fill("77k2");
  await check.getByLabel("Add photos").setInputFiles({
    name: "passport.png",
    mimeType: "image/png",
    buffer: Buffer.from(ONE_RED_DOT, "base64"),
  });
  await expectNoBarriers(page);
  await check.getByRole("button", { name: "It's them" }).click();
  await expect(page.getByText("Passport ending in 77K2")).toBeVisible();

  // A worker makes a smaller copy first.
  const photo = page.getByRole("dialog").locator("img");
  await expect(async () => {
    await page.getByRole("button", { name: "Open the photos" }).click();
    await expect(photo).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20_000 });
  await expect(page.getByText("The history says that you opened this.")).toBeVisible();
  await page.keyboard.press("Escape");

  await page.goto("/activity");
  await expect(page.getByText(/opened the photo of Kavya Menon's ID/).first()).toBeVisible();
  await page.goBack();
  await page.getByRole("button", { name: "Erase it" }).click();
  await expect(page.getByText("Nobody has looked at it yet.")).toBeVisible();
});

test("the shop decides what it wants from customers", async ({ demo: page }) => {
  await page.goto("/shop");
  await page.getByRole("button", { name: "Agreement and ID" }).click();
  const papers = page.getByRole("dialog", { name: "Before customers get anything" });
  await expectNoBarriers(page);
  await papers.getByLabel(/Someone looks at their ID/).uncheck();
  await papers.getByLabel(/They sign an agreement/).uncheck();
  await papers.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved what customers need.")).toBeVisible();

  await openRental(page);
  await page.getByRole("button", { name: "Hand over" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "They have it" }).click();
  await expect(page.getByText("With the customer")).toBeVisible();
});
