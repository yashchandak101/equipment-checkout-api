import { describe, expect, it } from "vitest";
import { closedText, isClosed, nationalHolidays, nextOpenDay } from "@/lib/open-days";
import { readPrices, tagsText } from "@/lib/shelf";

const THINGS = [
  { name: "Boom pole", category: "audio", asset_tags: ["AUD-004", "AUD-009"], prices: null },
  { name: "Mapping drone", category: "drones", asset_tags: ["DRN-002"], prices: null },
  { name: "Dell XPS 15", category: "laptops", asset_tags: ["LAP-002"], prices: null },
];

function form(fields: Record<string, string>): FormData {
  const data = new FormData();
  for (const [name, value] of Object.entries(fields)) {
    data.set(name, value);
  }
  return data;
}

describe("prices for many things", () => {
  it("leaves out what has no price", () => {
    const { products, wrong } = readPrices(
      THINGS,
      form({
        "0.daily_price": "300",
        "0.deposit": "1,000",
        "0.gst_percent": "18",
        "1.daily_price": "2500.50",
        "1.weekly_price": "12000",
        "1.gst_percent": "5",
        "2.daily_price": " ",
        "2.gst_percent": "18",
      }),
    );
    expect(wrong).toEqual({});
    expect(products).toEqual([
      {
        name: "Boom pole",
        asset_tags: ["AUD-004", "AUD-009"],
        daily_price: 300_00,
        weekly_price: null,
        deposit: 1000_00,
        worth: null,
        gst_percent: 18,
      },
      {
        name: "Mapping drone",
        asset_tags: ["DRN-002"],
        daily_price: 2500_50,
        weekly_price: 12000_00,
        deposit: 0,
        worth: null,
        gst_percent: 5,
      },
    ]);
  });

  it("says which field is wrong", () => {
    const { wrong } = readPrices(
      THINGS,
      form({ "0.deposit": "1000", "1.daily_price": "a lot", "1.worth": "9" }),
    );
    expect(wrong).toEqual({
      "0.daily_price": "What does a day cost?",
      "1.daily_price": "Enter an amount.",
    });
  });

  it("shows only the first tags of many", () => {
    expect(tagsText(["CAM-1"])).toBe("CAM-1");
    expect(tagsText(["CAM-1", "CAM-2"])).toBe("2 items: CAM-1, CAM-2");
    expect(tagsText(["A", "B", "C", "D", "E", "F"])).toBe("6 items: A, B, C, 3 others");
  });
});

describe("days on which the shop is closed", () => {
  // 1 January 2027 is a Friday.
  const shop = { closed_weekdays: [7], holidays: ["2027-01-04", "2027-01-26", "2027-10-29"] };

  it("knows weekdays and single days", () => {
    expect(isClosed(shop, "2027-01-02")).toBe(false);
    expect(isClosed(shop, "2027-01-03")).toBe(true);
    expect(isClosed(shop, "2027-01-04")).toBe(true);
  });

  it("finds the next day when someone is there", () => {
    expect(nextOpenDay(shop, "2027-01-02")).toBe("2027-01-02");
    expect(nextOpenDay(shop, "2027-01-03")).toBe("2027-01-05");
  });

  it("only mentions what comes soon", () => {
    expect(closedText(shop, "2027-01-05")).toBe("Closed on Sundays and 26 Jan.");
    expect(closedText({ closed_weekdays: [], holidays: [] }, "2027-01-05")).toBe("");
  });

  it("knows the three national holidays", () => {
    expect(nationalHolidays("2027-01-01")).toEqual(["2027-01-26", "2027-08-15", "2027-10-02"]);
    expect(nationalHolidays("2027-08-16")).toEqual(["2027-10-02", "2028-01-26", "2028-08-15"]);
  });
});
