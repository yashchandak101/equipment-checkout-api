import { expect, it } from "vitest";
import { countText } from "@/lib/count";
import { outOfTen, reasonText } from "@/lib/reasons";

it("says why in words", () => {
  expect(reasonText({ clue: "holder_late", late: 6, of: 8 })).toBe(
    "Brought 6 of 8 back late before.",
  );
  expect(reasonText({ clue: "days", late: null, of: 1 })).toBe("Has it for 1 day.");
  expect(reasonText({ clue: "holding", late: null, of: 3 })).toBe("Has 3 other things too.");
});

it("is never completely sure", () => {
  expect([0.301, 0.68, 0.999].map(outOfTen)).toEqual(["3 in 10", "7 in 10", "9 in 10"]);
});

it("counts one thing and many", () => {
  expect([1, 2, 100_000].map((count) => countText(count, "day"))).toEqual([
    "1 day",
    "2 days",
    "1,00,000 days",
  ]);
});
