import { describe, expect, it } from "vitest";
import {
  boxAround,
  distanceText,
  group,
  holes,
  metersBetween,
  metersPerPixel,
  moveBy,
  readPlace,
  tilesFor,
  toPlace,
  toScreen,
  viewAround,
  zoomAt,
} from "@/lib/map";

const INDORE = { lat: 22.7196, lon: 75.8577 };
const BHOPAL = { lat: 23.2599, lon: 77.4126 };
const SIZE = { width: 800, height: 600 };
const VIEW = { center: INDORE, zoom: 12.3 };

describe("the map's arithmetic", () => {
  it("puts the center into the middle, and north above it", () => {
    expect(toScreen(INDORE, VIEW, SIZE)).toEqual({ x: 400, y: 300 });
    const north = toScreen({ ...INDORE, lat: 22.8 }, VIEW, SIZE);
    expect(north.x).toBeCloseTo(400);
    expect(north.y).toBeLessThan(300);
  });

  it("finds its way back from the screen", () => {
    for (const point of [
      { x: 0, y: 0 },
      { x: 800, y: 600 },
      { x: 123, y: 456 },
    ]) {
      const back = toScreen(toPlace(point, VIEW, SIZE), VIEW, SIZE);
      expect(back.x).toBeCloseTo(point.x, 5);
      expect(back.y).toBeCloseTo(point.y, 5);
    }
  });

  it("keeps the place under the pointer when it zooms", () => {
    const pointer = { x: 700, y: 100 };
    const place = toPlace(pointer, VIEW, SIZE);
    const after = toScreen(place, zoomAt(VIEW, 1.7, pointer, SIZE), SIZE);
    expect(after.x).toBeCloseTo(pointer.x, 5);
    expect(after.y).toBeCloseTo(pointer.y, 5);
  });

  it("follows a finger", () => {
    const moved = toScreen(INDORE, moveBy(VIEW, { x: 30, y: -20 }), SIZE);
    expect(moved.x).toBeCloseTo(430);
    expect(moved.y).toBeCloseTo(280);
  });

  it("measures like the API does", () => {
    expect(metersBetween(INDORE, BHOPAL) / 1000).toBeCloseTo(170.4, 0);
    // A kilometer on the ground is a kilometer on the screen.
    const [left, right] = [toScreen(INDORE, VIEW, SIZE), toScreen(BHOPAL, VIEW, SIZE)];
    const pixels = Math.hypot(left.x - right.x, left.y - right.y);
    expect((pixels * metersPerPixel(VIEW)) / 170_400).toBeCloseTo(1, 1);
  });

  it("shows everything that it's asked to fit in", () => {
    const view = viewAround([INDORE, BHOPAL], SIZE);
    for (const place of [INDORE, BHOPAL]) {
      const { x, y } = toScreen(place, view ?? VIEW, SIZE);
      expect(x).toBeGreaterThan(60);
      expect(x).toBeLessThan(740);
      expect(y).toBeGreaterThan(60);
      expect(y).toBeLessThan(540);
    }
    expect(viewAround([INDORE], SIZE)?.zoom).toBe(15);
    // Half of the map is under a card, so both are in the other half.
    const beside = viewAround([INDORE, BHOPAL], SIZE, 400) ?? VIEW;
    expect(toScreen(INDORE, beside, SIZE).x).toBeGreaterThan(460);
    expect(toScreen(BHOPAL, beside, SIZE).x).toBeLessThan(740);
    expect(viewAround([], SIZE)).toBeNull();
    const [southWest, northEast] = boxAround(INDORE, 1000);
    expect(metersBetween(southWest ?? INDORE, northEast ?? INDORE)).toBeCloseTo(2828, -1);
  });

  it("never has too many or too few holes", () => {
    for (let zoom = 2; zoom <= 19; zoom += 0.1) {
      const { pixels } = holes({ center: INDORE, zoom });
      expect(pixels).toBeGreaterThanOrEqual(24);
      expect(pixels).toBeLessThan(61);
    }
    expect(holes(VIEW).meters).toBe(1000);
  });

  it("groups what would cover each other", () => {
    const points = [0, 5, 100, 108, 300].map((x) => ({ x, y: 0 }));
    const groups = group(points, (point) => point, 20);
    expect(groups.map((things) => things.length)).toEqual([2, 2, 1]);
  });

  it("covers the whole screen with pictures", () => {
    const tiles = tilesFor(VIEW, SIZE);
    const total = tiles.reduce((area, { left, top, width }) => {
      const across = Math.min(left + width, SIZE.width) - Math.max(left, 0);
      const down = Math.min(top + width, SIZE.height) - Math.max(top, 0);
      return area + across * down;
    }, 0);
    expect(total).toBeCloseTo(SIZE.width * SIZE.height, 3);
    expect(tiles.every(({ z }) => z === 12)).toBe(true);
  });

  it("reads coordinates the way that other maps write them", () => {
    expect(readPlace("22.7533, 75.8937")).toEqual({ lat: 22.7533, lon: 75.8937 });
    expect(readPlace(" -33.86 151.21 ")).toEqual({ lat: -33.86, lon: 151.21 });
    for (const text of ["", "Indore", "95, 10", "22.75", "1, 2, 3"]) {
      expect(readPlace(text)).toBeNull();
    }
  });

  it("writes distances with as many digits as anyone needs", () => {
    expect([4, 347, 999, 3449, 12_900].map(distanceText)).toEqual([
      "0 m",
      "350 m",
      "1.0 km",
      "3.4 km",
      "13 km",
    ]);
  });
});
