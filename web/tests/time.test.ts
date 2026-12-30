import { describe, expect, it } from "vitest";
import {
  dateTime,
  dueText,
  duration,
  fromFieldValue,
  toFieldValue,
  usualDueTimes,
} from "@/lib/time";

const KOLKATA = "Asia/Kolkata";
const BERLIN = "Europe/Berlin";
const at = (iso: string) => Date.parse(iso);

describe("dates on the company's clock", () => {
  it("shows the company's time, not the reader's", () => {
    const moment = "2026-12-31T12:30:00Z";
    expect(dateTime(moment, KOLKATA, at(moment))).toBe("31 Dec, 6:00 pm");
    expect(dateTime(moment, BERLIN, at(moment))).toBe("31 Dec, 1:30 pm");
  });

  it("adds the year only when it isn't obvious", () => {
    const now = at("2026-12-31T00:00:00Z");
    expect(dateTime("2027-01-02T03:30:00Z", KOLKATA, now)).toBe("2 Jan, 9:00 am");
    expect(dateTime("2026-01-02T03:30:00Z", KOLKATA, now)).toBe("2 Jan 2026, 9:00 am");
  });

  it("says how late something is in the largest unit that fits", () => {
    const now = at("2026-06-10T12:00:00Z");
    expect(dueText("2026-06-07T11:00:00Z", now)).toBe("3 days late");
    expect(dueText("2026-06-10T17:30:00Z", now)).toBe("due in 5 hours");
    expect(duration(20_000)).toBe("1 minute");
  });
});

describe("date and time fields", () => {
  it("reads what was typed as the company's time", () => {
    expect(fromFieldValue("2026-12-31T18:00", KOLKATA)?.toISOString()).toBe(
      "2026-12-31T12:30:00.000Z",
    );
    expect(fromFieldValue("", KOLKATA)).toBeNull();
  });

  it.each([
    ["an ordinary winter day", "2026-01-15T09:00"],
    ["an ordinary summer day", "2026-07-15T09:00"],
    ["just after the clocks go forward", "2026-03-29T03:30"],
    ["just before the clocks go back", "2026-10-25T01:30"],
    ["the morning after the clocks go back", "2026-10-25T09:00"],
  ])("gives back the same text on %s", (_, value) => {
    const moment = fromFieldValue(value, BERLIN);
    expect(moment && toFieldValue(moment, BERLIN)).toBe(value);
  });

  it("only suggests return times that are still ahead", () => {
    const morning = usualDueTimes(at("2026-06-10T04:00:00Z"), KOLKATA);
    const evening = usualDueTimes(at("2026-06-10T13:00:00Z"), KOLKATA);
    expect(morning[0]).toEqual({ label: "Today, 6 pm", value: "2026-06-10T18:00" });
    expect(evening[0]).toEqual({ label: "Tomorrow, 6 pm", value: "2026-06-11T18:00" });
  });
});
