import type { components } from "@/api/schema";
import { foundText } from "./cash";
import { listText } from "./lists";
import { rupees } from "./money";

type Event = components["schemas"]["Event"];

type AlertKind = components["schemas"]["AlertKind"];

const text = (value: unknown) => (typeof value === "string" ? value : "");
const money = (value: unknown) => rupees(typeof value === "number" ? value : 0);
const about = (note: unknown) => (text(note) ? `: ${text(note)}` : "");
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
      const missing = Array.isArray(data.missing) ? data.missing.map(text) : [];
      const returned = `returned ${item}${forWhom && ` for ${forWhom}`}`;
      const without = missing.length > 0 ? ` without ${listText(missing)}` : "";
      const isBroken = data.asset_status === "MAINTENANCE";
      return returned + without + (isBroken ? ", and it needs repair" : "");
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
      return event.actor
        ? `rented something to ${text(data.customer_name)} (${text(data.reference)})`
        : `${text(data.customer_name)} paid for rental ${text(data.reference)}`;
    case "rental.handed_over":
      return `handed rental ${text(data.reference)} over to ${text(data.customer_name)}`;
    case "rental.signed":
      return event.actor
        ? `had ${text(data.customer_name)} sign for rental ${text(data.reference)}`
        : `${text(data.customer_name)} signed for rental ${text(data.reference)}`;
    case "rental.extended":
      return `gave ${text(data.customer_name)} more days for rental ${text(data.reference)}`;
    case "payment.taken":
      return `took ${money(data.amount)} for rental ${text(data.reference)}`;
    case "payment.undone":
      return `undid a payment of ${money(data.amount)} for rental ${text(data.reference)}`;
    case "payment.paid_back":
      return `gave ${text(data.customer_name)} ${money(data.amount)} back`;
    case "cash.counted":
      return `counted ${money(data.left)} in the cash box, and ${foundText(Number(data.amount))}`;
    case "cash.moved":
      return Number(data.amount) < 0
        ? `took ${money(-Number(data.amount))} out of the cash box${about(data.note)}`
        : `put ${money(data.amount)} into the cash box${about(data.note)}`;
    case "customer.id_seen":
      return `checked the ID of ${text(data.customer_name)}`;
    case "customer.id_looked_at":
      return `opened the photo of ${text(data.customer_name)}'s ID`;
    case "customer.id_forgotten":
      return `erased what was kept about ${text(data.customer_name)}'s ID`;
    case "rental.returned":
      return `Everything from rental ${text(data.reference)} is back`;
    case "rental.closed":
      return `closed rental ${text(data.reference)}`;
    case "rental.cancelled": {
      const which = `rental ${text(data.reference)}`;
      return event.actor ? `cancelled ${which}` : `${text(data.customer_name)} cancelled ${which}`;
    }
    case "alert.started":
      return ALERTS[text(data.alert) as AlertKind].starts(item);
    case "alert.ended":
      return ALERTS[text(data.alert) as AlertKind].ends(item);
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

const ALERTS: Record<
  AlertKind,
  { starts: (item: string) => string; ends: (item: string) => string }
> = {
  taken: {
    starts: (item) => `${capital(item)} left, and nobody checked it out`,
    ends: (item) => `${capital(item)} is accounted for again`,
  },
  too_far: {
    starts: (item) => `${capital(item)} left the area where it's allowed`,
    ends: (item) => `${capital(item)} is back in its area`,
  },
  battery: {
    starts: (item) => `The battery of the tracker on ${item} is almost empty`,
    ends: (item) => `The tracker on ${item} has a full battery again`,
  },
  silent: {
    starts: (item) => `The tracker on ${item} went silent`,
    ends: (item) => `The tracker on ${item} reports again`,
  },
};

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
  "rental.confirmed": "Rental confirmed",
  "rental.handed_over": "Rental picked up",
  "rental.signed": "Agreement signed",
  "rental.extended": "Rental extended",
  "payment.taken": "Payment taken",
  "payment.undone": "Payment undone",
  "payment.paid_back": "Paid back by hand",
  "cash.counted": "Cash counted",
  "cash.moved": "Cash taken out or put in",
  "rental.returned": "Rental back",
  "rental.closed": "Rental closed",
  "rental.cancelled": "Rental cancelled",
  "customer.id_seen": "ID checked",
  "customer.id_looked_at": "Photo of an ID opened",
  "customer.id_forgotten": "ID erased",
  "alert.started": "Alert",
  "alert.ended": "Alert is over",
  "company.created": "Company created",
  "person.added": "Person added",
  "person.invited": "Person invited",
  "person.joined": "Person joined",
  "person.changed": "Person changed",
  "api_key.created": "API key created",
  "api_key.revoked": "API key revoked",
};
