import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { AccountScreen } from "@/screens/account-screen";

export const metadata: Metadata = { title: "Your account" };

export default function Page() {
  return (
    <Prefetched load={(cache, queries) => [cache.fetchQuery(queries.login())]}>
      <AccountScreen />
    </Prefetched>
  );
}
