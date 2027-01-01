import { describe, expect, it } from "vitest";
import type { Schemas } from "@/api/queries";
import { oneMore, type Wanted } from "@/components/counter/what";
import { historyOf } from "@/components/counter/who";
import { upiLink } from "@/lib/upi";

const offer = (fields: Partial<Schemas["CounterOffer"]>) =>
  ({ slug: "fx3", name: "Sony FX3", free: 2, scanned: null, ...fields }) as Schemas["CounterOffer"];

describe("scanning", () => {
  it("counts every item once, however often it's scanned", () => {
    let list: Wanted[] = [];
    for (const scanned of ["CAM-1", "CAM-1", "CAM-2", "CAM-1"]) {
      list = oneMore(list, offer({ scanned }));
    }
    expect(list).toEqual([
      { product: "fx3", name: "Sony FX3", quantity: 2, tags: ["CAM-1", "CAM-2"] },
    ]);
  });

  it("never adds more than there are", () => {
    const two = oneMore(oneMore([], offer({})), offer({}));
    expect(oneMore(two, offer({}))[0]?.quantity).toBe(2);
  });

  it("keeps the order in which things were added", () => {
    const list = oneMore(oneMore([], offer({})), offer({ slug: "tripod", name: "Tripod" }));
    expect(oneMore(list, offer({})).map(({ product }) => product)).toEqual(["fx3", "tripod"]);
  });
});

describe("a UPI link", () => {
  it("has the amount with both digits after the point", () => {
    const shop = { upi_id: "lens@okaxis", name: "Lens & Light" };
    expect(upiLink(shop, 7360_50, "Rental Q6JPVES")).toBe(
      "upi://pay?pa=lens%40okaxis&pn=Lens%20%26%20Light&am=7360.50&cu=INR&tn=Rental%20Q6JPVES",
    );
  });
});

describe("the history of a customer", () => {
  it.each([
    [0, 0, "Hasn't picked anything up yet."],
    [1, 0, "Rented once, and never late."],
    [2, 1, "Rented twice, and was late once."],
    [7, 3, "Rented 7 times, and was late 3 times."],
  ])("%i rentals, %i late", (rental_count, late_count, text) => {
    expect(historyOf({ rental_count, late_count })).toBe(text);
  });
});
