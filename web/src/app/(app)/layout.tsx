import type { ReactNode } from "react";
import { explain } from "@/api/prefetch";
import { unwrap } from "@/api/problem";
import { serverApi } from "@/api/server";
import { HereProvider } from "@/components/shell/context";
import { LiveUpdates } from "@/components/shell/live-updates";
import { ConfirmBar, DemoBar, PhoneNav, SideNav } from "@/components/shell/nav";
import { Providers } from "@/components/shell/providers";
import { env } from "@/lib/env";

export default async function AppLayout({ children }: { children: ReactNode }) {
  const me = await unwrap((await serverApi()).GET("/api/v1/me/")).catch(explain);
  return (
    // Another company or person means other data, so nothing may stay in the browser's cache.
    <Providers key={`${me.company.slug} ${me.employee_code}`}>
      <HereProvider me={me} publicApiUrl={env.publicApiUrl} startedAt={Date.now()}>
        <a
          href="#content"
          className="sr-only z-60 rounded-md bg-ink px-4 py-2 text-white focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
        >
          Skip to the content
        </a>
        <div className="flex">
          <SideNav />
          <div className="min-w-0 grow">
            <DemoBar />
            <ConfirmBar />
            <PhoneNav />
            <main id="content" className="px-4 pt-7 pb-28 sm:px-8 lg:pt-10 lg:pb-16">
              <div className="mx-auto max-w-6xl">{children}</div>
            </main>
          </div>
        </div>
        <LiveUpdates url={env.liveUrl} />
      </HereProvider>
    </Providers>
  );
}
