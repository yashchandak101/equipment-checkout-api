"use server";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { ApiError, unwrap } from "@/api/problem";
import type { components } from "@/api/schema";
import { serverApi } from "@/api/server";
import { ACCESS, REFRESH, sessionCookies } from "./cookies";

export type FormState = { message?: string; fields?: Record<string, string> };

async function open(session: components["schemas"]["SignedIn"]): Promise<void> {
  const jar = await cookies();
  for (const cookie of sessionCookies(session)) {
    jar.set(cookie);
  }
}

function problemIn(error: unknown): FormState {
  if (error instanceof ApiError) {
    const hasFields = Object.keys(error.fields).length > 0;
    return hasFields ? { fields: error.fields } : { message: error.message };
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
  const body = { email: text(form, "email"), password: text(form, "password") };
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
  const body = { token: text(form, "token"), password: text(form, "password") };
  try {
    await open(await unwrap((await serverApi()).POST("/api/v1/invitations/accept/", { body })));
  } catch (error) {
    return problemIn(error);
  }
  redirect("/board");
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
  const jar = await cookies();
  jar.delete(ACCESS);
  jar.delete(REFRESH);
  redirect("/");
}
