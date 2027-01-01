import type { Metadata } from "next";
import { ConfirmEmailForm } from "@/components/landing/entry-forms";

export const metadata: Metadata = { title: "Confirm your email" };

export default async function Page({ searchParams }: PageProps<"/confirm-email">) {
  const { token } = await searchParams;
  return (
    <>
      <h1 className="title text-3xl">Is this your email?</h1>
      <p className="mt-2 mb-7 text-base text-soft">
        Someone signed up at Kitroom with it. If that wasn't you, close this page.
      </p>
      <ConfirmEmailForm token={typeof token === "string" ? token : ""} />
    </>
  );
}
