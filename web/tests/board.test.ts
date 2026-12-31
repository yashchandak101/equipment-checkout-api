import { describe, expect, it } from "vitest";
import { stateText as describeItem, type Item, stateOf } from "@/components/board/board";
import { initials } from "@/components/shell/nav";
import { sentenceFor } from "@/lib/events";
import { summaryOf } from "@/screens/board-screen";

const NOW = Date.parse("2026-06-10T12:00:00Z");
const EARLIER = "2026-06-08T12:00:00Z";
const LATER = "2026-06-12T12:00:00Z";

function item(changes: Partial<Item>): Item {
  const base = {
    id: 1,
    asset_tag: "CAM-1",
    label_code: "A2B3C4D5E6",
    name: "Camera",
    category: "cameras",
  };
  const here = {
    status: "AVAILABLE",
    checkout_id: null,
    due_at: null,
    holder: null,
    is_mine: false,
    is_rented: false,
  } as const;
  return { ...base, ...here, ...changes };
}
const out = (changes: Partial<Item> = {}) =>
  item({ status: "CHECKED_OUT", due_at: LATER, holder: "Asha Mehta", ...changes });

describe("an item on the board", () => {
  it.each([
    ["here", item({})],
    ["repair", item({ status: "MAINTENANCE" })],
    ["out", out()],
    ["mine", out({ is_mine: true })],
    ["late", out({ due_at: EARLIER })],
    ["late", out({ due_at: EARLIER, is_mine: true })],
  ] as const)("is %s", (state, one) => {
    expect(stateOf(one, NOW)).toBe(state);
  });

  it("is described for screen readers and the tooltip alike", () => {
    expect(describeItem(out(), NOW)).toBe("Asha Mehta has it, due in 2 days");
    expect(describeItem(out({ is_mine: true, due_at: EARLIER }), NOW)).toBe(
      "You have it, 2 days late",
    );
  });
});

describe("the headline", () => {
  it.each([
    ["Nothing is out", [item({}), item({ status: "MAINTENANCE" })]],
    ["1 of 2 items is out, none late", [item({}), out()]],
    ["2 of 3 items are out, and 1 is late", [item({}), out(), out({ due_at: EARLIER })]],
  ])("%s", (headline, items) => {
    expect(summaryOf({ items }, NOW)).toBe(headline);
  });
});

describe("a line of history", () => {
  const data = { asset_tag: "CAM-1", employee_name: "Asha Mehta" };

  it("says who has the item when a manager acts for someone", () => {
    const event = { type: "checkout.created", data } as const;
    expect(sentenceFor({ ...event, actor: "Asha Mehta" })).toBe("took CAM-1");
    expect(sentenceFor({ ...event, actor: "Arjun Rao" })).toBe("gave CAM-1 to Asha Mehta");
  });

  it("doesn't repeat the item's tag on its own page", () => {
    const event = { type: "checkout.returned", data, actor: "Asha Mehta" } as const;
    expect(sentenceFor(event, "it")).toBe("returned it");
  });
});

it.each([
  ["Asha Mehta", "AM"],
  ["Prince", "P"],
  ["  Maria del Carmen Ruiz ", "MR"],
  ["", ""],
])("writes %j on a tag as %j", (name, letters) => {
  expect(initials(name)).toBe(letters);
});
