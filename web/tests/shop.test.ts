import { describe, expect, it } from "vitest";
import { addDays, countDays, dayText, hourText, isDay, periodText, today } from "@/lib/days";
import { rupees, toField, toPaise } from "@/lib/money";
import { shopAddress } from "@/lib/shop-address";

describe("money", () => {
  it("shows paise only when there are some", () => {
    expect(rupees(1_00_000_00)).toBe("₹1,00,000");
    expect(rupees(177_50)).toBe("₹177.50");
    expect(rupees(-500_00)).toBe("-₹500");
  });

  it.each([
    ["1500", 1500_00],
    [" ₹2,500.50 ", 2500_50],
    ["0.1", 10],
    ["1.15", 115],
  ])("reads %o", (text, paise) => {
    expect(toPaise(text)).toBe(paise);
  });

  it.each(["", "abc", "1.234", "-5", "1e3"])("doesn't guess what %o means", (text) => {
    expect(toPaise(text)).toBeNull();
  });

  it("can be changed in a form without becoming another amount", () => {
    for (const paise of [0, 1, 99, 100, 250_050, 999_999_999_99]) {
      expect(toPaise(toField(paise))).toBe(paise);
    }
  });
});

describe("days", () => {
  it("belong to the shop's time zone", () => {
    const lateInLondon = Date.parse("2027-01-31T20:00:00Z");
    expect(today("Europe/London", lateInLondon)).toBe("2027-01-31");
    expect(today("Asia/Kolkata", lateInLondon)).toBe("2027-02-01");
  });

  it("count the first and the last one", () => {
    expect(countDays("2027-01-31", "2027-01-31")).toBe(1);
    expect(countDays("2027-01-30", "2027-02-02")).toBe(4);
  });

  it("don't jump when clocks change", () => {
    expect(addDays("2027-03-27", 2)).toBe("2027-03-29");
    expect(countDays("2027-03-27", "2027-03-29")).toBe(3);
  });

  it("are easy to read", () => {
    expect(dayText("2027-01-31")).toBe("Sun, 31 Jan");
    expect(periodText("2027-01-31", "2027-01-31")).toBe("Sun, 31 Jan");
    expect(periodText("2027-01-31", "2027-02-01")).toBe("Sun, 31 Jan to Mon, 1 Feb");
    expect([hourText("00:00:00"), hourText("09:30"), hourText("19:00:00")]).toEqual([
      "12 am",
      "9:30 am",
      "7 pm",
    ]);
  });

  it("from a shared link can be anything", () => {
    expect(isDay("2027-02-01")).toBe(true);
    for (const text of [undefined, "", "tomorrow", "2027-13-01", "2027-1-1"]) {
      expect(isDay(text)).toBe(false);
    }
  });
});

it("a shop's address only has what was chosen", () => {
  expect(shopAddress("northlight", {})).toBe("/shop/northlight");
  const chosen = { from: "2027-01-01", until: "2027-01-02", q: "wide lens" };
  expect(shopAddress("northlight", chosen, "/checkout")).toBe(
    "/shop/northlight/checkout?from=2027-01-01&until=2027-01-02&q=wide+lens",
  );
});
