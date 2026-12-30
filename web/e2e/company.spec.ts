import { expect, test } from "./session";

test("a new company starts from its spreadsheet", async ({ page }) => {
  const unique = Date.now().toString(36);
  await page.goto("/sign-up");
  await page.getByLabel("Company name").fill(`Riverside Rentals ${unique}`);
  await page.getByLabel("Your name").fill("Nadia Khan");
  await page.getByLabel("Work email").fill(`nadia-${unique}@example.com`);
  await page.getByLabel("Password").fill("12345678");
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByText("This password is too common.")).toBeVisible();

  await page.getByLabel("Company name").fill(`Riverside Rentals ${unique}`);
  await page.getByLabel("Your name").fill("Nadia Khan");
  await page.getByLabel("Work email").fill(`nadia-${unique}@example.com`);
  await page.getByLabel("Password").fill("a-long-enough-password");
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByRole("heading", { name: "Your board is empty" })).toBeVisible();

  const heading = "Asset tag,Name,Category,Purchase date\n";
  const upload = (rows: string) =>
    page.getByLabel("The file to import").setInputFiles({
      name: "equipment.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(heading + rows),
    });
  await page.getByRole("button", { name: "Import from a spreadsheet" }).click();
  await upload("GEN-1,Generator,Power,2024-13-45\nGEN-2,Generator,Power,2024-02-01\n");
  await page.getByRole("button", { name: "Import", exact: true }).click();
  await expect(page.getByText("Row 2, purchase date: Use YYYY-MM-DD.")).toBeVisible();

  await upload("GEN-1,Generator,Power,2024-01-01\nGEN-2,Generator,Power,2024-02-01\n");
  await page.getByRole("button", { name: "Import", exact: true }).click();
  await expect(page.getByText("Imported 2 items.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Power" })).toContainText("2 of 2 here");
});

test("signing out ends the session, and signing in goes back to the page", async ({ page }) => {
  const signIn = async () => {
    await page.getByLabel("Email").fill("arjun@northlight-studios.example");
    await page.getByLabel("Password").fill("demo-password");
    await page.getByRole("button", { name: "Sign in" }).click();
  };
  await page.goto("/equipment");
  await expect(page).toHaveURL(/\/sign-in\?next=%2Fequipment$/);
  await signIn();
  await expect(page).toHaveURL(/\/equipment$/);

  await page.getByRole("button", { name: /Arjun Rao/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto("/equipment");
  await expect(page).toHaveURL(/\/sign-in/);
});

test("scripts on the page can't read the tokens", async ({ demo: page }) => {
  expect(await page.evaluate(() => document.cookie)).toBe("");
  const stored = () => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]);
  expect(await page.evaluate(stored)).not.toContain("ey");
});
