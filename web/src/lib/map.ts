/**
 * The arithmetic behind the map. It uses the same projection as street maps on the web ("Web
 * Mercator"), so their pictures fit underneath.
 */

export type Place = { lat: number; lon: number };
export type Point = { x: number; y: number };
export type Size = { width: number; height: number };
/** Zoom 0 shows the whole world in 256 pixels, and every step makes it twice as large. */
export type View = { center: Place; zoom: number };

const TILE = 256;
const AROUND_THE_WORLD = 40_075_017; // Meters.
const EARTH_RADIUS = 6_371_000;
const NORTHERNMOST = 85; // Beyond this, the projection goes to infinity.
const CLOSEST = 19;
const FARTHEST = 2;
const radians = (degrees: number) => (degrees * Math.PI) / 180;
const between = (value: number, least: number, most: number) =>
  Math.min(Math.max(value, least), most);

function project({ lat, lon }: Place, zoom: number): Point {
  const size = TILE * 2 ** zoom;
  const sine = Math.sin(radians(between(lat, -NORTHERNMOST, NORTHERNMOST)));
  return {
    x: (lon / 360 + 0.5) * size,
    y: (0.5 - Math.log((1 + sine) / (1 - sine)) / (4 * Math.PI)) * size,
  };
}

function unproject({ x, y }: Point, zoom: number): Place {
  const size = TILE * 2 ** zoom;
  const angle = Math.PI * (1 - (2 * y) / size);
  return {
    lat: (Math.atan(Math.sinh(angle)) * 180) / Math.PI,
    lon: (x / size - 0.5) * 360,
  };
}

/** Where a place is on the screen, counted from the map's top left corner. */
export function toScreen(place: Place, { center, zoom }: View, { width, height }: Size): Point {
  const [at, middle] = [project(place, zoom), project(center, zoom)];
  return { x: at.x - middle.x + width / 2, y: at.y - middle.y + height / 2 };
}

/** What's under a point on the screen. */
export function toPlace({ x, y }: Point, { center, zoom }: View, { width, height }: Size): Place {
  const middle = project(center, zoom);
  return unproject({ x: middle.x + x - width / 2, y: middle.y + y - height / 2 }, zoom);
}

export function moveBy({ center, zoom }: View, { x, y }: Point): View {
  const middle = project(center, zoom);
  return { center: unproject({ x: middle.x - x, y: middle.y - y }, zoom), zoom };
}

/** What's under the pointer stays under the pointer. */
export function zoomAt(view: View, steps: number, point: Point, size: Size): View {
  const zoom = between(view.zoom + steps, FARTHEST, CLOSEST);
  const under = project(toPlace(point, view, size), zoom);
  const middle = { x: under.x - point.x + size.width / 2, y: under.y - point.y + size.height / 2 };
  return { center: unproject(middle, zoom), zoom };
}

export function metersPerPixel({ center, zoom }: View): number {
  return (Math.cos(radians(center.lat)) * AROUND_THE_WORLD) / (TILE * 2 ** zoom);
}

const ROOM = 64;

/**
 * The closest view that shows all of these places, with some room around them. Something may
 * cover a part of the map on its left side, and then they end up next to it.
 */
export function viewAround(places: Place[], { width, height }: Size, covered = 0): View | null {
  if (places.length === 0 || width === 0) {
    return null;
  }
  const points = places.map((place) => project(place, 0));
  const xs = points.map(({ x }) => x);
  const ys = points.map(({ y }) => y);
  const [left, right] = [Math.min(...xs), Math.max(...xs)];
  const [top, bottom] = [Math.min(...ys), Math.max(...ys)];
  const larger = Math.min(
    Math.max(width - covered - 2 * ROOM, 40) / Math.max(right - left, 1e-9),
    Math.max(height - 2 * ROOM, 40) / Math.max(bottom - top, 1e-9),
  );
  // Closer than this, a single item would fill the screen with nothing around it.
  const zoom = between(Math.log2(larger), FARTHEST, 15);
  const center = unproject({ x: (left + right) / 2, y: (top + bottom) / 2 }, 0);
  return moveBy({ center, zoom }, { x: covered / 2, y: 0 });
}

/** The corners of a box around a circle, for `viewAround`. */
export function boxAround({ lat, lon }: Place, radius: number): Place[] {
  const up = (radius / EARTH_RADIUS) * (180 / Math.PI);
  const across = up / Math.cos(radians(lat));
  return [
    { lat: lat - up, lon: lon - across },
    { lat: lat + up, lon: lon + across },
  ];
}

/** 10, 20, 50, 100 and so on, up to 5000 kilometers. */
const HOLES = [10, 100, 1000, 10_000, 100_000, 1_000_000].flatMap((n) => [n, 2 * n, 5 * n]);

/** The wall's holes are the scale. There are always between 24 and 60 pixels between them. */
export function holes(view: View): { meters: number; pixels: number } {
  const scale = metersPerPixel(view);
  const meters = HOLES.find((distance) => distance / scale >= 24) ?? 5_000_000;
  return { meters, pixels: meters / scale };
}

/** The haversine formula, like in backend/tracking/geometry.py. */
export function metersBetween(a: Place, b: Place): number {
  const up = Math.sin(radians(b.lat - a.lat) / 2) ** 2;
  const across = Math.sin(radians(b.lon - a.lon) / 2) ** 2;
  const share = up + Math.cos(radians(a.lat)) * Math.cos(radians(b.lat)) * across;
  return 2 * EARTH_RADIUS * Math.asin(Math.min(1, Math.sqrt(share)));
}

/** "350 m", "3.4 km", "120 km". */
export function distanceText(meters: number): string {
  if (meters < 995) {
    return `${Math.round(meters / 10) * 10} m`;
  }
  const kilometers = meters / 1000;
  return `${kilometers < 10 ? kilometers.toFixed(1) : Math.round(kilometers)} km`;
}

/** Puts together what would lie on top of each other. The first one of a group stands for it. */
export function group<Thing>(
  things: Thing[],
  pointOf: (thing: Thing) => Point,
  closest: number,
): Thing[][] {
  const groups: { at: Point; things: Thing[] }[] = [];
  for (const thing of things) {
    const point = pointOf(thing);
    const near = groups.find(({ at }) => Math.hypot(at.x - point.x, at.y - point.y) < closest);
    if (near) {
      near.things.push(thing);
    } else {
      groups.push({ at: point, things: [thing] });
    }
  }
  return groups.map((one) => one.things);
}

/** "22.7533, 75.8937", the way that people copy it from another map. Null if it's something else. */
export function readPlace(text: string): Place | null {
  const match = text.trim().match(/^(-?\d{1,2}(?:\.\d+)?)[,;\s]+(-?\d{1,3}(?:\.\d+)?)$/);
  const [lat, lon] = [Number(match?.[1]), Number(match?.[2])];
  return match && Math.abs(lat) <= 90 && Math.abs(lon) <= 180 ? { lat, lon } : null;
}

export const placeText = ({ lat, lon }: Place) => `${lat.toFixed(5)}, ${lon.toFixed(5)}`;

type Tile = {
  id: string;
  x: number;
  y: number;
  z: number;
  left: number;
  top: number;
  width: number;
};

/** The pictures of a street map that cover the screen. */
export function tilesFor(view: View, size: Size): Tile[] {
  const z = Math.round(view.zoom);
  const width = TILE * 2 ** (view.zoom - z);
  const middle = project(view.center, view.zoom);
  const [startX, startY] = [middle.x - size.width / 2, middle.y - size.height / 2];
  const tiles: Tile[] = [];
  for (let y = Math.floor(startY / width); y * width < startY + size.height; y += 1) {
    for (let x = Math.floor(startX / width); x * width < startX + size.width; x += 1) {
      if (y >= 0 && y < 2 ** z) {
        // Around the world and back to where it starts.
        const column = ((x % 2 ** z) + 2 ** z) % 2 ** z;
        const [left, top] = [x * width - startX, y * width - startY];
        tiles.push({ id: `${z}/${x}/${y}`, x: column, y, z, left, top, width });
      }
    }
  }
  return tiles;
}
