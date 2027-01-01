import { expect, type Page } from "@playwright/test";

/** Draws something on the pad, the way a mouse or a finger does. */
export async function drawSignature(page: Page): Promise<void> {
  const pad = page.getByRole("img", { name: "Draw your signature here" });
  await pad.scrollIntoViewIfNeeded();
  const box = await pad.boundingBox();
  if (!box) {
    throw new Error("The pad isn't on the screen.");
  }
  await page.mouse.move(box.x + box.width * 0.1, box.y + box.height * 0.6);
  await page.mouse.down();
  for (let step = 1; step <= 20; step++) {
    const way = step / 20;
    await page.mouse.move(
      box.x + box.width * (0.1 + 0.7 * way),
      box.y + box.height * (0.5 - 0.3 * Math.cos(way * 20)),
    );
  }
  await page.mouse.up();
}

export async function checkId(page: Page, customer: string): Promise<void> {
  const dialog = page.getByRole("dialog", { name: `Is it really ${customer}?` });
  await dialog.getByLabel("Last four characters").fill("4821");
  await dialog.getByRole("button", { name: "It's them" }).click();
}

/** From the open dialog with the items on. The demo shop wants an ID and a signature. */
export async function handOverWithPapers(page: Page, customer: string): Promise<void> {
  const items = page.getByRole("dialog", { name: `Hand over to ${customer}` });
  await items.getByRole("button", { name: "Next" }).click();
  await checkId(page, customer);
  const signing = page.getByRole("dialog", { name: `${customer} signs here` });
  await expect(signing.getByRole("button", { name: "Signed, they have it" })).toBeDisabled();
  await drawSignature(page);
  await signing.getByRole("button", { name: "Signed, they have it" }).click();
  await expect(page.getByText(`${customer} has everything now.`)).toBeVisible();
}
