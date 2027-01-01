import { type APIRequestContext, expect, type Page, test } from "@playwright/test";
import type { components } from "../src/api/schema";
import { holdUp, installCamera } from "./camera";
import { codeFor } from "./codes";
import { emailTo, linkIn } from "./mailbox";

type Schemas = components["schemas"];
const SERVER = "http://localhost:8090";
const API = `${SERVER}/api/v1`;

/** A company of its own for each test, and what its server knows. */
class Company {
  private constructor(
    private readonly request: APIRequestContext,
    private readonly headers: { Authorization: string },
  ) {}

  static async create(request: APIRequestContext): Promise<Company> {
    const answer = await request.post(`${API}/demo/`);
    expect(answer.ok(), await answer.text()).toBe(true);
    const { access } = (await answer.json()) as Schemas["SignedIn"];
    return new Company(request, { Authorization: `Bearer ${access}` });
  }

  private async call<Answer>(method: "get" | "post", path: string, data?: object) {
    const answer = await this.request[method](`${API}${path}`, { headers: this.headers, data });
    expect(answer.ok(), await answer.text()).toBe(true);
    return (await answer.json()) as Answer;
  }

  addItem(name: string) {
    const asset_tag = `TST-${Math.random().toString(36).slice(2, 8).toUpperCase()}`;
    return this.call<Schemas["Asset"]>("post", "/assets/", {
      asset_tag,
      name,
      category: "cameras",
      purchase_date: "2026-01-15",
    });
  }

  item(id: number) {
    return this.call<Schemas["AssetDetail"]>("get", `/assets/${id}/`);
  }

  async lastCheckOut(tag: string) {
    const { results } = await this.call<{ results: Schemas["CheckOut"][] }>(
      "get",
      `/checkouts/?asset_tag=${tag}`,
    );
    return results[0] as Schemas["CheckOut"];
  }

  /** A colleague takes an item, on the computer in the equipment room. */
  async takenByAsha(tag: string) {
    const { results } = await this.call<{ results: Schemas["Employee"][] }>("get", "/employees/");
    const asha = results.find(({ full_name }) => full_name.startsWith("Asha"));
    const due_at = new Date(Date.now() + 86_400_000).toISOString();
    return this.call("post", "/checkouts/", {
      asset_tag: tag,
      employee_code: asha?.employee_code,
      due_at,
    });
  }

  async signInCode() {
    const { code } = await this.call<Schemas["PhoneLink"]>("post", "/phone-link/", {});
    return `https://kitroom.example/phone#${new URLSearchParams({ server: SERVER, code })}`;
  }
}

const labelOf = ({ label_code }: { label_code: string }) =>
  `https://kitroom.example/i/${label_code}`;

let company: Company;

test.beforeEach(async ({ page, request }) => {
  await installCamera(page);
  company = await Company.create(request);
});

async function signIn(page: Page) {
  await page.goto("/");
  await page.getByRole("button", { name: "Scan a sign-in code" }).click();
  await holdUp(page, await company.signInCode());
  await expect(page.getByRole("heading", { name: "Scan a label" })).toBeVisible();
  await holdUp(page, null);
}

test("someone signs in with a password, and a code from another app", async ({ page, request }) => {
  const email = `nadia-${Date.now()}@example.com`;
  const password = "a-long-test-password";
  const signedUp = await request.post(`${API}/signup/`, {
    data: { company_name: "Nadia Films", full_name: "Nadia Khan", email, password },
  });
  const { access } = (await signedUp.json()) as Schemas["SignedIn"];
  const headers = { Authorization: `Bearer ${access}` };
  const link = linkIn(await emailTo(request, email, /your email/));
  const token = new URLSearchParams(link.split("?")[1]).get("token");
  await request.post(`${API}/auth/confirm-email/`, { data: { token } });
  const started = await request.post(`${API}/me/second-step/`, { headers });
  const { secret } = (await started.json()) as Schemas["SecondStep"];
  const confirmed = await request.post(`${API}/me/second-step/confirm/`, {
    headers,
    // Each code works once, and the phone needs the next one.
    data: { code: codeFor(secret, -1) },
  });
  expect(confirmed.ok(), await confirmed.text()).toBe(true);

  await page.goto("/");
  await page.getByRole("button", { name: "Use an email and password" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByLabel("Your company's Kitroom server").fill(SERVER);
  await page.getByRole("button", { name: "Sign in" }).click();
  const code = page.getByLabel("The code from your authenticator app, or a recovery code");
  await code.fill("000000");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("That code is wrong or too old.")).toBeVisible();
  await code.fill(codeFor(secret));
  await page.getByRole("button", { name: "Sign in" }).click();

  await expect(page.getByRole("heading", { name: "Scan a label" })).toBeVisible();
});

const tab = (page: Page, name: string) => page.getByRole("tab", { name }).click();

test("someone signs in with a code, scans a label, and takes the item", async ({ page }) => {
  const camera = await company.addItem("Red test camera");
  await signIn(page);

  await holdUp(page, labelOf(camera));
  await expect(page.getByRole("heading", { name: "Red test camera" })).toBeVisible();
  await expect(page.getByText("It's here.")).toBeVisible();
  await page.getByRole("radio", { name: "In 3 days" }).click();
  await page.getByRole("button", { name: "Take it" }).click();

  await expect(page.getByText(/^You have it until/)).toBeVisible();
  await expect
    .poll(async () => (await company.item(camera.id)).current_holder?.full_name)
    .toBe("Meera Iyer");
});

test("a visit to a storeroom without internet arrives later, with the real times", async ({
  page,
  context,
}) => {
  const [camera, lens] = [
    await company.addItem("Red test camera"),
    await company.addItem("Blue test lens"),
  ];
  await signIn(page);
  await tab(page, "Items");
  await expect(page.getByText("Red test camera")).toBeVisible();
  await context.setOffline(true);

  // Take two things, and bring one of them back with a photo.
  await tab(page, "Scan");
  await holdUp(page, labelOf(camera));
  await page.getByRole("button", { name: "Take it" }).click();
  await expect(page.getByText(/saved on this phone/)).toBeVisible();
  await page.getByRole("button", { name: "Scan the next one" }).click();
  await holdUp(page, labelOf(lens));
  await expect(page.getByRole("heading", { name: "Blue test lens" })).toBeVisible();
  await page.getByRole("button", { name: "Take it" }).click();
  await page.getByRole("button", { name: "Scan the next one" }).click();
  await holdUp(page, labelOf(camera));
  await expect(page.getByRole("heading", { name: "Red test camera" })).toBeVisible();
  await page.getByRole("textbox").fill("Scratch next to the mount");
  await page.getByRole("switch", { name: "It needs a repair" }).click();
  await page.getByRole("button", { name: "Add a photo" }).click();
  await page.getByRole("button", { name: "Take the photo" }).click();
  await expect(page.getByRole("img", { name: "Photo 1" })).toBeVisible();
  await page.getByRole("button", { name: "Return it" }).click();
  await expect(page.getByText("It's being repaired.")).toBeVisible();
  await page.getByRole("button", { name: "Scan the next one" }).click();
  await tab(page, "Waiting");
  await expect(page.getByRole("heading", { name: "3 things are waiting" })).toBeVisible();
  expect((await company.item(camera.id)).status).toBe("AVAILABLE");

  // The app is closed and opened again, and then the phone gets a signal.
  await context.setOffline(false);
  await page.reload();
  await expect(page.getByRole("heading", { name: "Nothing is waiting" })).toBeVisible();

  expect((await company.item(camera.id)).status).toBe("MAINTENANCE");
  expect((await company.item(lens.id)).status).toBe("CHECKED_OUT");
  const returned = await company.lastCheckOut(camera.asset_tag);
  expect(returned.condition_note).toBe("Scratch next to the mount");
  expect(returned.photos).toHaveLength(1);
  await expect
    .poll(async () => (await company.lastCheckOut(camera.asset_tag)).photos[0]?.status)
    .toBe("READY");
});

test("two people take the same item, and the second one hears about it", async ({
  page,
  context,
}) => {
  const camera = await company.addItem("Red test camera");
  await signIn(page);
  await tab(page, "Items");
  await expect(page.getByText("Red test camera")).toBeVisible();
  await context.setOffline(true);
  await tab(page, "Scan");
  await holdUp(page, labelOf(camera));
  await page.getByRole("button", { name: "Take it" }).click();
  await expect(page.getByText(/^You have it until/)).toBeVisible();

  await company.takenByAsha(camera.asset_tag);
  await context.setOffline(false);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));

  await expect(page.getByText("You couldn't take it")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText("This item isn't available right now.")).toBeVisible();
  await page.getByRole("button", { name: "Got it" }).click();
  await expect(page.getByText(/^Asha \w+ has it until/)).toBeVisible();
});

test("things that aren't labels say so, and a code can be typed", async ({ page }) => {
  const camera = await company.addItem("Red test camera");
  await signIn(page);
  await holdUp(page, "https://example.com/menu");
  await expect(page.getByText("This isn't a Kitroom label.")).toBeVisible();
  await holdUp(page, null);

  await page.getByRole("button", { name: "Type the code instead" }).click();
  await page.getByRole("textbox").fill(camera.label_code.toLowerCase());
  await page.getByRole("button", { name: "Find it" }).click();
  await expect(page.getByRole("heading", { name: "Red test camera" })).toBeVisible();
});

test("signing out forgets everything on the phone", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "Your account" }).click();
  await expect(page.getByRole("heading", { name: "Meera Iyer" })).toBeVisible();
  await page.getByRole("button", { name: "Sign out" }).click();
  await expect(page.getByRole("button", { name: "Scan a sign-in code" })).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage))).toEqual([]);
});
