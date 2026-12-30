import { addItem, expect, outOn, secondScreen, seeAs, test } from "./session";

const ONE_RED_DOT =
  "iVBORw0KGgoAAAANSUhEUgAAAAUAAAAFCAYAAACNbyblAAAAHElEQVQI12P4//8/w38GIAXDIBKE0DHxgljNBAAO9TXL0Y4OHwAAAABJRU5ErkJggg==";

test("an item goes out, comes back broken, and gets repaired @phone", async ({ demo: page }) => {
  const tag = await addItem(page);
  await page.goto("/board");
  const before = await outOn(page);
  await page.getByRole("button", { name: "Check out" }).click();
  const checkOut = page.getByRole("dialog", { name: "Check out" });
  await checkOut.getByLabel("Item").fill(tag);
  await page.getByRole("option", { name: tag }).click();
  await checkOut.getByRole("button", { name: "Tomorrow, 6 pm" }).click();
  await checkOut.getByRole("button", { name: "Check out", exact: true }).click();
  await expect(page.getByText(`Checked out ${tag}`)).toBeVisible();
  await expect.poll(() => outOn(page)).toBe(before + 1);

  await page.getByRole("link", { name: new RegExp(`^${tag}, .*You have it`) }).click();
  await expect(page).toHaveURL(/\/equipment\/\d+$/);
  await page.getByRole("button", { name: "Return" }).click();
  const giveBack = page.getByRole("dialog", { name: `Return ${tag}` });
  await giveBack.getByLabel("How is it?").fill("One propeller is cracked");
  await giveBack.getByLabel("Add photos").setInputFiles({
    name: "propeller.png",
    mimeType: "image/png",
    buffer: Buffer.from(ONE_RED_DOT, "base64"),
  });
  await giveBack.getByLabel(/It needs repair/).check();
  await giveBack.getByRole("button", { name: "Return" }).click();
  await expect(page.getByText("It's being repaired.")).toBeVisible();
  await expect(page.getByText("One propeller is cracked")).toBeVisible();
  // The photo went to the storage, and a worker made a small copy of it.
  await page.getByRole("button", { name: /Returned by/ }).click({ timeout: 15_000 });
  await expect(page.getByRole("dialog").getByRole("img", { name: /Returned by/ })).toBeVisible();
  await page.keyboard.press("Escape");

  await page.getByRole("button", { name: "It's fixed" }).click();
  await expect(page.getByText("It's here.")).toBeVisible();
});

test("a change shows up on other screens by itself", async ({ demo: page, browser }) => {
  const tag = await addItem(page);
  const other = await secondScreen(browser, page);
  await other.goto("/board");
  const item = other.getByRole("link", { name: new RegExp(`^${tag},`) });
  await expect(item).toHaveAttribute("aria-label", /: Here$/);

  await page.goto("/board");
  await page.getByRole("link", { name: new RegExp(`^${tag},`) }).click();
  await expect(page).toHaveURL(/\/equipment\/\d+$/);
  await page.getByRole("button", { name: "Check out" }).click();
  const dialog = page.getByRole("dialog", { name: "Check out" });
  await dialog.getByRole("button", { name: "Check out", exact: true }).click();

  await expect(item).toHaveAttribute("aria-label", /You have it/);
});

test("two people can't book the same item for the same time", async ({ demo: page }) => {
  const tag = await addItem(page);
  await page.goto("/bookings");
  const day = new Date(Date.now() + 40 * 24 * 60 * 60 * 1000).toISOString().slice(0, 10);
  const dialog = page.getByRole("dialog", { name: "Book an item" });

  async function book(until: string) {
    await page.getByRole("button", { name: "Book", exact: true }).click();
    await dialog.getByLabel("Item").fill(tag);
    await page.getByRole("option", { name: tag }).click();
    await dialog.getByLabel("From").fill(`${day}T09:00`);
    await dialog.getByLabel("Until").fill(`${day}T${until}`);
    await dialog.getByRole("button", { name: "Book" }).click();
  }

  await book("18:00");
  await expect(page.getByText(`Booked ${tag} from`)).toBeVisible();
  await expect(dialog).toBeHidden();
  await book("12:00");
  await expect(dialog.getByRole("alert")).toHaveText(
    "Someone else has this item for part of that time.",
  );
});

test("members only see what's theirs @phone", async ({ demo: page, isMobile }) => {
  await seeAs(page, /Asha, a member/);
  await expect(page.getByRole("heading", { name: "Late", exact: true })).toBeHidden();
  if (!isMobile) {
    await expect(page.getByRole("link", { name: "People" })).toHaveCount(0);
  }
  await page.goto("/people");
  await expect(page.getByRole("heading", { name: "There's nothing here" })).toBeVisible();

  await page.goto("/equipment");
  await page.getByRole("link", { name: /CAM-001/ }).click();
  await expect(page.getByRole("button", { name: "Edit" })).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "History" })).toHaveCount(0);
});

test("the board works with the arrow keys", async ({ demo: page }) => {
  const pegs = page.locator("[data-peg]");
  await pegs.first().focus();
  await page.keyboard.press("ArrowRight");
  await expect(pegs.nth(1)).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(pegs.nth(1)).not.toBeFocused();
  await page.keyboard.press("End");
  await expect(pegs.last()).toBeFocused();
  await expect(page.locator("[data-peg][tabindex='0']")).toHaveCount(1);
});

test("a label leads to its item, also after signing in", async ({ demo: page, browser }) => {
  const tag = await addItem(page);
  await page.goto("/board");
  await page.getByRole("link", { name: new RegExp(`^${tag},`) }).click();
  await page.getByRole("link", { name: "Print its label" }).click();
  await expect(page.getByRole("img", { name: `The code of ${tag}` })).toBeVisible();

  await page.goto("/labels");
  await expect(page.getByRole("img", { name: /^The code of/ })).toHaveCount(61);

  const stranger = await (await browser.newContext()).newPage();
  await stranger.goto("/i/7K3M9QX2TB");
  await expect(stranger).toHaveURL(/\/sign-in\?next=%2Fi%2F7K3M9QX2TB$/);
});
