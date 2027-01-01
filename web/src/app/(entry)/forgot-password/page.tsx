import type { Metadata } from "next";
import Link from "next/link";
import { ForgotPasswordForm } from "@/components/landing/entry-forms";

export const metadata: Metadata = { title: "Choose a new password" };

export default function Page() {
  return (
    <>
      <h1 className="title text-3xl">Choose a new password</h1>
      <p className="mt-2 mb-7 text-base text-soft">
        We'll send a link to the email that you sign in with.
      </p>
      <ForgotPasswordForm />
      <p className="mt-6 text-soft">
        <Link href="/sign-in" className="font-semibold text-ink underline underline-offset-3">
          Back to sign in
        </Link>
      </p>
    </>
  );
}
