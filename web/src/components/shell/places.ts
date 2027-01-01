"use client";

import { usePathname } from "next/navigation";
import type { Schemas } from "@/api/queries";
import { useHere } from "./context";

type Place = {
  href: string;
  name: string;
  needs?: Schemas["Permission"];
  /** Another page that belongs to it. */
  also?: string;
  /** Not every installation has what this page needs. */
  isThere?: (me: Schemas["Me"]) => boolean;
};

const PLACES: Place[] = [
  { href: "/board", name: "Board" },
  { href: "/ask", name: "Ask", isThere: (me) => me.company.uses_assistant },
  { href: "/equipment", name: "Equipment" },
  { href: "/check-outs", name: "Check-outs" },
  { href: "/bookings", name: "Bookings" },
  { href: "/manuals", name: "Manuals" },
  { href: "/map", name: "Map", needs: "track_items", isThere: (me) => me.has_tracking },
  { href: "/rentals", name: "Rentals", needs: "manage_rentals" },
  { href: "/customers", name: "Customers", needs: "manage_rentals" },
  { href: "/shop", name: "Shop", needs: "manage_rentals", also: "/new-products" },
  { href: "/money", name: "Money", needs: "manage_rentals" },
  { href: "/reports", name: "Reports", needs: "view_reports" },
  { href: "/people", name: "People", needs: "manage_people" },
  { href: "/activity", name: "Activity", needs: "view_reports" },
  { href: "/settings", name: "Settings", needs: "manage_assets" },
];
/** The pages that this person may open. */
export function usePlaces() {
  const { me, can } = useHere();
  const pathname = usePathname();
  const open = PLACES.filter(({ needs }) => !needs || can(needs));
  return open
    .filter(({ isThere }) => !isThere || isThere(me))
    .map((place) => ({
      ...place,
      isHere:
        pathname === place.href || pathname === place.also || pathname.startsWith(`${place.href}/`),
    }));
}
