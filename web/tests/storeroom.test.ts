import { describe, expect, it } from "vitest";
import {
  hang,
  heightOf,
  hookAt,
  hookOnBoard,
  inTheRoom,
  lookAtAll,
  placesOf,
  placeText,
  type Rack,
} from "@/lib/storeroom";

function rack(changes: Partial<Rack> = {}): Rack {
  const base = { id: 1, name: "Cameras", rows: 3, columns: 4, x: 0, z: 0, turned: 0, spots: [] };
  return { ...base, ...changes };
}

describe("hooks", () => {
  it("are counted from the top left", () => {
    const first = hookOnBoard(rack(), { row: 1, column: 1 });
    const last = hookOnBoard(rack(), { row: 3, column: 4 });
    expect(first.x).toBeCloseTo(-last.x);
    expect(first.x).toBeLessThan(0);
    expect(first.y).toBeGreaterThan(last.y);
  });

  it("are found again where they are, and a little next to that", () => {
    for (const [row, column] of [
      [1, 1],
      [2, 3],
      [3, 4],
    ] as const) {
      const { x, y } = hookOnBoard(rack(), { row, column });
      expect(hookAt(rack(), x + 0.2, y - 0.2)).toEqual({ rack: 1, row, column });
    }
  });

  it("don't exist on the edge", () => {
    const { x, y } = hookOnBoard(rack(), { row: 1, column: 4 });
    expect(hookAt(rack(), x + 0.35, y)).toBeNull();
    expect(hookAt(rack(), x, y + heightOf(rack()))).toBeNull();
  });
});

describe("a rack that's turned", () => {
  it("looks to the right after a quarter turn", () => {
    const wall = rack({ x: -3, turned: 90 });
    const inFront = inTheRoom(wall, { x: 0, y: 1 }, 2);
    expect(inFront.x).toBeCloseTo(-1);
    expect(inFront.z).toBeCloseTo(0);
    // Whoever stands there sees the first hook on the left, which is closer to the door.
    expect(inTheRoom(wall, { x: -1, y: 1 }).z).toBeCloseTo(1);
  });
});

describe("the first look", () => {
  /** Where a point is in the picture, from -1 to 1. */
  function inThePicture(point: { x: number; y: number; z: number }, racks: Rack[], shape: number) {
    const angle = 38;
    const { from, at } = lookAtAll(racks, shape, angle);
    const length = Math.hypot(at.x - from.x, at.y - from.y, at.z - from.z);
    const front = [at.x - from.x, at.y - from.y, at.z - from.z].map((n) => n / length);
    const [, fy = 0, fz = 0] = front;
    const way = [point.x - from.x, point.y - from.y, point.z - from.z];
    const [x = 0, y = 0, z = 0] = way;
    const depth = y * fy + z * fz;
    const half = Math.tan((angle * Math.PI) / 360);
    return { across: x / (depth * half * shape), up: (y * -fz + z * fy) / (depth * half) };
  }

  it.each([0.6, 1, 1.6, 2.5])(
    "has every rack in it when it's %s times wider than high",
    (shape) => {
      const racks = [
        rack({ x: -6, z: 2, turned: 60 }),
        rack({ id: 2, z: -2, rows: 6 }),
        rack({ id: 3, x: 6, z: 2, turned: 300 }),
      ];
      const corners = racks.flatMap((one) =>
        [-1.3, 1.3].flatMap((x) => [0, 1.5].map((y) => inTheRoom(one, { x, y }))),
      );
      for (const corner of corners) {
        const { across, up } = inThePicture(corner, racks, shape);
        expect(Math.abs(across)).toBeLessThan(1);
        expect(Math.abs(up)).toBeLessThan(1);
      }
    },
  );

  it("comes from higher up when one rack hides another", () => {
    const side = [rack({ x: -3 }), rack({ id: 2, x: 3 })];
    const behind = [rack({ z: -3 }), rack({ id: 2, z: 3 })];
    const height = (racks: Rack[]) => lookAtAll(racks, 1.6, 38).from.y;
    expect(height(side)).toBeLessThan(3.5);
    expect(height(behind)).toBeGreaterThan(5);
  });

  it("works in an empty room", () => {
    expect(lookAtAll([], 1.6, 38).from.z).toBeGreaterThan(0);
  });
});

describe("hanging something", () => {
  const racks = [
    rack({ spots: [{ asset_id: 7, row: 1, column: 1 }] }),
    rack({ id: 2, name: "Lenses", spots: [{ asset_id: 8, row: 2, column: 2 }] }),
  ];
  const placeOf = (after: Rack[], item: number) => placesOf(after).get(item)?.hook;

  it("moves it to another rack", () => {
    const after = hang(racks, 7, { rack: 2, row: 1, column: 3 });
    expect(placeOf(after, 7)).toEqual({ rack: 2, row: 1, column: 3 });
    expect(after[0]?.spots).toEqual([]);
  });

  it("swaps it with what hangs there", () => {
    const after = hang(racks, 7, { rack: 2, row: 2, column: 2 });
    expect(placeOf(after, 7)).toEqual({ rack: 2, row: 2, column: 2 });
    expect(placeOf(after, 8)).toEqual({ rack: 1, row: 1, column: 1 });
  });

  it("changes nothing on its own hook", () => {
    expect(hang(racks, 7, { rack: 1, row: 1, column: 1 })).toEqual(racks);
  });

  it("can take it off", () => {
    expect(placeOf(hang(racks, 7, null), 7)).toBeUndefined();
  });

  it("says where something is in words", () => {
    expect(placeText(rack(), { row: 2, column: 3 })).toBe("Cameras, row 2, hook 3");
  });
});
