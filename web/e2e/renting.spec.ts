import type { Page } from "@playwright/test";
import { handOverWithPapers } from "./papers";
import { addItem, expect, holdPrograms, secondScreen, test } from "./session";

/** Shops think in days of their own time zone, and demo companies are in India. */
function day(daysAhead: number): string {
  const india = Date.now() + 5.5 * 60 * 60 * 1000;
  return new Date(india + daysAhead * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
}

/** A product with one new item, so nobody has booked it yet. Gives back the shop's address. */
async function addProduct(page: Page, name: string): Promise<{ shop: string; tag: string }> {
  const tag = await addItem(page);
  await page.goto("/shop");
  await page.getByRole("button", { name: "Add a product" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a product" });
  await dialog.getByLabel("Name").fill(name);
  await dialog.getByLabel("Category").selectOption("Drones");
  await dialog.getByLabel("₹ a day").fill("1,000");
  await dialog.getByLabel("₹ deposit").fill("5000");
  await dialog.getByRole("button", { name: "Add it" }).click();
  await expect(page.getByText(`Added ${name}.`)).toBeVisible();

  await page.getByRole("button", { name: `Choose items of ${name}` }).click();
  const items = page.getByRole("dialog", { name: `Items of ${name}` });
  await items.getByLabel("Search items").fill(tag);
  await items.getByRole("checkbox", { name: new RegExp(tag) }).check();
  await items.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("button", { name: `1 item of ${name}` })).toBeVisible();
  const shop = await page.getByRole("link", { name: "Visit the shop" }).getAttribute("href");
  return { shop: shop ?? "", tag };
}

async function rent(page: Page, shop: string, name: string, from: number, until: number) {
  await page.goto(shop);
  await page.getByLabel("Pick up").fill(day(from));
  await page.getByLabel("Bring back").fill(day(until));
  await page.getByLabel("Looking for").fill(name);
  await page.getByRole("button", { name: "Show what's free" }).click();
  await page.getByRole("link", { name }).click();
  await page.getByRole("button", { name: `Add ${name}` }).click();
  await page.getByRole("link", { name: "Rent 1 item" }).click();
  await page.getByLabel("Your name").fill("Ishaan Rao");
  await page.getByLabel("Phone").fill("+91 98260 12345");
  await page.getByLabel("Email").fill("ishaan@example.com");
  await page.getByLabel("Address").fill("4 Race Course Road, Indore");
  await page.getByRole("button", { name: /^Continue to pay ₹/ }).click();
  await expect(page.getByRole("heading", { name: "The practice bank" })).toBeVisible();
}

test("a customer rents, pays, picks up and gets the deposit back @phone", async ({
  demo: page,
  browser,
}) => {
  const { shop, tag } = await addProduct(page, "Test drone");
  const customer = await (await browser.newContext()).newPage();
  // Not from today, because the demo's shop is closed after seven in the evening.
  await rent(customer, shop, "Test drone", 1, 2);
  // Two days and 18% GST, and the deposit.
  await customer.getByRole("button", { name: "Pay ₹7,360" }).click();
  await expect(customer.getByRole("heading", { name: "It's yours" })).toBeVisible();

  await page.goto("/rentals");
  await page.getByRole("link", { name: "Ishaan Rao" }).click();
  await page.getByRole("button", { name: "Hand over" }).click();
  const handOver = page.getByRole("dialog", { name: "Hand over to Ishaan Rao" });
  await expect(handOver.getByLabel("Test drone")).toHaveValue(tag);
  await handOverWithPapers(page, "Ishaan Rao");
  await expect(page.getByText("With the customer")).toBeVisible();
  await customer.reload();
  await expect(customer.getByRole("heading", { name: "Have fun with it" })).toBeVisible();

  await page.getByRole("button", { name: "Return" }).click();
  const giveBack = page.getByRole("dialog", { name: `Return ${tag}` });
  await giveBack.getByRole("button", { name: "Return" }).click();
  await page.getByRole("button", { name: "Check and close" }).click();
  const close = page.getByRole("dialog", { name: "Is everything in order?" });
  await close.getByLabel("Damage and missing things, in rupees").fill("1,250.50");
  await close.getByRole("button", { name: "Close and pay back ₹3,749.50" }).click();
  await expect(page.getByText("Closed", { exact: true })).toBeVisible();

  await customer.reload();
  await expect(customer.getByRole("heading", { name: "All done" })).toBeVisible();
  // A worker asks the bank to pay it back.
  await expect(async () => {
    await customer.reload();
    await expect(customer.getByText("Paid back to you")).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 20_000 });
  await customer.getByRole("link", { name: /^Invoice/ }).click();
  await expect(customer.getByText("Tax invoice")).toBeVisible();
});

test("a slow phone doesn't lose the days that someone picks early", async ({
  demo: page,
  browser,
}) => {
  await page.goto("/shop");
  const shop = await page.getByRole("link", { name: "Visit the shop" }).getAttribute("href");
  const customer = await (await browser.newContext()).newPage();
  const arrive = await holdPrograms(customer);
  const open = () => customer.goto(shop ?? "", { waitUntil: "commit" });
  const pick = (label: string, text: string) => customer.getByLabel(label).fill(text);
  const show = () => customer.getByRole("button", { name: "Show what's free" }).click();
  const chosen = new RegExp(`from=${day(20)}&until=${day(21)}&q=drone`);

  // Someone who's done before they arrive gets a whole new page.
  await open();
  await pick("Pick up", day(20));
  await pick("Bring back", day(21));
  await pick("Looking for", "drone");
  await show();
  await expect(customer).toHaveURL(chosen);

  await open();
  await pick("Pick up", day(20));
  await pick("Looking for", "drone");
  arrive();
  await customer.waitForLoadState("networkidle");
  await pick("Bring back", day(21));
  await show();
  await expect(customer).toHaveURL(chosen);

  // Going back shows the earlier days, in the fields too.
  await pick("Pick up", day(30));
  await expect(customer.getByLabel("Bring back")).toHaveValue(day(31));
  await show();
  await expect(customer).toHaveURL(new RegExp(`from=${day(30)}&until=${day(31)}`));
  await customer.goBack();
  await expect(customer).toHaveURL(chosen);
  await expect(customer.getByLabel("Pick up")).toHaveValue(day(20));
  await expect(customer.getByLabel("Bring back")).toHaveValue(day(21));
});

test("days aren't lost when someone is faster than the shop", async ({ demo: page }) => {
  const { shop } = await addProduct(page, "Quick drone");
  await page.goto(shop);
  // The page with the days takes a while, and they don't wait for it.
  await page.route(/[?&]from=.*_rsc=/, async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.continue();
  });
  await page.getByLabel("Pick up").fill(day(3));
  await page.getByLabel("Bring back").fill(day(4));
  await page.getByRole("button", { name: "Show what's free" }).click();
  await page.getByRole("link", { name: "Quick drone" }).click();

  await expect(page).toHaveURL(new RegExp(`/quick-drone\\?from=${day(3)}&until=${day(4)}`));
  await expect(page.getByText("One is free for these 2 days.")).toBeVisible();
});

test("the last one can only be rented once", async ({ demo: page, browser }) => {
  const { shop } = await addProduct(page, "Only drone");
  const first = await (await browser.newContext()).newPage();
  await rent(first, shop, "Only drone", 3, 5);

  // While the first customer pays, the next one already sees that it's gone.
  const second = await (await browser.newContext()).newPage();
  await second.goto(`${shop}?from=${day(5)}&until=${day(6)}&q=Only+drone`);
  await expect(second.getByText("None free on these days")).toBeVisible();
  await expect(second.getByRole("button", { name: "Not free Only drone" })).toBeDisabled();
  await second.goto(`${shop}?from=${day(6)}&until=${day(7)}&q=Only+drone`);
  await expect(second.getByText("One is free")).toBeVisible();

  // The colleagues can't take it either.
  await page.goto("/bookings");
  await expect(page.getByRole("cell", { name: "Ishaan Rao" })).toBeVisible();

  await first.getByRole("button", { name: "Don't pay" }).click();
  await expect(first.getByRole("heading", { name: "Your items are waiting" })).toBeVisible();
  await first.getByRole("button", { name: "Cancel", exact: true }).click();
  await first.getByRole("button", { name: "Cancel the rental" }).click();
  await expect(first.getByRole("heading", { name: "Cancelled" })).toBeVisible();
  await second.goto(`${shop}?from=${day(5)}&until=${day(6)}&q=Only+drone`);
  await expect(second.getByText("One is free")).toBeVisible();
});

test("the books show where the money of a rental is", async ({ demo: page, browser }) => {
  const { shop } = await addProduct(page, "Test drone");
  const customer = await (await browser.newContext()).newPage();
  await rent(customer, shop, "Test drone", 2, 2);
  await customer.getByRole("button", { name: "Pay ₹6,180" }).click();
  await expect(customer.getByRole("heading", { name: "It's yours" })).toBeVisible();

  await page.goto("/money");
  const newest = page.getByRole("listitem").filter({ hasText: "A customer paid" }).first();
  await expect(newest).toContainText("+₹6,180");
  await expect(page.getByRole("main").getByRole("alert")).toBeHidden();
  await page.getByRole("button", { name: "Differences" }).click();
  await expect(page.getByText("They agree.")).toBeVisible();
});

test("a shop that's closed is closed for everyone", async ({ demo: page, browser }) => {
  await page.goto("/shop");
  const shop = await page.getByRole("link", { name: "Visit the shop" }).getAttribute("href");
  await page.getByRole("button", { name: "Shop settings" }).click();
  const dialog = page.getByRole("dialog", { name: "Shop settings" });
  await dialog.getByLabel("Customers can visit the shop and rent").uncheck();
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: "Your shop is closed" })).toBeVisible();

  const customer = await (await browser.newContext()).newPage();
  await customer.goto(shop ?? "");
  await expect(customer.getByRole("heading", { level: 1 })).toHaveText("There's no shop here");
  await page.goto(shop ?? "");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("There's no shop here");
});

test("a rental at another company can't be opened", async ({ demo: page, browser }) => {
  await page.goto("/rentals");
  const rental = await page.locator("tbody a").first().getAttribute("href");
  const other = await (await browser.newContext()).newPage();
  await other.goto("/");
  await other.getByRole("button", { name: "Open a demo company" }).click();
  await expect(other).toHaveURL(/\/board$/);
  await other.goto(rental ?? "");
  await expect(other.getByRole("heading", { name: "There's nothing here" })).toBeVisible();
  const colleague = await secondScreen(browser, page);
  await colleague.goto(rental ?? "");
  await expect(colleague.getByRole("heading", { name: "Items" })).toBeVisible();
});
