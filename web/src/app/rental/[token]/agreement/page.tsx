import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { ApiError, unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { Providers } from "@/components/shell/providers";
import { AgreementScreen } from "@/screens/shop/agreement-screen";

export const metadata: Metadata = {
  title: "Rental agreement",
  robots: { index: false },
  referrer: "no-referrer",
};

type Props = { params: Promise<{ token: string }> };

export default async function Page({ params }: Props) {
  const { token } = await params;
  const draft = await unwrap(
    (await serverApi()).GET("/api/v1/rental-links/{token}/agreement/", {
      params: { path: { token } },
    }),
  ).catch((error: unknown) => {
    // They've signed already, or there's nothing to sign. Their page says what's next.
    if (error instanceof ApiError && error.status === 404) {
      redirect(`/rental/${token}`);
    }
    throw error;
  });
  return (
    <Providers>
      <AgreementScreen key={draft.fingerprint} token={token} draft={draft} />
    </Providers>
  );
}
