import type { Page } from "@playwright/test";
import { expect, test } from "./session";

/** What the page says should be in the cash box, in rupees. */
async function inTheBox(page: Page): Promise<number> {
  const box = page.getByRole("region", { name: "Cash box" });
  const text = await box
    .getByText(/^₹[\d,]+$/)
    .first()
    .innerText();
  return Number(text.replace(/[₹,]/g, ""));
}

test("someone counts the cash in the evening, and some of it is missing @phone", async ({
  demo: page,
}) => {
  await page.goto("/money");
  const box = page.getByRole("region", { name: "Cash box" });
  await expect(box.getByText(/counted it .*, and ₹50 were missing\.$/)).toBeVisible();
  const expected = await inTheBox(page);

  await box.getByRole("button", { name: "Count it" }).click();
  const count = page.getByRole("dialog", { name: "Count the cash" });
  await expect(count.getByRole("button", { name: "Write it down" })).toBeDisabled();
  await count.getByLabel("₹500 notes").fill("10");
  await count.getByLabel("Coins, in rupees").fill(String(expected - 5000));
  await expect(count.getByText("That's exactly right.")).toBeVisible();
  await count.getByLabel("Coins, in rupees").fill(String(expected - 5020));
  await expect(count.getByText("so ₹20 are missing.")).toBeVisible();
  await count.getByLabel("Do you know why?").fill("Parking");
  await count.getByRole("button", { name: "Write it down" }).click();
  await expect(box.getByText(/and ₹20 were missing\.$/)).toBeVisible();
  expect(await inTheBox(page)).toBe(expected - 20);

  await box.getByRole("button", { name: "Take out or put in" }).click();
  const move = page.getByRole("dialog", { name: "Take cash out, or put some in" });
  await move.getByLabel("Amount, in rupees").fill("999999");
  await expect(move.getByText(/^There's only ₹/)).toBeVisible();
  await move.getByLabel("Amount, in rupees").fill("1000");
  await move.getByRole("button", { name: "Take ₹1,000 out" }).click();
  await expect(box.getByText("Taken out or put in")).toBeVisible();
  expect(await inTheBox(page)).toBe(expected - 1020);

  await page.getByRole("button", { name: "Cash box", exact: true }).click();
  const changes = page.getByRole("listitem").filter({ hasText: "In the box after that" });
  await expect(changes.nth(0)).toContainText("Taken to the bank");
  await expect(changes.nth(1)).toContainText("Parking");
});

test("someone pays while another one counts", async ({ demo: page }) => {
  await page.goto("/money");
  const expected = await inTheBox(page);
  const box = page.getByRole("region", { name: "Cash box" });
  await box.getByRole("button", { name: "Count it" }).click();
  const count = page.getByRole("dialog", { name: "Count the cash" });
  await count.getByLabel("Coins, in rupees").fill(String(expected));
  // A colleague puts some change in. This page doesn't know that yet.
  await page.route(
    "**/api/v1/money/cash/count/",
    async (route) => {
      await page.request.post("/api/v1/money/cash/move/", {
        data: { kind: "BANK", amount: 300_00 },
        headers: { Origin: new URL(page.url()).origin },
      });
      await route.continue();
    },
    { times: 1 },
  );
  await count.getByRole("button", { name: "Write it down" }).click();
  await expect(count.getByRole("alert")).toContainText("went in or out while you counted");
  // And now it does.
  await expect(count.getByText(/so ₹300 are missing\.$/)).toBeVisible();
});

test("the accountant gets a file for last month", async ({ demo: page }) => {
  await page.goto("/money");
  await page.getByRole("button", { name: "For your accountant" }).click();
  await expect(page.getByRole("row", { name: /^To declare/ })).toBeVisible();
  const month = await page.getByLabel("Month").locator("option:checked").innerText();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download for your accountant" }).click();
  expect((await download).suggestedFilename()).toBe(`GST ${month}.xlsx`);
});

test("a customer who cancels still gets their cash back", async ({ demo: page }) => {
  await page.goto("/rentals/new");
  await page.getByLabel("Find a product").fill("Field recorder");
  await page.getByRole("button", { name: "Add Field recorder" }).click();
  await page.getByLabel("Phone number").fill("98930 44558");
  await page.getByLabel("Name", { exact: true }).fill("Om Prakash");
  await page.getByRole("button", { name: /^Rent it, and take ₹/ }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  const cancel = page.getByRole("dialog", { name: "Cancel this rental?" });
  await cancel.getByRole("button", { name: "Later" }).click();
  await cancel.getByRole("button", { name: "Cancel the rental" }).click();
  await expect(page.getByText("You still have to give this back")).toBeVisible();

  await page.goto("/money");
  const waiting = page.getByRole("region", { name: "Still to give back" });
  await expect(waiting.getByRole("listitem")).toContainText("₹5,180");
  await waiting.getByRole("link", { name: "Om Prakash" }).click();
  await page.getByRole("button", { name: "Give it back" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "They have it" }).click();
  // Leaving the page at once would stop the request on its way.
  await expect(page.getByRole("button", { name: "Give it back" })).toHaveCount(0);
  await page.goto("/money");
  await expect(page.getByRole("region", { name: "Cash box" })).toBeVisible();
  await expect(waiting).toBeHidden();
});
