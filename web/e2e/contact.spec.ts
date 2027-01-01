import { expectNoBarriers } from "./barriers";
import { expect, test } from "./session";

test("someone is late, and colleagues see who has written to them already", async ({
  demo: page,
}) => {
  // Nobody needs the real WhatsApp for this.
  const context = page.context();
  await context.route("https://wa.me/**", (route) => route.fulfill({ body: "WhatsApp" }));
  await page.goto("/rentals");
  await page.getByRole("button", { name: "Late" }).click();
  await expect(page.getByText("Nobody has called them yet")).toBeVisible();
  await page.getByRole("link", { name: "Zoya Khan" }).click();
  await expect(page.getByText("Nobody has written to them or called them yet.")).toBeVisible();
  await expectNoBarriers(page);

  await page.getByRole("button", { name: "WhatsApp" }).click();
  await expect(page.getByRole("menuitem")).toHaveText(["It's late", "Something else"]);
  const opened = context.waitForEvent("page");
  await page.getByRole("menuitem", { name: "It's late" }).click();
  const text = new URL((await opened).url()).searchParams.get("text");
  expect(text).toContain("Hi Zoya, this is Northlight Studios.");
  expect(text).toContain("LED panel 120W should have been back");
  await expect(page.getByText(/WhatsApp, Meera Iyer/)).toBeVisible();

  await page.getByRole("button", { name: "Write down a call" }).click();
  const call = page.getByRole("dialog", { name: "You called Zoya Khan" });
  await call.getByLabel("What did they say?").fill("Brings it back tomorrow at 10");
  await call.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText("Brings it back tomorrow at 10")).toBeVisible();

  await page.goto("/rentals");
  await page.getByRole("button", { name: "Late" }).click();
  await expect(page.getByText(/^Last contact /)).toBeVisible();
});

test("a customer can write to the shop", async ({ demo: page }) => {
  await page.goto("/shop");
  const shop = await page.getByRole("link", { name: "Visit the shop" }).getAttribute("href");
  await page.goto(shop ?? "");
  const link = page.getByRole("link", { name: "Write to us on WhatsApp" });
  await expect(link).toHaveAttribute("href", /^https:\/\/wa\.me\/\?text=Hi/);
});
