import type { components } from "@/api/schema";
import { SHAPE_PATHS } from "@/lib/shape-paths";

export type Shape = components["schemas"]["Shape"];

const PATHS: Record<Shape, { d: string; turned?: number }> = SHAPE_PATHS;

export const SHAPES = Object.keys(PATHS) as Shape[];

export function ShapeIcon({ shape, className }: { shape: Shape; className?: string }) {
  const { d, turned } = PATHS[shape];
  return (
    <svg viewBox="0 0 48 48" fill="currentColor" aria-hidden="true" className={className}>
      <path d={d} fillRule="evenodd" transform={turned ? `rotate(${turned} 24 24)` : undefined} />
    </svg>
  );
}
