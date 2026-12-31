/**
 * Where things are in the storeroom, in meters. X goes to the right, y up, and z to the door.
 * The API puts racks into a new storeroom with the same sizes, see storeroom/services.py.
 */

import type { components } from "@/api/schema";

export type Rack = components["schemas"]["Rack"];
/** A hook on a rack. Rows count from the top, and columns from the left. */
export type Hook = { rack: number; row: number; column: number };
export type Point = { x: number; y: number; z: number };

export const HOOK = 0.6;
export const EDGE = 0.1;
export const THICKNESS = 0.05;
export const BOTTOM = 0.45;
export const SIGN = 0.32;

type Size = Pick<Rack, "rows" | "columns">;
type Standing = Size & Pick<Rack, "x" | "z" | "turned">;

export const widthOf = ({ columns }: Pick<Rack, "columns">) => columns * HOOK + 2 * EDGE;
export const heightOf = ({ rows }: Pick<Rack, "rows">) => rows * HOOK + 2 * EDGE;

/** On the board itself, whose middle is at the bottom. */
export function hookOnBoard(rack: Size, { row, column }: Pick<Hook, "row" | "column">) {
  return {
    x: (column - (rack.columns + 1) / 2) * HOOK,
    y: BOTTOM + EDGE + (rack.rows - row + 0.5) * HOOK,
  };
}

/** The other way around: which hook is closest to this point on the board? */
export function hookAt(rack: Size & { id: number }, x: number, y: number): Hook | null {
  const column = Math.round(x / HOOK + (rack.columns + 1) / 2);
  const row = Math.round(rack.rows + 0.5 - (y - BOTTOM - EDGE) / HOOK);
  const isThere = row >= 1 && row <= rack.rows && column >= 1 && column <= rack.columns;
  return isThere ? { rack: rack.id, row, column } : null;
}

/** From the board into the room. `front` is how far in front of the board. */
export function inTheRoom(rack: Standing, on: { x: number; y: number }, front = 0): Point {
  const angle = (rack.turned * Math.PI) / 180;
  return {
    x: rack.x + on.x * Math.cos(angle) + front * Math.sin(angle),
    y: on.y,
    z: rack.z - on.x * Math.sin(angle) + front * Math.cos(angle),
  };
}

export type Look = { from: Point; at: Point };

/** From the door, with everything in the picture. `shape` is its width divided by its height. */
export function lookAtAll(racks: Standing[], shape: number, angle: number): Look {
  const corners = racks.flatMap((rack) =>
    [-1, 1].flatMap((side) => [
      inTheRoom(rack, { x: (side * widthOf(rack)) / 2, y: 0 }),
      inTheRoom(rack, { x: (side * widthOf(rack)) / 2, y: BOTTOM + heightOf(rack) + SIGN }),
    ]),
  );
  if (corners.length === 0) {
    return { from: { x: 0, y: 2, z: 6 }, at: { x: 0, y: 1, z: 0 } };
  }
  const middle = (axis: keyof Point) => {
    const values = corners.map((corner) => corner[axis]);
    return (Math.min(...values) + Math.max(...values)) / 2;
  };
  const at = { x: middle("x"), y: middle("y"), z: middle("z") };
  // As tall as a person. But if one stands in front of another, from a ladder.
  const isHidden = racks.some((rack) =>
    racks.some((other) => other.z > rack.z + 1 && Math.abs(other.x - rack.x) < 1.5),
  );
  const direction = { y: isHidden ? 0.6 : 0.16, z: 1 };
  const length = Math.hypot(direction.y, direction.z);
  const [up, front] = [direction.y / length, direction.z / length];
  // Every corner has to fit between the edges. Closer ones need more distance.
  const half = Math.tan((angle * Math.PI) / 360) * 0.92;
  const distance = Math.max(
    ...corners.map((corner) => {
      const [x, y, z] = [corner.x - at.x, corner.y - at.y, corner.z - at.z];
      const towards = y * up + z * front;
      const above = Math.abs(y * front - z * up);
      return towards + Math.max(Math.abs(x) / (half * shape), above / half);
    }),
  );
  return { from: { x: at.x, y: at.y + distance * up, z: at.z + distance * front }, at };
}

/** Right in front of one hook. */
export function lookAtHook(rack: Standing, hook: Hook, shape: number): Look {
  const on = hookOnBoard(rack, hook);
  const distance = shape < 1 ? 3.6 : 3;
  return {
    from: inTheRoom(rack, { x: on.x * 0.8, y: on.y + 0.25 }, distance),
    at: inTheRoom(rack, on),
  };
}

export const placeText = (rack: Pick<Rack, "name">, { row, column }: Omit<Hook, "rack">) =>
  `${rack.name}, row ${row}, hook ${column}`;

/** Where each item belongs. */
export function placesOf(racks: Rack[]): Map<number, { rack: Rack; hook: Hook }> {
  return new Map(
    racks.flatMap((rack) =>
      rack.spots.map(({ asset_id, row, column }) => [
        asset_id,
        { rack, hook: { rack: rack.id, row, column } },
      ]),
    ),
  );
}

/** The same racks after an item was put on a hook, or taken off. Whatever hung there swaps. */
export function hang(racks: Rack[], item: number, to: Hook | null): Rack[] {
  const spots = racks.flatMap((rack) => rack.spots.map((spot) => ({ ...spot, rack: rack.id })));
  const before = spots.find(({ asset_id }) => asset_id === item);
  const there = to && spots.find((spot) => spot !== before && isSame(spot, to));
  const after = spots.filter((spot) => spot !== before && spot !== there);
  if (there && before) {
    after.push({ ...before, asset_id: there.asset_id });
  }
  if (to) {
    after.push({ ...to, asset_id: item });
  }
  return racks.map((rack) => ({
    ...rack,
    spots: after
      .filter((spot) => spot.rack === rack.id)
      .map(({ asset_id, row, column }) => ({ asset_id, row, column })),
  }));
}

export const isSame = (one: Hook, other: Hook) =>
  one.rack === other.rack && one.row === other.row && one.column === other.column;
