"use client";

import { usePathname } from "next/navigation";
import type { Schemas } from "@/api/queries";
import { useHere } from "./context";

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
/** The pages that this person may open. */
export function usePlaces() {
  const { can } = useHere();
  const pathname = usePathname();
  return PLACES.filter(({ needs }) => !needs || can(needs)).map((place) => ({
    ...place,
    isHere: pathname === place.href || pathname.startsWith(`${place.href}/`),
  }));
}
