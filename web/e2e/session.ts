import { type Browser, test as base, expect, type Page } from "@playwright/test";

/** Opens a demo company, so that every test has 60 items and 8 people of its own. */
export async function openDemo(page: Page): Promise<void> {
  await page.goto("/");
  await page.getByRole("button", { name: "Open a demo company" }).click();
  // It gets three months of history first, and the computers of CI are busy.
  await expect(page).toHaveURL(/\/board$/, { timeout: 45_000 });
}

export const test = base.extend<{ demo: Page }>({
  demo: [
    async ({ page }, use) => {
      await openDemo(page);
      await use(page);
    },
    // Waiting for it isn't a part of the test, so it doesn't use up the test's time.
    { timeout: 60_000 },
  ],
});

/** Another screen at the same company, signed in as the same person. */
export async function secondScreen(browser: Browser, first: Page): Promise<Page> {
  const context = await browser.newContext({ storageState: await first.context().storageState() });
  return context.newPage();
}

export async function seeAs(page: Page, name: RegExp): Promise<void> {
  await page.getByRole("button", { name: "See it as someone else" }).click();
  await page.getByRole("menuitem", { name }).click();
  await expect(page.getByLabel("Demo")).toHaveText(name);
}

/** A slow phone: pages are there, but their programs are still on their way, until this is called. */
export async function holdPrograms(page: Page): Promise<() => void> {
  let arrive = () => {};
  const arrived = new Promise<void>((resolve) => {
    arrive = resolve;
  });
  await page.route("**/*.js", async (route) => {
    await arrived;
    await route.continue();
  });
  return arrive;
}

/** A new item, because the ones in the demo may be out or booked already. */
export async function addItem(page: Page): Promise<string> {
  const tag = `NEW-${Math.floor(Math.random() * 1_000_000)}`;
  await page.goto("/equipment");
  await page.getByRole("button", { name: "Add item" }).click();
  const dialog = page.getByRole("dialog", { name: "Add an item" });
  await dialog.getByLabel("Name").fill("Test drone");
  await dialog.getByLabel("Tag").fill(tag);
  await dialog.getByLabel("Category").selectOption("Drones");
  await dialog.getByRole("button", { name: "Add item" }).click();
  await expect(page.getByText(`Added ${tag}.`)).toBeVisible();
  return tag;
}

/** How many items the headline says are out. */
export async function outOn(page: Page): Promise<number> {
  const headline = await page.getByRole("heading", { level: 1 }).innerText();
  return Number.parseInt(headline, 10) || 0;
}

export { expect };
