import type { Page } from "@playwright/test";
import { expect, test } from "./session";

const picture = (page: Page) => page.getByRole("img", { name: /racks with/ });

async function find(page: Page, tag: string) {
  await page.goto("/board/storeroom");
  await page.getByLabel("Where does it hang?").fill(tag);
  await page.getByRole("option", { name: new RegExp(tag) }).click();
  return page.getByRole("region").filter({ has: page.getByText(tag, { exact: true }) });
}

test("the storeroom shows where something belongs", async ({ demo: page }) => {
  await page.goto("/board");
  await page.getByRole("link", { name: "Storeroom in 3D" }).click();
  await expect(picture(page)).toBeVisible({ timeout: 20_000 });

  const card = await find(page, "CAM-006");
  await expect(card).toContainText("It belongs on Cameras, row 2, hook 2.");
  // Somebody else can open the same address and stands in front of the same hook.
  await page.reload();
  await expect(card).toContainText("It belongs on Cameras, row 2, hook 2.");
});

test("two items swap their places with two clicks in the picture", async ({ demo: page }) => {
  await find(page, "CAM-006");
  await expect(picture(page)).toBeVisible({ timeout: 20_000 });
  const box = await picture(page).boundingBox();
  if (!box) {
    throw new Error("the picture has no size");
  }
  // After walking there, the hook is in the middle. The next one is as far away as it's high.
  const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
  await page.getByRole("button", { name: "Rearrange" }).click();
  await expect(async () => {
    await page.mouse.click(x, y);
    await expect(page.getByText("CAM-006 is in your hand")).toBeVisible({ timeout: 500 });
  }).toPass({ timeout: 20_000 });
  await page.mouse.click(x + box.height * 0.29, y);
  await expect(page.getByRole("heading", { name: "Rearrange" })).toBeVisible();

  await expect(await find(page, "CAM-006")).toContainText("Cameras, row 2, hook 3.");
  await expect(await find(page, "CAM-007")).toContainText("Cameras, row 2, hook 2.");
});

test("everything also works without the picture @phone", async ({ demo: page }) => {
  await page.goto("/board/storeroom");
  await page.getByRole("button", { name: "Rearrange" }).click();
  // Vans don't hang on hooks, so the demo leaves that to you.
  await page.getByRole("button", { name: "Take VEH-001" }).click();
  await page.getByLabel("Rack", { exact: true }).selectOption("Drones");
  await page.getByLabel("Row", { exact: true }).selectOption("3");
  await page.getByRole("button", { name: "Hang it there" }).click();
  await expect(page.getByRole("button", { name: "Take VEH-001" })).toBeHidden();

  await page.getByText("The same as a list").click();
  const drones = page.getByRole("table", { name: "Drones" });
  await expect(drones.getByRole("row").last()).toContainText("VEH-001");
});

test("a rack can move, grow and get another name", async ({ demo: page }) => {
  await page.goto("/board/storeroom");
  await page.getByRole("button", { name: "Rearrange" }).click();
  await page.getByRole("button", { name: "Edit Audio" }).click();
  await page.getByLabel("Name").fill("Sound");
  await page.getByLabel("Rows").fill("1");
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/^Something hangs outside of the new size/)).toBeVisible();

  await page.getByLabel("Rows").fill("4");
  await page.getByRole("button", { name: "Right" }).click();
  await page.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/^Sound 10 of 16 hooks used$/)).toBeVisible();
});
