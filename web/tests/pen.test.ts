import { describe, expect, it } from "vitest";
import { extend, isSignature, pathOf, pointIn } from "@/lib/pen";

describe("a signature", () => {
  const pad = { left: 20, top: 100, width: 500, height: 150 };

  it("is the same on every screen", () => {
    expect(pointIn(pad, 20, 100)).toEqual([0, 0]);
    expect(pointIn(pad, 270, 175)).toEqual([500, 150]);
    expect(pointIn({ ...pad, width: 1000, height: 300 }, 520, 250)).toEqual([500, 150]);
  });

  it("stays in its box when the finger doesn't", () => {
    expect(pointIn(pad, 5, 900)).toEqual([0, 300]);
    expect(pointIn(pad, 900, 5)).toEqual([1000, 0]);
  });

  it("leaves out points that nobody would see", () => {
    const line = extend([], [10, 10]);
    expect(line).toEqual([10, 10]);
    expect(extend(line, [12, 11])).toBe(line);
    expect(extend(line, [14, 10])).toEqual([10, 10, 14, 10]);
  });

  it("never gets longer than what the API takes", () => {
    const long = Array.from({ length: 2000 }, (_, index) => index % 1000);
    expect(extend(long, [5, 5])).toBe(long);
  });

  it("is more than a dot", () => {
    expect(isSignature([])).toBe(false);
    expect(isSignature([[1, 2, 3, 4]])).toBe(false);
    expect(isSignature([Array(10).fill(5), Array(10).fill(9)])).toBe(true);
  });

  it("is drawn with round corners, and without gaps", () => {
    expect(pathOf([0, 0, 10, 0, 10, 10])).toBe("M0 0Q10 0 10 5L10 10");
    expect(pathOf([5, 6])).toBe("M5 6L5 6");
  });
});
