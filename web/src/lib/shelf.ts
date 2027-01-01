import type { Schemas } from "@/api/queries";
import { toPaise } from "./money";

/** What someone typed into the long list with prices. Every field is called "3.daily_price". */
type Unpriced = Schemas["Unpriced"];
type Priced = Schemas["PricedRequest"];
type Filled = { products: Priced[]; wrong: Record<string, string> };

export const USUAL_RATE = 18;
export const RATES: { percent: NonNullable<Priced["gst_percent"]>; name: string }[] = [
  { percent: 18, name: "18%, such as cameras" },
  { percent: 5, name: "5%, such as drones" },
  { percent: 40, name: "40%" },
  { percent: 0, name: "No GST" },
];
const AMOUNTS = ["daily_price", "weekly_price", "deposit", "worth"] as const;

/** Things without any amount stay out of the shop. */
export function readPrices(things: Unpriced[], form: FormData): Filled {
  const products: Priced[] = [];
  const wrong: Filled["wrong"] = {};
  things.forEach(({ name, asset_tags }, index) => {
    const read = (field: string) => String(form.get(`${index}.${field}`) ?? "").trim();
    const typed = AMOUNTS.filter((field) => read(field));
    if (typed.length === 0) {
      return;
    }
    for (const field of typed) {
      if (toPaise(read(field)) === null) {
        wrong[`${index}.${field}`] = "Enter an amount.";
      }
    }
    if (!read("daily_price")) {
      wrong[`${index}.daily_price`] = "What does a day cost?";
    }
    products.push({
      name: name.trim(),
      asset_tags,
      daily_price: toPaise(read("daily_price")) ?? 0,
      weekly_price: toPaise(read("weekly_price")),
      deposit: toPaise(read("deposit")) ?? 0,
      worth: toPaise(read("worth")),
      gst_percent: (Number(read("gst_percent")) || 0) as Priced["gst_percent"],
    });
  });
  return { products, wrong };
}

/** "3 items: CAM-001, CAM-002 and CAM-003", or only the first ones when there are many. */
export function tagsText(tags: string[]): string {
  const shown = tags.length > 4 ? [...tags.slice(0, 3), `${tags.length - 3} others`] : tags;
  return tags.length === 1 ? (tags[0] ?? "") : `${tags.length} items: ${shown.join(", ")}`;
}
