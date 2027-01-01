/**
 * Signatures as lines of a pen. Each one is a list of numbers: x, y, x, y, in a box of 1000 by
 * 300. That's small, sharp at any size, and the same on a phone and on a big screen.
 */
export type Stroke = number[];

export const BOX = { width: 1000, height: 300 };
/** Closer than this, and nobody sees a difference. */
const SMALLEST_STEP = 4;
/** What the API takes. Nobody's name is that long. */
const MOST_NUMBERS = 2000;
const FEWEST_NUMBERS = 20;

type Area = { left: number; top: number; width: number; height: number };

/** Where a finger or a mouse is, in the box. A pen that leaves the box stays on its edge. */
export function pointIn(area: Area, x: number, y: number): [number, number] {
  const within = (value: number, size: number, most: number) =>
    Math.round(Math.min(1, Math.max(0, value / size)) * most);
  return [
    within(x - area.left, area.width, BOX.width),
    within(y - area.top, area.height, BOX.height),
  ];
}

/** The line with one more point, or the same line if that wouldn't change anything. */
export function extend(stroke: Stroke, [x, y]: [number, number]): Stroke {
  const [lastX = Number.POSITIVE_INFINITY, lastY = 0] = stroke.slice(-2);
  const isFar = Math.hypot(x - lastX, y - lastY) >= SMALLEST_STEP;
  return isFar && stroke.length < MOST_NUMBERS ? [...stroke, x, y] : stroke;
}

/** More than a dot. */
export const isSignature = (strokes: Stroke[]): boolean =>
  strokes.reduce((total, stroke) => total + stroke.length, 0) >= FEWEST_NUMBERS;

/** For an SVG. The corners are rounded, like ink. */
export function pathOf(stroke: Stroke): string {
  const [x = 0, y = 0] = stroke;
  let path = `M${x} ${y}`;
  for (let at = 2; at < stroke.length - 2; at += 2) {
    const [fromX = 0, fromY = 0, toX = 0, toY = 0] = stroke.slice(at, at + 4);
    path += `Q${fromX} ${fromY} ${(fromX + toX) / 2} ${(fromY + toY) / 2}`;
  }
  return `${path}L${stroke.at(-2) ?? x} ${stroke.at(-1) ?? y}`;
}
