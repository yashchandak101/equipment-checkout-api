import type { Metadata } from "next";
import { Prefetched } from "@/api/prefetch";
import { ReportsScreen } from "@/screens/reports-screen";

export const metadata: Metadata = { title: "Reports" };

export default function Page() {
  return (
    <Prefetched
      load={(cache, queries) => [
        cache.fetchQuery(queries.monthReport()),
        cache.fetchQuery(queries.usageReport(90)),
      ]}
    >
      <ReportsScreen />
    </Prefetched>
  );
}
