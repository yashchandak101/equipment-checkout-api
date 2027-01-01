import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { AskScreen } from "@/screens/ask-screen";

export const metadata: Metadata = { title: "Ask" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchInfiniteQuery(queries.conversations()),
        cache.fetchQuery(queries.assistant()),
      ]}
    >
      <AskScreen />
    </Prefetched>
  );
}
