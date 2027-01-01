import type { Metadata } from "next";
import Link from "next/link";
import { ResetPasswordForm } from "@/components/landing/entry-forms";

export const metadata: Metadata = { title: "Choose a new password" };

export default async function Page({ searchParams }: PageProps<"/reset-password">) {
  const { token } = await searchParams;
  return (
    <>
      <h1 className="title text-3xl">Choose a new password</h1>
      <p className="mt-2 mb-7 text-base text-soft">
        Everyone who's signed in to your account is signed out then, also on your other devices.
      </p>
      <ResetPasswordForm token={typeof token === "string" ? token : ""} />
      <p className="mt-6 text-soft">
        Is the link too old?{" "}
        <Link
          href="/forgot-password"
          className="font-semibold text-ink underline underline-offset-3"
        >
          Get a new one
        </Link>
      </p>
    </>
  );
}
