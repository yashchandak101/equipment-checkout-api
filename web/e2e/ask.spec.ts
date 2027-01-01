import { addItem, expect, test } from "./session";

test("the assistant prepares a change, and a person decides @phone", async ({ demo: page }) => {
  const tag = await addItem(page);
  await page.goto("/ask");
  const field = page.getByRole("textbox", { name: "Your question" });
  await field.fill(`Book ${tag} for Friday`);
  await field.press("Enter");

  const answer = page.getByRole("article").last();
  // The workers may still be busy with the new demo.
  await expect(answer).toContainText(`Looked for "${tag}"`, { timeout: 20_000 });
  await expect(answer).toContainText(`Book Test drone (${tag}) on Fri`);
  await page.goto("/bookings");
  await expect(page.getByRole("heading", { name: "Bookings", level: 1 })).toBeVisible();
  await expect(page.getByText(tag)).toHaveCount(0);

  await page.goto("/ask");
  await page.getByRole("link", { name: `Book ${tag} for Friday` }).click();
  await page.getByRole("button", { name: "Do it" }).click();
  await expect(page.getByText(`Booked Test drone (${tag}) on Fri`)).toBeVisible();
  await expect(page.getByRole("button", { name: "Do it" })).toHaveCount(0);
  await page.goto("/bookings");
  await expect(page.getByText(tag).first()).toBeVisible();
});

test("an answer from a manual says where it comes from", async ({ demo: page }) => {
  await page.keyboard.press("Control+k");
  const question = "How strong may the wind be?";
  await page.getByRole("combobox").fill(question);
  await page.getByRole("option", { name: `Ask "${question}"` }).click();

  await expect(page).toHaveURL(/\/ask\/[0-9a-f-]+$/);
  const answer = page.getByRole("article").last();
  await expect(answer).toContainText("10 meters per second", { timeout: 20_000 });
  const source = answer.getByRole("link", { name: /^Source 1: Mapping drone/ });
  await expect(source).toHaveAttribute("href", /\/documents\//);

  await page.getByRole("button", { name: "New conversation" }).click();
  await expect(page).toHaveURL(/\/ask$/);
  await expect(page.getByRole("link", { name: question })).toBeVisible();
});
