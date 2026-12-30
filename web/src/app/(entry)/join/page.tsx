import type { Metadata } from "next";
import { ApiError, unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { JoinForm } from "@/components/landing/entry-forms";

export const metadata: Metadata = { title: "Join a company" };

export default async function Page({ searchParams }: PageProps<"/join">) {
  const { token } = await searchParams;
  const invitation = await preview(typeof token === "string" ? token : "");
  if (typeof invitation === "string") {
    return (
      <>
        <h1 className="title text-3xl">This invitation doesn't work</h1>
        <p className="mt-3 text-base text-soft">{invitation}</p>
      </>
    );
  }
  return (
    <>
      <h1 className="title text-3xl">Join {invitation.company.name}</h1>
      <p className="mt-2 mb-7 text-base text-soft">
        You're joining as {invitation.full_name}, with {invitation.email}.
      </p>
      <JoinForm token={String(token)} hasAccount={invitation.has_account} />
    </>
  );
}

/** The invitation, or the reason why it can't be used. */
async function preview(token: string) {
  try {
    const client = await serverApi();
    return await unwrap(client.POST("/api/v1/invitations/preview/", { body: { token } }));
  } catch (error) {
    if (error instanceof ApiError && error.status < 500) {
      return "It was used already, or it's older than 7 days. Ask whoever invited you for a new one.";
    }
    throw error;
  }
}
