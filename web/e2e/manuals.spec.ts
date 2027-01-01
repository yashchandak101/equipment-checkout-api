import { expect, seeAs, test } from "./session";

test("a question finds the right part of a manual @phone", async ({ demo: page }) => {
  await seeAs(page, /Asha/);
  await page.goto("/manuals");
  await expect(page.getByRole("link", { name: "The rules of the house" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Add a manual" })).toHaveCount(0);

  await page.getByRole("searchbox").fill("How strong may the wind be?");
  await page.getByRole("button", { name: "Find", exact: true }).click();
  const answer = page.getByRole("article").first();
  await expect(answer).toContainText("Mapping drone: a short manual, Before you fly");
  await expect(answer).toContainText("10 meters per second");

  // The address has the question in it, so it can be sent to someone.
  await page.reload();
  await expect(answer).toContainText("10 meters per second");
});

test("a manager adds a manual, and everyone finds what's in it", async ({ demo: page }) => {
  await page.goto("/manuals");
  await page.getByRole("button", { name: "Add a manual" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a manual" });
  const wrong = { name: "fog.exe", mimeType: "application/octet-stream", buffer: Buffer.from("?") };
  await dialog.getByLabel("File").setInputFiles(wrong);
  await expect(dialog).toContainText("Only PDF, Word (.docx), Markdown and text files work.");
  await dialog.getByLabel("File").setInputFiles({
    name: "fog_machine.md",
    mimeType: "text/markdown",
    buffer: Buffer.from("# Fluid\n\nOnly use the purple fluid. It lasts for forty minutes."),
  });
  await expect(dialog.getByLabel("Title")).toHaveValue("fog machine");
  await dialog.getByLabel("Title").fill("Fog machine");
  await dialog.getByRole("button", { name: "Add manual" }).click();

  // A worker reads it, and the list shows when that's done.
  const row = page.getByRole("listitem").filter({ hasText: "Fog machine" });
  await expect(row).toContainText("Text, 1 KB");

  // From anywhere, with the search that opens with Ctrl+K.
  await page.keyboard.press("Control+k");
  await page.getByRole("combobox").fill("which purple fluid");
  await page.getByRole("option", { name: /^Look for "which purple fluid"/ }).click();
  await expect(page.getByRole("article").first()).toContainText("Fog machine, Fluid");

  await page.getByRole("button", { name: "Edit Fog machine" }).click();
  await page.getByRole("button", { name: "Remove" }).click();
  await expect(page.getByText("Removed Fog machine.")).toBeVisible();
  await expect(row).toHaveCount(0);
});
