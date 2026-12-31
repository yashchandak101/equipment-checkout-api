import type { components } from "@/api/schema";

type Event = components["schemas"]["Event"];

const text = (value: unknown) => (typeof value === "string" ? value : "");
const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

/**
 * One line for the history: what happened, to go after the name of whoever did it. On an item's
 * own page, "it" is enough.
 */
export function sentenceFor(
  event: Pick<Event, "type" | "data" | "actor">,
  item = text((event.data as Record<string, unknown> | null)?.asset_tag),
): string {
  const data = (event.data ?? {}) as Record<string, unknown>;
  const person = text(data.full_name) || text(data.employee_code);
  // Managers act for other people. Then it matters who has the item, not only who clicked.
  const holder = text(data.employee_name) || (data.rental ? "a customer" : "");
  const forWhom = holder && holder !== event.actor ? holder : "";
  switch (event.type) {
    case "checkout.created":
      return forWhom ? `gave ${item} to ${forWhom}` : `took ${item}`;
    case "checkout.returned": {
      const returned = `returned ${item}${forWhom && ` for ${forWhom}`}`;
      return data.asset_status === "MAINTENANCE" ? `${returned}, and it needs repair` : returned;
    }
    case "checkout.overdue":
      return `${capital(item)} is late${holder && `. ${capital(holder)} has it`}`;
    case "reservation.created":
      return `booked ${item}${forWhom && ` for ${forWhom}`}`;
    case "reservation.cancelled":
      return `cancelled ${forWhom ? `${forWhom}'s` : "a"} booking of ${item}`;
    case "reservation.expired":
      return `${capital(item)} was booked${holder && ` by ${holder}`} but not collected`;
    case "asset.maintenance_finished":
      return `finished repairing ${item}`;
    case "asset.added":
      return `added ${item}`;
    case "asset.changed":
      return `changed the details of ${item}`;
    case "assets.imported": {
      const count = Number(data.assets ?? 0);
      return `imported ${count} ${count === 1 ? "item" : "items"} from a file`;
    }
    case "rental.confirmed":
      return `${text(data.customer_name)} paid for rental ${text(data.reference)}`;
    case "rental.handed_over":
      return `handed rental ${text(data.reference)} over to ${text(data.customer_name)}`;
    case "rental.returned":
      return `Everything from rental ${text(data.reference)} is back`;
    case "rental.closed":
      return `closed rental ${text(data.reference)}`;
    case "rental.cancelled": {
      const which = `rental ${text(data.reference)}`;
      return event.actor ? `cancelled ${which}` : `${text(data.customer_name)} cancelled ${which}`;
    }
    case "company.created":
      return "created the company";
    case "person.added":
      return `added ${person}`;
    case "person.invited":
      return `invited ${person}`;
    case "person.joined":
      return "joined the company";
    case "person.changed":
      return `changed ${person}'s details`;
    case "api_key.created":
      return `created the API key ${text(data.name)}`;
    case "api_key.revoked":
      return `revoked the API key ${text(data.name)}`;
  }
}

export const EVENT_NAMES: Record<Event["type"], string> = {
  "checkout.created": "Checked out",
  "checkout.returned": "Returned",
  "checkout.overdue": "Late",
  "reservation.created": "Booked",
  "reservation.cancelled": "Booking cancelled",
  "reservation.expired": "Booking not collected",
  "asset.maintenance_finished": "Repair finished",
  "asset.added": "Item added",
  "asset.changed": "Item changed",
  "assets.imported": "Items imported",
  "rental.confirmed": "Rental paid",
  "rental.handed_over": "Rental picked up",
  "rental.returned": "Rental back",
  "rental.closed": "Rental closed",
  "rental.cancelled": "Rental cancelled",
  "company.created": "Company created",
  "person.added": "Person added",
  "person.invited": "Person invited",
  "person.joined": "Person joined",
  "person.changed": "Person changed",
  "api_key.created": "API key created",
  "api_key.revoked": "API key revoked",
};
