import { expect, seeAs, test } from "./session";

test("managers hear what will probably come back late, if they want to @phone", async ({
  demo: page,
}) => {
  await page.goto("/check-outs");
  await page.getByRole("button", { name: "Probably late" }).click();
  await expect(page).toHaveURL(/show=risky/);
  await expect(page.getByText("so use it to ask people, not to blame them")).toBeVisible();
  // A worker learns from the last ninety days right after the demo opens.
  await expect(async () => {
    await page.reload();
    await page.getByText("How good is this?").click();
    await expect(page.getByText(/It learned from \d+ check-outs/)).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 30_000 });

  await page.goto("/settings");
  await page.getByLabel(/will probably come back late/).uncheck();
  await page.getByRole("button", { name: "Save", exact: true }).first().click();
  await expect(page.getByText("Saved the company.")).toBeVisible();
  await page.goto("/check-outs?show=risky");
  await expect(page.getByRole("button", { name: "Out now" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await expect(page.getByRole("button", { name: "Probably late" })).toHaveCount(0);
});

test("members don't hear what others will probably do", async ({ demo: page }) => {
  await seeAs(page, /Asha/);
  await page.goto("/check-outs?show=risky");
  await expect(page.getByRole("button", { name: "Out now" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Probably late" })).toHaveCount(0);
});
