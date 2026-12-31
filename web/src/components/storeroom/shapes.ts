import { ExtrudeGeometry, ShapeGeometry } from "three";
import { SVGLoader } from "three/addons/loaders/SVGLoader.js";
import type { Shape } from "@/components/board/shapes";
import { SHAPE_PATHS } from "@/lib/shape-paths";

/** How large an item is on the board, in meters. The outlines are drawn on a 48 by 48 grid. */
const SIZE = 0.46;
const GRID = 48;
const DEPTH = 5;

const PATHS: Record<Shape, { d: string; turned?: number }> = SHAPE_PATHS;

function outlineOf(shape: Shape) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg"><path fill-rule="evenodd" d="${PATHS[shape].d}"/></svg>`;
  return new SVGLoader().parse(svg).paths.flatMap((path) => path.toShapes());
}

function onTheWall<Geometry extends ExtrudeGeometry | ShapeGeometry>(
  geometry: Geometry,
  shape: Shape,
): Geometry {
  geometry.translate(-GRID / 2, -GRID / 2, 0);
  geometry.rotateZ(((PATHS[shape].turned ?? 0) * Math.PI) / 180);
  // In SVG, y goes down. Turning it over keeps the front of every side outside.
  geometry.rotateX(Math.PI);
  geometry.scale(SIZE / GRID, SIZE / GRID, SIZE / GRID);
  return geometry;
}

/** Cut out of a thick sheet of enamel. */
export function thingOf(shape: Shape) {
  const geometry = new ExtrudeGeometry(outlineOf(shape), {
    depth: DEPTH,
    curveSegments: 6,
    bevelThickness: 0.5,
    bevelSize: 0.35,
    bevelSegments: 2,
  });
  geometry.translate(0, 0, -DEPTH - 1);
  return onTheWall(geometry, shape);
}

/** Painted on the board, for when it's away. */
export function shadowOf(shape: Shape) {
  // Turned over, its front would look at the board. Painting both sides is easier than a mirror.
  return onTheWall(new ShapeGeometry(outlineOf(shape), 6), shape);
}
