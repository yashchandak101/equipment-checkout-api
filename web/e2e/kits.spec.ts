import { handOverWithPapers } from "./papers";
import { expect, test } from "./session";

test("someone puts a kit together, and a customer takes it along @phone", async ({
  demo: page,
}) => {
  await page.goto("/shop");
  await page.getByRole("button", { name: "Add a kit" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a kit" });
  await dialog.getByLabel("Name").fill("Sound kit");
  await dialog.getByLabel("Category").selectOption("Audio");
  // These are always here: nobody at the demo company takes them.
  await dialog.getByLabel("What's in it").selectOption("Field recorder");
  await dialog.getByLabel("What's in it").selectOption("Shotgun mic");
  await expect(dialog.getByText("₹900 one by one")).toBeVisible();
  const mics = dialog.getByRole("group", { name: "How many of Shotgun mic" });
  await mics.getByRole("button", { name: "One more" }).click();
  await expect(dialog.getByText("₹1,300 one by one")).toBeVisible();
  await mics.getByRole("button", { name: "One less" }).click();
  await dialog.getByLabel("₹ a day").fill("700");
  await dialog.getByRole("button", { name: "Add it" }).click();
  await expect(page.getByText("Added Sound kit.")).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "Field recorder and Shotgun mic" }).first(),
  ).toBeVisible();

  await page.goto("/rentals/new");
  await page.getByLabel("Find a product").fill("sound kit");
  await page.getByRole("button", { name: "Add Sound kit" }).click();
  const bill = page.getByRole("region", { name: "Price and payment" });
  await expect(bill.getByText("Sound kit")).toBeVisible();
  await page.getByLabel("Phone number").fill("98930 44557");
  await page.getByLabel("Name", { exact: true }).fill("Lata Verma");
  // Two days with 18% GST.
  await page.getByRole("button", { name: "All ₹1,652" }).click();
  await page.getByRole("button", { name: "Rent it, and take ₹1,652" }).click();
  await expect(page.getByRole("heading", { name: "Lata Verma" })).toBeVisible();

  // Now they know what to get from the shelf.
  const inside = page.getByRole("list", { name: "In Sound kit" });
  await expect(inside.getByText(/^Field recorder AUD-00\d$/)).toBeVisible();
  await expect(inside.getByText(/^Shotgun mic AUD-00\d$/)).toBeVisible();
  await page.getByRole("button", { name: "Hand over" }).click();
  const handOver = page.getByRole("dialog", { name: "Hand over to Lata Verma" });
  await expect(handOver.getByLabel("Field recorder", { exact: true })).toHaveValue(/^AUD-/);
  await expect(handOver.getByRole("checkbox", { name: "Windshield" })).toBeChecked();
  await handOverWithPapers(page, "Lata Verma");

  await page.getByRole("link", { name: /^Invoice/ }).click();
  const line = page.getByRole("row", { name: /^Rent of Sound kit/ });
  await expect(line.getByText("Field recorder, Shotgun mic")).toBeVisible();
  await expect(line.getByRole("cell", { name: "18%" })).toBeVisible();
});

test("customers see what's in a kit, and when there's enough for one", async ({ demo: page }) => {
  await page.goto("/shop");
  await page.getByRole("link", { name: "Visit the shop" }).click();
  await page.getByRole("link", { name: "Podcast kit" }).click();
  await expect(page.getByRole("heading", { name: "Podcast kit" })).toBeVisible();
  await expect(page.getByText("instead of ₹900 one by one")).toBeVisible();
  await expect(page.getByText("With Windshield and Cable")).toBeVisible();
  await page.getByRole("link", { name: "Field recorder" }).click();
  await expect(page.getByRole("heading", { name: "Field recorder" })).toBeVisible();
});

test("a microphone and a drone on one bill have different rates of GST", async ({ demo: page }) => {
  await page.goto("/rentals/new");
  for (const name of ["Shotgun mic", "Mapping drone"]) {
    await page.getByLabel("Find a product").fill(name);
    await page.getByRole("button", { name: `Add ${name}` }).click();
  }
  const bill = page.getByRole("region", { name: "Price and payment" });
  // Two days of each.
  await expect(bill.getByText("CGST, 9% on ₹800")).toBeVisible();
  await expect(bill.getByText("CGST, 2.5% on ₹12,000")).toBeVisible();
});
