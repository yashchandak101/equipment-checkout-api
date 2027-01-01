import { addItem, expect, holdPrograms, seeAs, test } from "./session";

test("anything can be found without touching the mouse", async ({ demo: page }) => {
  await page.keyboard.press("Control+k");
  const box = page.getByRole("combobox", { name: "What are you looking for?" });
  await expect(box).toBeFocused();
  await box.fill("kavya");
  await expect(page.getByRole("option", { name: /Kavya Menon.*Rental/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "Kavya Menon" })).toBeVisible();

  await page.keyboard.press("Control+k");
  await box.fill("fx3");
  await expect(page.getByRole("option")).toHaveCount(2);
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/equipment\/\d+$/);
  await expect(page.getByRole("heading", { name: "Sony FX3" })).toBeVisible();

  await page.keyboard.press("Control+k");
  await box.fill("mon");
  await page.getByRole("option", { name: "Money Page" }).click();
  await expect(page).toHaveURL(/\/money$/);
});

test("something new can be found within seconds @phone", async ({ demo: page }) => {
  const tag = await addItem(page);
  await page.goto("/board");
  await expect(async () => {
    await page.reload();
    await page.getByRole("button", { name: "Find anything" }).click();
    await page.getByRole("combobox").fill(tag);
    await expect(page.getByRole("option", { name: new RegExp(tag) })).toBeVisible({
      timeout: 1500,
    });
  }).toPass({ timeout: 30_000 });
});

test("what someone types before the page is ready isn't lost", async ({ demo: page }) => {
  const arrive = await holdPrograms(page);
  await page.goto("/equipment", { waitUntil: "commit" });
  await page.getByLabel("Search equipment").fill("sony");
  await page.getByLabel("Category").selectOption("Cameras");
  arrive();
  await expect(page.getByRole("row", { name: /Canon/ })).toHaveCount(0);
  await expect(page.getByRole("row", { name: /Sony/ }).first()).toBeVisible();
  await expect(page.getByLabel("Search equipment")).toHaveValue("sony");
  await expect(page.getByLabel("Category")).toHaveValue("cameras");
});

test("members don't find people or customers", async ({ demo: page }) => {
  await seeAs(page, /Asha, a member/);
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox").fill("kavya");
  await expect(page.getByText('Nothing matches "kavya".')).toBeVisible();
});
