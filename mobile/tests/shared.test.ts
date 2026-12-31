import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";
import { stateText } from "@/ui/state-text";
import { item } from "./things";

const read = (path: string) => readFileSync(join(import.meta.dirname, "..", path), "utf8");

/** The two apps are built with different versions of React, so they don't share a package. */
describe("the phone and the web app have the same", () => {
  it.each([
    ["shapes", "src/shared/shape-paths.ts", "../web/src/lib/shape-paths.ts"],
    ["words for dates", "src/shared/time.ts", "../web/src/lib/time.ts"],
    ["API types", "src/api/schema.d.ts", "../web/src/api/schema.d.ts"],
  ])("%s", (_, ours, theirs) => {
    // If this fails, copy the changed file over the other one.
    expect(read(ours)).toBe(read(theirs));
  });

  it("colours", () => {
    const [ours, theirs] = [read("src/ui/theme.ts"), read("../web/src/app/globals.css")];
    const colors = [...ours.matchAll(/^ {2}(\w+): "(#\w{6})"/gm)];
    expect(colors).toHaveLength(14);
    for (const [, name, color] of colors) {
      const cssName = name?.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`);
      expect(theirs).toContain(`--color-${cssName}: ${color}`);
    }
  });
});

describe("where an item is, in words", () => {
  const now = Date.parse("2026-06-10T10:00:00Z");
  const text = (changes: Parameters<typeof item>[0], length: "short" | "long" = "long") =>
    stateText(item(changes), now, "Asia/Kolkata", length);
  const mine = { status: "CHECKED_OUT", is_mine: true, due_at: "2026-06-11T12:30:00Z" } as const;
  const hers = { ...mine, is_mine: false, holder: "Asha Mehta" } as const;
  const late = { due_at: "2026-06-08T09:00:00Z" };

  it("uses the company's clock, and says who has it", () => {
    expect(text({})).toBe("It's here.");
    expect(text(mine)).toBe("You have it until 11 Jun, 6:00 pm.");
    expect(text(hers)).toBe("Asha Mehta has it until 11 Jun, 6:00 pm.");
    expect(text({ ...mine, ...late })).toBe("You have it, and it's 2 days late.");
    expect(text({ status: "MAINTENANCE" })).toBe("It's being repaired.");
  });

  it("fits on one line in a list", () => {
    expect(text({}, "short")).toBe("Here");
    expect(text(mine, "short")).toBe("Due in 1 day");
    expect(text({ ...hers, ...late }, "short")).toBe("Asha Mehta has it, 2 days late");
  });
});
