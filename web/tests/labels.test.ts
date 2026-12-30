import jsQR from "jsqr";
import { encode } from "uqr";
import { expect, it } from "vitest";
import { pathOf } from "@/components/ui/qr-code";
import { layOut } from "@/lib/label-sheets";

/** Draws the path the way a browser would, large enough for a scanner. */
function draw(path: string, size: number, scale = 4): Uint8ClampedArray {
  const side = size * scale;
  const pixels = new Uint8ClampedArray(side * side * 4).fill(255);
  for (const [, x, y, width] of path.matchAll(/M(\d+) (\d+)h(\d+)v1/g)) {
    for (let row = Number(y) * scale; row < (Number(y) + 1) * scale; row++) {
      const from = (row * side + Number(x) * scale) * 4;
      for (let at = from; at < from + Number(width) * scale * 4; at += 4) {
        pixels.fill(0, at, at + 3);
      }
    }
  }
  return pixels;
}

it("draws a code that a scanner reads back", () => {
  const address = "https://kitroom.example/i/7K3M9QX2TB";
  const { data, size } = encode(address, { ecc: "M", border: 2 });

  const found = jsQR(draw(pathOf(data), size), size * 4, size * 4);

  expect(found?.data).toBe(address);
});

it("starts after the labels that were already used", () => {
  expect(layOut(["a", "b", "c"], 4, 2)).toEqual([[null, null, "a", "b"], ["c"]]);
  expect(layOut([], 4, 0)).toEqual([]);
});
