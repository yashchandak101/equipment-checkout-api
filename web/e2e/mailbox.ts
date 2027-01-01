import { type APIRequestContext, expect } from "@playwright/test";

/** Where emails arrive instead of at real people, see docker-compose.yml. */
const MAILBOX = process.env.MAIL_URL ?? "http://localhost:1080";

type Email = { id: string; subject: string; text: string; to: { address: string }[] };

/** The newest email to this address with this subject, as soon as it's there. */
export async function emailTo(request: APIRequestContext, address: string, subject: RegExp) {
  let found: Email | undefined;
  await expect(async () => {
    const answer = await request.get(`${MAILBOX}/api/email`);
    const all = (await answer.json()) as Email[];
    found = all.findLast(
      ({ to, ...email }) => to[0]?.address === address && subject.test(email.subject),
    );
    expect(found, `an email to ${address} about ${subject}`).toBeDefined();
  }).toPass({ timeout: 15_000 });
  return (found as Email).text;
}

/** The link in an email, as an address on this site. */
export function linkIn(text: string): string {
  const { pathname, search } = new URL(text.match(/https?:\/\/\S+/)?.[0] ?? "");
  return pathname + search;
}
