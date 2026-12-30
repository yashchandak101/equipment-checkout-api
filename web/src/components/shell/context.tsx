"use client";

import { createContext, type ReactNode, use, useEffect, useMemo, useState } from "react";
import type { Schemas } from "@/api/queries";

type Me = Schemas["Me"];
type Here = {
  me: Me;
  timeZone: string;
  /** Where the phone app finds the API. */
  publicApiUrl: string;
  /** Demo companies can do everything except send emails. */
  isDemo: boolean;
  can: (permission: Schemas["Permission"]) => boolean;
};

const HereContext = createContext<Here | null>(null);
const NowContext = createContext(0);

type Props = { me: Me; publicApiUrl: string; startedAt: number; children: ReactNode };

export function HereProvider({ me, publicApiUrl, startedAt, children }: Props) {
  const here = useMemo<Here>(
    () => ({
      me,
      timeZone: me.company.timezone,
      publicApiUrl,
      isDemo: me.company.demo_ends_at !== null,
      can: (permission) => me.permissions.includes(permission),
    }),
    [me, publicApiUrl],
  );
  // The first render uses the server's clock, so both write "2 hours late" and not 2 and 3.
  const [now, setNow] = useState(startedAt);
  useEffect(() => {
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(timer);
  }, []);
  return (
    <HereContext value={here}>
      <NowContext value={now}>{children}</NowContext>
    </HereContext>
  );
}

/** Who is signed in, at which company, and what they may do there. */
export function useHere(): Here {
  const here = use(HereContext);
  if (!here) {
    throw new Error("useHere only works on pages behind the sign-in");
  }
  return here;
}

/** The time now. Whatever uses it updates twice a minute. */
export const useNow = () => use(NowContext);
