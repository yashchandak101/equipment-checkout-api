import { describe, expect, test } from "vitest";
import { foundText, sumOf } from "@/lib/cash";
import { sentenceFor } from "@/lib/events";
import { monthBefore, monthName, monthsSince } from "@/lib/months";

describe("counting the cash", () => {
  test("adds up the notes and the coins", () => {
    expect(sumOf({ notes: { 500: "12", 200: " 3 ", 10: "4" }, coins: "17.50" })).toBe(6657_50);
  });

  test("an empty field is zero, and a word isn't", () => {
    expect(sumOf({ notes: {}, coins: "" })).toBe(0);
    expect(sumOf({ notes: { 500: "many" }, coins: "" })).toBeNull();
    expect(sumOf({ notes: { 500: "-1" }, coins: "" })).toBeNull();
    expect(sumOf({ notes: {}, coins: "a few" })).toBeNull();
  });

  test("says what someone found", () => {
    expect(foundText(0)).toBe("it was right");
    expect(foundText(-50_00)).toBe("₹50 were missing");
    expect(foundText(-1_00)).toBe("₹1 was missing");
    expect(foundText(20_00)).toBe("there was ₹20 too much");
  });

  test("the history has it in one line", () => {
    const counted = {
      type: "cash.counted",
      actor: "Meera",
      data: { left: 950_00, amount: -50_00 },
    };
    expect(sentenceFor(counted as never)).toBe(
      "counted ₹950 in the cash box, and ₹50 were missing",
    );
    const spent = { type: "cash.moved", actor: "Meera", data: { amount: -340_00, note: "Tape" } };
    expect(sentenceFor(spent as never)).toBe("took ₹340 out of the cash box: Tape");
  });
});

describe("months", () => {
  test("go back over New Year", () => {
    expect(monthBefore("2027-01")).toBe("2026-12");
    expect(monthBefore("2026-10")).toBe("2026-09");
    expect(monthName("2026-12")).toBe("December 2026");
  });

  test("the list ends with the first month that has something in it", () => {
    expect(monthsSince("2026-10", "2027-01")).toEqual(["2027-01", "2026-12", "2026-11", "2026-10"]);
  });

  test("a new shop sees this month and the last one", () => {
    expect(monthsSince(null, "2027-01")).toEqual(["2027-01", "2026-12"]);
    expect(monthsSince("2027-01", "2027-01")).toEqual(["2027-01", "2026-12"]);
  });

  test("nobody looks for more than three years", () => {
    expect(monthsSince("2001-01", "2027-01")).toHaveLength(36);
  });
});
