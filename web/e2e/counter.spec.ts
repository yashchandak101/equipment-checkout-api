import type { Page } from "@playwright/test";
import { handOverWithPapers } from "./papers";
import { addItem, expect, test } from "./session";

/** A product with one item of its own. Nobody sees it in the shop, but staff can rent it out. */
async function addProduct(page: Page, name: string): Promise<string> {
  const tag = await addItem(page);
  await page.goto("/shop");
  await page.getByRole("button", { name: "Add a product" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a product" });
  await dialog.getByLabel("Name").fill(name);
  await dialog.getByLabel("Category").selectOption("Drones");
  await dialog.getByLabel("₹ a day").fill("1000");
  await dialog.getByLabel("₹ deposit").fill("5000");
  await dialog.getByRole("button", { name: "Add it" }).click();
  await page.getByRole("button", { name: `Choose items of ${name}` }).click();
  const items = page.getByRole("dialog", { name: `Items of ${name}` });
  await items.getByLabel("Search items").fill(tag);
  await items.getByRole("checkbox", { name: new RegExp(tag) }).check();
  await items.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("button", { name: `1 item of ${name}` })).toBeVisible();
  return tag;
}

test("someone walks in, pays a part in cash, and keeps it longer @phone", async ({
  demo: page,
}) => {
  const tag = await addProduct(page, "Counter drone");
  await page.goto("/rentals");
  await page.getByRole("link", { name: "New rental" }).click();
  // A scanner types the tag and presses Enter, before the server has answered. Twice is once.
  for (let time = 0; time < 2; time++) {
    await page.getByLabel("Find a product").fill(tag);
    await page.getByLabel("Find a product").press("Enter");
  }
  const bill = page.getByRole("region", { name: "Price and payment" });
  await expect(bill.getByText("Counter drone")).toBeVisible();
  await page.getByLabel("Phone number").fill("98930 44556");
  await page.getByLabel("Name", { exact: true }).fill("Ravi Patidar");
  await page.getByLabel("Discount, in rupees").fill("200");
  // Two days, 200 less, 18% GST, and the deposit.
  await page.getByRole("button", { name: "All ₹7,124" }).click();
  await page.getByRole("button", { name: "A part" }).click();
  await page.getByLabel("Amount, in rupees").fill("3000");
  await page.getByRole("button", { name: "Rent it, and take ₹3,000" }).click();
  await expect(page.getByRole("heading", { name: "Ravi Patidar" })).toBeVisible();

  await page.getByRole("button", { name: "Hand over" }).click();
  const handOver = page.getByRole("dialog", { name: "Hand over to Ravi Patidar" });
  await expect(handOver.getByText("₹4,124 is still open.")).toBeVisible();
  await expect(handOver.getByRole("button", { name: "Next" })).toBeDisabled();
  await handOver.getByRole("button", { name: "Not now" }).click();

  await page.getByRole("button", { name: "Take a payment" }).click();
  const payment = page.getByRole("dialog", { name: "Ravi Patidar pays" });
  await payment.getByRole("button", { name: "UPI" }).click();
  await expect(payment.getByRole("img", { name: "UPI code for ₹4,124" })).toBeVisible();
  await payment.getByRole("button", { name: "I have ₹4,124" }).click();
  await expect(page.getByText("Everything is paid.")).toBeVisible();
  await page.getByRole("button", { name: "Hand over" }).click();
  await handOverWithPapers(page, "Ravi Patidar");
  await expect(page.getByText("With the customer")).toBeVisible();

  await page.getByRole("button", { name: "Keep it longer" }).click();
  const longer = page.getByRole("dialog", { name: "Keep it longer" });
  await expect(longer.getByText("₹1,180")).toBeVisible();
  await longer.getByRole("button", { name: "They can keep it" }).click();
  await expect(page.getByText("Still open")).toBeVisible();

  await page.getByRole("button", { name: "Return" }).click();
  const giveBack = page.getByRole("dialog", { name: `Return ${tag}` });
  await giveBack.getByRole("button", { name: "Return" }).click();
  await page.getByRole("button", { name: "Check and close" }).click();
  const close = page.getByRole("dialog", { name: "Is everything in order?" });
  // The deposit pays for the extra day.
  await close.getByRole("button", { name: "Cash" }).click();
  await close.getByRole("button", { name: "Close and pay back ₹3,820" }).click();
  await expect(page.getByText("Closed", { exact: true })).toBeVisible();
});

test("someone who came before is known by their phone number", async ({ demo: page }) => {
  await page.goto("/customers");
  await page.getByLabel("Search customers").fill("rahul");
  await page.getByRole("link", { name: "Rahul Verma" }).click();
  await expect(page.getByRole("heading", { name: "Rahul Verma" })).toBeVisible();
  await expect(page.getByText(/open$/)).toBeVisible();
  const phone = await page.getByRole("link", { name: /^\+91/ }).innerText();
  await page.getByRole("button", { name: "Change" }).click();
  const dialog = page.getByRole("dialog", { name: "Change Rahul Verma" });
  await dialog.getByLabel("Note").fill("Always wants the small lens cloth");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Saved Rahul Verma.")).toBeVisible();

  await page.goto("/rentals/new");
  await page.getByLabel("Phone number").fill(phone.slice(-5));
  await page.getByRole("button", { name: /^Rahul Verma/ }).click();
  await expect(page.getByText("Always wants the small lens cloth")).toBeVisible();
  await page.getByRole("button", { name: "Someone else", exact: true }).click();
  await expect(page.getByLabel("Name", { exact: true })).toBeVisible();
});

test("a payment that was a mistake stays in the books", async ({ demo: page }) => {
  await page.goto("/rentals");
  await page.getByRole("button", { name: "Not paid" }).click();
  await page.getByRole("link", { name: "Rahul Verma" }).click();
  await page.getByRole("button", { name: "That was a mistake" }).click();
  await expect(page.getByText("Undid that payment. The books show both.")).toBeVisible();
  await expect(page.getByText("That was a mistake")).toBeVisible();
  await page.goto("/activity");
  await expect(page.getByText(/undid a payment of ₹6,000 for rental/)).toBeVisible();
});
