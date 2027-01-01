import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { AskScreen } from "@/screens/ask-screen";

export const metadata: Metadata = { title: "Ask" };

type Props = { params: Promise<{ id: string }> };

export default async function Page({ params }: Props) {
  const { id } = await params;
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.conversation(id)),
        cache.fetchQuery(queries.assistant()),
      ]}
    >
      <AskScreen key={id} conversation={id} />
    </Prefetched>
  );
}
