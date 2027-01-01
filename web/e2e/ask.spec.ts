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
  await expect(answer).toContainText("Nothing has changed yet.");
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
  await page.goto("/manuals");
  await expect(page.getByRole("link", { name: "Mapping drone" })).toBeVisible({ timeout: 20_000 });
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

test("another AI program connects with a key", async ({ demo: page, request }) => {
  await page.goto("/settings");
  await page.getByRole("button", { name: "Create key" }).click();
  const dialog = page.getByRole("dialog", { name: "Create an API key" });
  await dialog.getByLabel("Name").fill("Claude Code");
  await dialog.getByRole("button", { name: "Create key" }).click();
  const key = await dialog.getByRole("textbox", { name: "The key" }).inputValue();
  await dialog.getByRole("button", { name: "Done" }).click();

  const address = await page.locator("code", { hasText: /\/mcp$/ }).innerText();
  const ask = (params: object, method = "tools/call") =>
    request.post(address, {
      headers: {
        Authorization: `Bearer ${key}`,
        Accept: "application/json, text/event-stream",
      },
      data: { jsonrpc: "2.0", id: 1, method, params },
    });
  const answer = await ask({ name: "find_items", arguments: { words: "drone", only_free: true } });
  expect(answer.ok()).toBe(true);
  const { items } = (await answer.json()).result.structuredContent;
  expect(items.map((item: { name: string }) => item.name)).toContain("Mapping drone");

  const listed = page.getByRole("listitem").filter({ hasText: "Claude Code" });
  await page.reload();
  await expect(listed).toContainText("Used just now.");
  await listed.getByRole("button", { name: "Revoke Claude Code" }).click();
  await expect(page.getByText("Revoked the key.")).toBeVisible();
  expect((await ask({}, "tools/list")).status()).toBe(401);
});
