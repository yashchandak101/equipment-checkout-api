"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, useTransition } from "react";
import type { Schemas } from "@/api/queries";
import { PhoneDialog } from "@/components/actions/phone-dialog";
import { Bars, Check, Chevron, Mark } from "@/components/ui/icons";
import { Menu, MenuHeading, MenuItem, MenuLine } from "@/components/ui/menu";
import { sayProblem } from "@/components/ui/messages";
import { cx } from "@/lib/cx";
import { duration } from "@/lib/time";
import { seeDemoAs, signOut, switchCompany } from "@/session/actions";
import { useHere, useNow } from "./context";

type Place = { href: string; name: string; needs?: Schemas["Permission"] };

const PLACES: Place[] = [
  { href: "/board", name: "Board" },
  { href: "/equipment", name: "Equipment" },
  { href: "/check-outs", name: "Check-outs" },
  { href: "/bookings", name: "Bookings" },
  { href: "/rentals", name: "Rentals", needs: "manage_rentals" },
  { href: "/shop", name: "Shop", needs: "manage_rentals" },
  { href: "/money", name: "Money", needs: "manage_rentals" },
  { href: "/people", name: "People", needs: "manage_people" },
  { href: "/activity", name: "Activity", needs: "view_reports" },
  { href: "/settings", name: "Settings", needs: "manage_assets" },
];
const ON_PHONES = 4;

export const ROLE_NAMES: Record<Schemas["Role"], string> = {
  OWNER: "Owner",
  MANAGER: "Manager",
  MEMBER: "Member",
};

function usePlaces() {
  const { can } = useHere();
  const pathname = usePathname();
  return PLACES.filter(({ needs }) => !needs || can(needs)).map((place) => ({
    ...place,
    isHere: pathname === place.href || pathname.startsWith(`${place.href}/`),
  }));
}

/** Runs something that changes who's signed in, and says so if it fails. */
function useSessionChange() {
  const [isChanging, start] = useTransition();
  const change = (action: () => Promise<void>) =>
    start(async () => {
      try {
        await action();
      } catch (error) {
        if (isRedirect(error)) {
          throw error;
        }
        sayProblem(error);
      }
    });
  return { isChanging, change };
}

const isRedirect = (error: unknown) =>
  typeof error === "object" && error !== null && "digest" in error;

export function SideNav() {
  const places = usePlaces();
  return (
    <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r border-rule bg-paper lg:flex">
      <Link href="/board" className="flex items-center gap-2.5 px-5 pt-5 pb-4">
        <Mark className="size-7" />
        <span className="title text-lg">Kitroom</span>
      </Link>
      <div className="px-3">
        <CompanyMenu />
      </div>
      <nav aria-label="Main" className="mt-4 flex flex-col gap-0.5 px-3">
        {places.map(({ href, name, isHere }) => (
          <Link
            key={href}
            href={href}
            aria-current={isHere ? "page" : undefined}
            className={cx(
              "rounded-md px-3 py-2",
              isHere ? "bg-enamel font-semibold" : "text-soft hover:bg-bench hover:text-ink",
            )}
          >
            {name}
          </Link>
        ))}
      </nav>
      <div className="mt-auto border-t border-rule p-3">
        <PersonMenu />
      </div>
    </aside>
  );
}

export function PhoneNav() {
  const places = usePlaces();
  const shown = places.slice(0, ON_PHONES);
  const rest = places.slice(ON_PHONES);
  return (
    <>
      <header className="flex items-center justify-between gap-3 border-b border-rule bg-paper px-4 py-2.5 lg:hidden">
        <Link href="/board" aria-label="Kitroom, to the board">
          <Mark className="size-7" />
        </Link>
        <div className="min-w-0 grow">
          <CompanyMenu />
        </div>
        <PersonMenu short />
      </header>
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 flex border-t border-rule bg-paper pb-[env(safe-area-inset-bottom)] lg:hidden"
      >
        {shown.map(({ href, name, isHere }) => (
          <Link
            key={href}
            href={href}
            aria-current={isHere ? "page" : undefined}
            className={cx(
              "grow border-t-3 px-1 pt-2.5 pb-3 text-center text-xs",
              isHere ? "border-wall font-semibold" : "border-transparent text-soft",
            )}
          >
            {name}
          </Link>
        ))}
        {rest.length > 0 && (
          <Menu
            label="More pages"
            side="top"
            triggerClassName="grid w-14 place-items-center text-soft"
            trigger={<Bars />}
          >
            {rest.map(({ href, name }) => (
              <MenuItem key={href} render={<Link href={href} />}>
                {name}
              </MenuItem>
            ))}
          </Menu>
        )}
      </nav>
    </>
  );
}

function CompanyMenu() {
  const { me } = useHere();
  const { isChanging, change } = useSessionChange();
  if (me.companies.length < 2) {
    return <p className="truncate px-3 py-1.5 font-semibold">{me.company.name}</p>;
  }
  return (
    <Menu
      align="start"
      triggerClassName={cx(
        "flex w-full items-center justify-between gap-2 rounded-md px-3 py-1.5 text-left font-semibold hover:bg-bench",
        isChanging && "animate-pulse",
      )}
      trigger={
        <>
          <span className="truncate">{me.company.name}</span>
          <Chevron />
        </>
      }
    >
      <MenuHeading>Switch company</MenuHeading>
      {me.companies.map(({ slug, name }) => (
        <MenuItem key={slug} onClick={() => change(() => switchCompany(slug))}>
          {name}
          {slug === me.company.slug && <Check />}
        </MenuItem>
      ))}
    </Menu>
  );
}

function PersonMenu({ short }: { short?: boolean }) {
  const { me } = useHere();
  const { change } = useSessionChange();
  const [isLinking, setIsLinking] = useState(false);
  return (
    <>
      <Menu
        label={short ? `Your account, ${me.full_name}` : undefined}
        side={short ? "bottom" : "top"}
        align={short ? "end" : "start"}
        triggerClassName={
          short
            ? "tag-text grid size-9 place-items-center rounded-tag bg-enamel text-sm"
            : "flex w-full items-center justify-between gap-2 rounded-md px-3 py-1.5 text-left hover:bg-bench"
        }
        trigger={
          short ? (
            initials(me.full_name)
          ) : (
            <>
              <span className="min-w-0">
                <span className="block truncate font-semibold">{me.full_name}</span>
                <span className="block text-xs text-soft">{ROLE_NAMES[me.role]}</span>
              </span>
              <Chevron />
            </>
          )
        }
      >
        <MenuHeading>{me.email}</MenuHeading>
        <MenuLine />
        <MenuItem onClick={() => setIsLinking(true)}>Use it on your phone</MenuItem>
        <MenuItem onClick={() => change(signOut)}>Sign out</MenuItem>
      </Menu>
      <PhoneDialog open={isLinking} onOpenChange={setIsLinking} />
    </>
  );
}

/** The accounts that every demo company starts with, see backend/companies/demo.py. */
const DEMO_PEOPLE = [
  { code: "EMP-001", name: "Meera, the owner" },
  { code: "EMP-002", name: "Arjun, a manager" },
  { code: "EMP-003", name: "Asha, a member" },
];

export function DemoBar() {
  const { me } = useHere();
  const now = useNow();
  const { isChanging, change } = useSessionChange();
  if (!me.company.demo_ends_at) {
    return null;
  }
  const left = Date.parse(me.company.demo_ends_at) - now;
  const seenAs = DEMO_PEOPLE.find(({ code }) => code === me.employee_code);
  return (
    <aside
      aria-label="Demo"
      className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 bg-tape px-4 py-2 text-xs sm:px-8"
    >
      <p>
        <strong>This demo company is yours.</strong> You see it as {seenAs?.name ?? me.full_name}.{" "}
        {left > 0 ? `It's erased in ${duration(left)}.` : "It's about to be erased."}
      </p>
      <Menu
        triggerClassName={cx(
          "flex items-center gap-1 font-semibold underline underline-offset-3",
          isChanging && "animate-pulse",
        )}
        trigger={
          <>
            See it as someone else <Chevron />
          </>
        }
      >
        {DEMO_PEOPLE.map(({ code, name }) => (
          <MenuItem key={code} onClick={() => change(() => seeDemoAs(code))}>
            {name}
            {code === me.employee_code && <Check />}
          </MenuItem>
        ))}
      </Menu>
    </aside>
  );
}

export function initials(fullName: string): string {
  const words = fullName.trim().split(/\s+/);
  const letters = words.length > 1 ? [words[0], words.at(-1)] : words;
  return letters.map((word) => word?.[0]?.toUpperCase() ?? "").join("");
}
