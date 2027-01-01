import { expect, it } from "vitest";
import { problemWith, sizeText, titleFrom } from "@/lib/manuals";

it("says what's wrong with a file before it's sent", () => {
  expect(problemWith({ name: "Drone.PDF", size: 1000 })).toBeUndefined();
  expect(problemWith({ name: "drone.pages", size: 1000 })).toMatch(/^Only PDF/);
  expect(problemWith({ name: "README", size: 1000 })).toMatch(/^Only PDF/);
  expect(problemWith({ name: "drone.md", size: 0 })).toBe("This file is empty.");
  expect(problemWith({ name: "drone.pdf", size: 31_000_000 })).toBe(
    "This file has 29.6 MB. 25 MB is the most.",
  );
});

it("makes a title of a name, and a size that people can read", () => {
  expect(titleFrom("sony_fx3-manual.v2.pdf")).toBe("sony fx3 manual.v2");
  expect([10, 2000, 3_500_000].map(sizeText)).toEqual(["1 KB", "2 KB", "3.3 MB"]);
});
