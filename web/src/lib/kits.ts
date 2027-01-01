import { listText } from "./lists";

type Inside = { name: string; quantity: number };

/** "2 × LED panel", and only "Sony FX3" for one. */
export const countOf = ({ name, quantity }: Inside): string =>
  quantity > 1 ? `${quantity} × ${name}` : name;

/** What's in a kit: "Sony FX3, 24-70mm f/2.8 and 2 × LED panel". */
export const insideText = (contents: Inside[]): string => listText(contents.map(countOf));

type Priced = { quantity: number; daily_price: number };

/** What a day would cost if someone rented everything by itself. */
export const oneByOne = (contents: Priced[]): number =>
  contents.reduce((sum, { quantity, daily_price }) => sum + quantity * daily_price, 0);

type Line = {
  product: string;
  name: string;
  quantity: number;
  contents: { product: string; name: string; quantity: number }[];
};
type Booked = { asset_tag: string; product: string | null };

export type Packed = { product: string; name: string; quantity: number; tags: string[] };

/**
 * What has to be packed for each line, and which items are booked for it. Someone can rent a
 * camera and a kit with the same camera in it. Then it doesn't matter which one goes where, but
 * each tag is only there once.
 */
export function toPack<L extends Line>(
  lines: L[],
  booked: Booked[],
): { line: L; packed: Packed[] }[] {
  const left = [...booked];
  const take = (product: string, count: number) => {
    const mine = left.filter((item) => item.product === product).slice(0, count);
    for (const item of mine) {
      left.splice(left.indexOf(item), 1);
    }
    return mine.map(({ asset_tag }) => asset_tag);
  };
  return lines.map((line) => {
    const inside = line.contents.length > 0 ? line.contents : [{ ...line, quantity: 1 }];
    const packed = inside.map(({ product, name, quantity }) => {
      const count = quantity * line.quantity;
      return { product, name, quantity: count, tags: take(product, count) };
    });
    return { line, packed };
  });
}
