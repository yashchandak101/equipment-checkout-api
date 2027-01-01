import { describe, expect, test } from "vitest";
import { insideText, oneByOne, toPack } from "@/lib/kits";
import { taxRows } from "@/lib/taxes";

const camera = { product: "fx3", name: "Sony FX3", quantity: 1, contents: [] };
const kit = {
  product: "interview",
  name: "Interview kit",
  quantity: 2,
  contents: [
    { product: "fx3", name: "Sony FX3", quantity: 1 },
    { product: "panel", name: "LED panel", quantity: 2 },
  ],
};
const booked = (product: string, ...tags: string[]) =>
  tags.map((asset_tag) => ({ product, asset_tag }));

describe("what's in a kit", () => {
  test("in one sentence", () => {
    expect(insideText(kit.contents)).toBe("Sony FX3 and 2 × LED panel");
  });

  test("what it costs one by one", () => {
    const prices = [
      { quantity: 1, daily_price: 3000_00 },
      { quantity: 2, daily_price: 400_00 },
    ];
    expect(oneByOne(prices)).toBe(3800_00);
  });
});

describe("what to pack", () => {
  test("two kits need two of everything in them", () => {
    const items = [
      ...booked("fx3", "CAM-1", "CAM-2"),
      ...booked("panel", "L-1", "L-2", "L-3", "L-4"),
    ];
    expect(toPack([kit], items)[0]?.packed).toEqual([
      { product: "fx3", name: "Sony FX3", quantity: 2, tags: ["CAM-1", "CAM-2"] },
      { product: "panel", name: "LED panel", quantity: 4, tags: ["L-1", "L-2", "L-3", "L-4"] },
    ]);
  });

  test("a camera by itself and the one in the kit don't get the same tag", () => {
    const items = [...booked("panel", "L-1", "L-2"), ...booked("fx3", "CAM-1", "CAM-2")];
    const [first, second] = toPack([camera, { ...kit, quantity: 1 }], items);
    expect(first?.packed[0]?.tags).toEqual(["CAM-1"]);
    expect(second?.packed[0]?.tags).toEqual(["CAM-2"]);
  });

  test("nothing is booked any more", () => {
    expect(toPack([camera], [])[0]?.packed[0]?.tags).toEqual([]);
  });
});

describe("taxes on a bill", () => {
  const all = { percent: 18, amount: 3000_00, cgst: 270_00, sgst: 270_00, igst: 0 };
  const drone = { percent: 5, amount: 1000_00, cgst: 25_00, sgst: 25_00, igst: 0 };

  test("one rate needs no explanation", () => {
    expect(taxRows([all])).toEqual([
      { name: "CGST, 9%", amount: 270_00 },
      { name: "SGST, 9%", amount: 270_00 },
    ]);
  });

  test("with two rates, each says what it's on", () => {
    expect(taxRows([all, drone]).map(({ name }) => name)).toEqual([
      "CGST, 9% on ₹3,000",
      "SGST, 9% on ₹3,000",
      "CGST, 2.5% on ₹1,000",
      "SGST, 2.5% on ₹1,000",
    ]);
  });

  test("a shop without a GST number has none", () => {
    expect(taxRows([{ percent: 0, amount: 1000_00, cgst: 0, sgst: 0, igst: 0 }])).toEqual([]);
  });
});
