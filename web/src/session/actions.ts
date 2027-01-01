"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { ApiError, unwrap } from "@/api/problem";
import type { components } from "@/api/schema";
import { serverApi } from "@/api/server";
import { ACCESS, REFRESH, sessionCookies } from "./cookies";

export type FormState = {
  message?: string;
  fields?: Record<string, string>;
  /** The password is right, and this account has a second step. */
  needsCode?: boolean;
  isDone?: boolean;
};

async function open(session: components["schemas"]["SignedIn"]): Promise<void> {
  const jar = await cookies();
  for (const cookie of sessionCookies(session)) {
    jar.set(cookie);
  }
}

function problemIn(error: unknown): FormState {
  if (error instanceof ApiError) {
    if (error.code === "code_needed") {
      return { needsCode: true };
    }
    const hasFields = Object.keys(error.fields).length > 0;
    return hasFields
      ? { fields: error.fields }
      : { message: error.message, needsCode: error.code === "wrong_code" };
  }
  return { message: "Kitroom can't be reached right now. Try again in a moment." };
}

const text = (form: FormData, name: string) => String(form.get(name) ?? "");

/** Only addresses on this site. Otherwise a link could sign you in and send you elsewhere. */
function placeAfterwards(form: FormData): string {
  const next = text(form, "next");
  return /^\/(?![/\\])/.test(next) ? next : "/board";
}

export async function signIn(_: FormState, form: FormData): Promise<FormState> {
  const body = {
    email: text(form, "email"),
    password: text(form, "password"),
    code: text(form, "code"),
  };
  try {
    await open(await unwrap((await serverApi()).POST("/api/v1/auth/token/", { body })));
  } catch (error) {
    return problemIn(error);
  }
  redirect(placeAfterwards(form));
}

export async function signUp(_: FormState, form: FormData): Promise<FormState> {
  const body = {
    company_name: text(form, "company_name"),
    full_name: text(form, "full_name"),
    email: text(form, "email"),
    password: text(form, "password"),
  };
  try {
    await open(await unwrap((await serverApi()).POST("/api/v1/signup/", { body })));
  } catch (error) {
    return problemIn(error);
  }
  redirect("/board");
}

export async function join(_: FormState, form: FormData): Promise<FormState> {
  const body = {
    token: text(form, "token"),
    password: text(form, "password"),
    code: text(form, "code"),
  };
  try {
    await open(await unwrap((await serverApi()).POST("/api/v1/invitations/accept/", { body })));
  } catch (error) {
    return problemIn(error);
  }
  redirect("/board");
}

export async function forgotPassword(_: FormState, form: FormData): Promise<FormState> {
  const body = { email: text(form, "email") };
  try {
    await unwrap((await serverApi()).POST("/api/v1/auth/forgot-password/", { body }));
  } catch (error) {
    return problemIn(error);
  }
  return { isDone: true };
}

export async function resetPassword(_: FormState, form: FormData): Promise<FormState> {
  const body = { token: text(form, "token"), password: text(form, "password") };
  try {
    await unwrap((await serverApi()).POST("/api/v1/auth/reset-password/", { body }));
  } catch (error) {
    return problemIn(error);
  }
  await forgetSession();
  redirect("/sign-in?new-password");
}

export async function confirmEmail(_: FormState, form: FormData): Promise<FormState> {
  const body = { token: text(form, "token") };
  try {
    await unwrap((await serverApi()).POST("/api/v1/auth/confirm-email/", { body }));
  } catch (error) {
    return problemIn(error);
  }
  return { isDone: true };
}

/** The answer has new tokens, because all the others stop working. */
export async function changePassword(_: FormState, form: FormData): Promise<FormState> {
  const body = { current: text(form, "current"), password: text(form, "password") };
  try {
    await open(await unwrap((await serverApi()).POST("/api/v1/me/password/", { body })));
  } catch (error) {
    return problemIn(error);
  }
  return { isDone: true };
}

export async function signOutEverywhere(_: FormState, __: FormData): Promise<FormState> {
  try {
    await open(await unwrap((await serverApi()).POST("/api/v1/me/sign-out-everywhere/")));
  } catch (error) {
    return problemIn(error);
  }
  return { isDone: true };
}

export async function openDemo(): Promise<FormState> {
  try {
    await open(await unwrap((await serverApi()).POST("/api/v1/demo/")));
  } catch (error) {
    return problemIn(error);
  }
  redirect("/board");
}

export async function seeDemoAs(employeeCode: string): Promise<void> {
  const body = { employee_code: employeeCode };
  await open(await unwrap((await serverApi()).POST("/api/v1/demo/person/", { body })));
  redirect("/board");
}

export async function switchCompany(company: string): Promise<void> {
  await open(await unwrap((await serverApi()).POST("/api/v1/auth/switch/", { body: { company } })));
  redirect("/board");
}

export async function signOut(): Promise<void> {
  const refresh = (await cookies()).get(REFRESH)?.value;
  if (refresh) {
    try {
      await (await serverApi()).POST("/api/v1/auth/sign-out/", { body: { refresh } });
    } catch {
      // Forgetting it here still signs out this browser.
    }
  }
  await forgetSession();
  redirect("/");
}

async function forgetSession(): Promise<void> {
  const jar = await cookies();
  jar.delete(ACCESS);
  jar.delete(REFRESH);
}
