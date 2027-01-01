import type { APIRequestContext, Page } from "@playwright/test";
import { expectNoBarriers } from "./barriers";
import { codeFor } from "./codes";
import { emailTo, linkIn } from "./mailbox";
import { expect, test } from "./session";

const PASSWORD = "a-long-test-password";

/** Someone with a company of their own, whose email is confirmed. */
async function signUp(page: Page, request: APIRequestContext): Promise<string> {
  const email = `nadia-${Date.now()}-${test.info().parallelIndex}@example.com`;
  await page.goto("/sign-up");
  await page.getByLabel("Company name").fill("Nadia Films");
  await page.getByLabel("Your name").fill("Nadia Khan");
  await page.getByLabel("Work email").fill(email);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Create company" }).click();
  await expect(page.getByText(`Please open the link that we sent to ${email}.`)).toBeVisible();

  await page.goto(linkIn(await emailTo(request, email, /your email/)));
  await page.getByRole("button", { name: "Yes, it's mine" }).click();
  await page.getByRole("link", { name: "Open Kitroom" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByText("Please open the link")).toHaveCount(0);
  return email;
}

async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

const signOut = async (page: Page) => {
  await page.getByRole("button", { name: /Nadia Khan/ }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL("/");
};

test("an owner invites a colleague, who joins from the email", async ({
  page,
  request,
  browser,
}) => {
  await signUp(page, request);
  const email = `rohan-${Date.now()}@example.com`;
  await page.goto("/people");
  await page.getByRole("button", { name: "Add person" }).click();
  const dialog = page.getByRole("dialog", { name: "Add a person" });
  await dialog.getByLabel("Name").fill("Rohan Gupta");
  await dialog.getByLabel("Email").fill(email);
  await dialog.getByRole("button", { name: "Add person" }).click();
  await expect(page.getByText("Sent an invitation.")).toBeVisible();

  const rohan = await (await browser.newContext()).newPage();
  await rohan.goto(linkIn(await emailTo(request, email, /invited you/)));
  await rohan.getByLabel("Choose a password").fill(PASSWORD);
  await rohan.getByRole("button", { name: "Join" }).click();
  await expect(rohan).toHaveURL("/board");
  await expect(rohan.getByText("Nadia Films").first()).toBeVisible();
  await rohan.context().close();
});

test("someone who forgot their password gets back in with their email", async ({
  page,
  request,
}) => {
  const email = await signUp(page, request);
  await signOut(page);
  await signIn(page, email, "not-sure-any-more");
  await expect(page.getByRole("main").getByRole("alert")).toContainText("don't match an account");
  // What they typed is still there.
  await expect(page.getByLabel("Email")).toHaveValue(email);

  await page.getByRole("link", { name: "I forgot my password" }).click();
  await page.getByLabel("Email").fill(email);
  await page.getByRole("button", { name: "Send me a link" }).click();
  await expect(page.getByRole("status")).toContainText("a link is on its way");

  const link = linkIn(await emailTo(request, email, /new password/));
  await page.goto(link);
  await page.getByLabel("New password").fill("password123");
  await page.getByRole("button", { name: "Save the new password" }).click();
  await expect(page.getByText("This password is too common.")).toBeVisible();
  await page.getByLabel("New password").fill("a-password-to-remember");
  await page.getByRole("button", { name: "Save the new password" }).click();
  await expect(page.getByRole("status")).toContainText("Your new password is saved");

  await signIn(page, email, "a-password-to-remember");
  await expect(page).toHaveURL("/board");

  await page.goto(link);
  await page.getByLabel("New password").fill("another-one-to-remember");
  await page.getByRole("button", { name: "Save the new password" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "This link was used or is too old",
  );
});

test("with the second step, a password isn't enough", async ({ page, request }) => {
  const email = await signUp(page, request);
  await page.getByRole("button", { name: /Nadia Khan/ }).click();
  await page.getByRole("menuitem", { name: "Your account" }).click();
  await page.getByRole("button", { name: "Turn it on" }).click();

  const dialog = page.getByRole("dialog");
  const shown = await dialog.getByText(/^([A-Z2-7]{4} ?){8}$/).innerText();
  const secret = shown.replaceAll(" ", "");
  await expectNoBarriers(page);
  await dialog.getByLabel("The code that the app shows now").fill("000000");
  await dialog.getByRole("button", { name: "Turn it on" }).click();
  await expect(dialog.getByRole("alert")).toContainText("That code is wrong or too old");
  await dialog.getByLabel("The code that the app shows now").fill(codeFor(secret, -1));
  await dialog.getByRole("button", { name: "Turn it on" }).click();
  await expect(dialog.getByRole("listitem")).toHaveCount(10);
  await expectNoBarriers(page);
  const recoveryCode = await dialog.getByRole("listitem").first().innerText();
  await dialog.getByRole("button", { name: "I have them" }).click();
  await expect(page.getByText("You have 10 recovery codes left.")).toBeVisible();

  await signOut(page);
  await signIn(page, email);
  const code = page.getByLabel("The code from your authenticator app");
  await expect(code).toBeFocused();
  await expectNoBarriers(page);
  await code.fill("123456");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("main").getByRole("alert")).toContainText(
    "That code is wrong or too old",
  );
  await expect(code).toHaveValue("");
  await code.fill(codeFor(secret));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/board");

  // The phone fell into a river.
  await signOut(page);
  await signIn(page, email);
  await page.getByRole("button", { name: "I don't have my phone" }).click();
  await page.getByLabel("A recovery code").fill(recoveryCode.toLowerCase());
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page).toHaveURL("/board");

  await page.goto("/account");
  await expect(page.getByText("You have 9 recovery codes left.")).toBeVisible();
  await page.getByRole("button", { name: "Turn it off" }).click();
  await dialog.getByLabel("Your password").fill(PASSWORD);
  await dialog.getByRole("button", { name: "Turn it off" }).click();
  await expect(page.getByText("It's off.")).toBeVisible();
});

test("a lost laptop is signed out, and this one isn't", async ({ page, request, browser }) => {
  const email = await signUp(page, request);
  const lost = await (await browser.newContext()).newPage();
  await signIn(lost, email);
  await expect(lost).toHaveURL("/board");

  await page.goto("/account");
  await page.getByRole("button", { name: "Sign out everywhere else" }).click();
  await expect(page.getByText("Signed out everywhere else.")).toBeVisible();
  await lost.goto("/equipment");
  await expect(lost).toHaveURL(/\/sign-in/);
  await page.goto("/equipment");
  await expect(page).toHaveURL("/equipment");

  // A new password does the same.
  await signIn(lost, email);
  await expect(lost).toHaveURL("/board");
  await page.goto("/account");
  await page.getByLabel("Your password now").fill(PASSWORD);
  await page.getByLabel("New password").fill("a-password-to-remember");
  await page.getByRole("button", { name: "Save the new password" }).click();
  await expect(page.getByText("Saved your new password.")).toBeVisible();
  await expect(page.getByRole("textbox", { name: "New password" })).toHaveValue("");
  await lost.goto("/equipment");
  await expect(lost).toHaveURL(/\/sign-in/);
  await page.goto("/equipment");
  await expect(page).toHaveURL("/equipment");
  await lost.context().close();
});

test("a demo has no password, and says so", async ({ demo: page }) => {
  await page.goto("/account");
  await expect(page.getByText("People in a demo don't have a password")).toBeVisible();
});
