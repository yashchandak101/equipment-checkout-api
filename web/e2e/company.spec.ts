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

  // Nobody made this list for a computer.
  const upload = (...rows: string[]) =>
    page.getByLabel("The file to import").setInputFiles({
      name: "rates.csv",
      mimeType: "text/csv",
      buffer: Buffer.from(
        ["Our rates for 2027,,,", "Item,Nos.,Rent / Day,Remarks", ...rows].join("\n"),
      ),
    });
  await page.getByRole("button", { name: "Import from a spreadsheet" }).click();
  await upload("GENERATORS,,,", "Honda EU70is,two,2500,");
  await expect(page.getByText("Row 4, quantity: Use a whole number, up to 500.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Import", exact: true })).toBeDisabled();

  await upload("GENERATORS,,,", 'Honda EU70is,2,"Rs. 2,500/-",', "CABLES,,,", "Cable drum,6,,old");
  await expect(page.getByText("8 items in Generators and Cables")).toBeVisible();
  await expect(page.getByText("Kitroom leaves out: Remarks.")).toBeVisible();
  await page.getByRole("button", { name: "Import 8 items" }).click();
  await expect(page.getByText("Imported 8 items. 1 thing is in your shop now.")).toBeVisible();
  await expect(page.getByRole("region", { name: "Cables" })).toContainText("6 of 6 here");

  await page.goto("/shop");
  await page.getByRole("button", { name: "Open the shop" }).click();
  const dialog = page.getByRole("dialog", { name: "Open the shop" });
  await expect(dialog.getByLabel("Email for new orders")).toHaveValue(/^nadia-/);
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(page.getByRole("heading", { name: "Your shop is open" })).toBeVisible();
  await page.getByRole("link", { name: "Visit the shop" }).click();
  await expect(page.getByRole("link", { name: "Honda EU70is" })).toBeVisible();
  await expect(page.getByText("₹2,500")).toBeVisible();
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
