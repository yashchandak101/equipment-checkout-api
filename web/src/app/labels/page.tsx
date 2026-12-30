import type { Metadata } from "next";
import { explain, Prefetched } from "@/api/prefetch";
import { unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { Providers } from "@/components/shell/providers";
import { env } from "@/lib/env";
import { LabelsScreen } from "@/screens/labels-screen";

export const metadata: Metadata = { title: "Print labels" };

/** Outside the usual frame, because everything on this page except the labels is hidden in print. */
export default async function Page({ searchParams }: PageProps<"/labels">) {
  const { item } = await searchParams;
  const me = await unwrap((await serverApi()).GET("/api/v1/me/")).catch(explain);
  return (
    <Providers>
      <Prefetched load={(cache, queries) => [cache.fetchQuery(queries.board())]}>
        <LabelsScreen
          company={me.company.name}
          address={env.webUrl}
          only={typeof item === "string" ? Number(item) : undefined}
        />
      </Prefetched>
    </Providers>
  );
}
