import { describe, expect, it } from "vitest";
import { hourName, openingHours, percent, roundUp, shortMonth, shortRupees } from "@/lib/chart";

describe("the top of an axis", () => {
  it.each([
    [184, 200],
    [200, 200],
    [201, 250],
    [0.19, 0.2],
    [0.21, 0.25],
    [0.3, 0.4],
    [7, 10],
    [1_975_000, 2_000_000],
    [0, 1],
  ])("of %d is %d", (value, top) => {
    expect(roundUp(value)).toBe(top);
  });
});

it("never shows a little as nothing, or nothing as a little", () => {
  expect([0, 0.001, 0.12, 0.999, 1].map(percent)).toEqual(["0%", "<1%", "12%", "100%", "100%"]);
});

it("writes money as short as people in India do", () => {
  expect([0, 1_975_000, 12_500_000].map(shortRupees)).toEqual(["₹0", "₹19.8K", "₹1.3L"]);
});

it("names months and hours", () => {
  expect(shortMonth("2026-09-01")).toBe("Sep");
  expect([0, 9, 12, 18].map(hourName)).toEqual(["12 am", "9 am", "12 pm", "6 pm"]);
});

it("draws a day from 8 to 18, and longer if someone came earlier or later", () => {
  const at = (hour: number) => ({ weekday: 1, hour, taken: 1, returned: 0 });
  expect(openingHours([])).toHaveLength(11);
  expect(openingHours([at(9), at(17)])[0]).toBe(8);
  expect(openingHours([at(6), at(22)])).toHaveLength(17);
});
