import type { ReactNode } from "react";
import type { components } from "@/api/schema";

export type Shape = components["schemas"]["Shape"];

/** Solid outlines, drawn on a 48 by 48 grid, like the painted shapes on a tool wall. */
const DRAWINGS: Record<Shape, ReactNode> = {
  camera: (
    <path
      fillRule="evenodd"
      d="M18 8h12l3 5h8a4 4 0 0 1 4 4v19a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V17a4 4 0 0 1 4-4h8zM24 16.5a9.5 9.5 0 1 0 0 19 9.5 9.5 0 0 0 0-19zm0 4a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11z"
    />
  ),
  lens: <path d="M9 5h30v8.5H9zM12 15.5h24V23H12zM10 25h28v9.5H10zM14 36.5h20V43H14z" />,
  light: (
    <path d="M9 5h30l-6 18H15zM22.5 23h3v10.5l10 9.5h-4.400L24 36.200 16.900 43h-4.400l10-9.5z" />
  ),
  microphone: (
    <path d="M24 3a8 8 0 0 1 8 8v12a8 8 0 0 1-16 0V11a8 8 0 0 1 8-8zM10.5 20.5h3.200V23a10.300 10.300 0 0 0 20.600 0v-2.5h3.200V23a13.5 13.5 0 0 1-11.900 13.400V41H33v3.5H15V41h7.400v-4.600A13.5 13.5 0 0 1 10.5 23z" />
  ),
  laptop: (
    <path
      fillRule="evenodd"
      d="M10 9h28a3 3 0 0 1 3 3v20H7V12a3 3 0 0 1 3-3zm1 4v15h26V13zM3 34h42v2a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4z"
    />
  ),
  drone: (
    <path
      fillRule="evenodd"
      d="M11 3.5a7.5 7.5 0 0 1 6.800 10.700l3.300 3.300h5.800l3.300-3.300a7.5 7.5 0 1 1 3.600 3.600L30.5 21v6l3.300 3.200a7.5 7.5 0 1 1-3.600 3.600l-3.300-3.300h-5.800l-3.300 3.300a7.5 7.5 0 1 1-3.600-3.600l3.300-3.200v-6l-3.300-3.200A7.5 7.5 0 1 1 11 3.5zm0 4a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zm26 0a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zm-26 26a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7zm26 0a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z"
    />
  ),
  vehicle: (
    <path
      fillRule="evenodd"
      d="M5 11h23a2 2 0 0 1 2 2v2h7.5a3 3 0 0 1 2.5 1.300l5.200 7.900a3 3 0 0 1 .5 1.600V34h-4.300a6 6 0 0 1-11.800 0H18.400a6 6 0 0 1-11.800 0H3V13a2 2 0 0 1 2-2zm28 7.5V24h8.5l-3.600-5.5zM12.5 30a3 3 0 1 0 0 6 3 3 0 0 0 0-6zm23 0a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"
    />
  ),
  tool: (
    <path
      transform="rotate(42 24 24)"
      d="M19.5 1.600a10 10 0 0 0-1 17.200V41a5.5 5.5 0 0 0 11 0V18.800a10 10 0 0 0-1-17.200V10.5h-9z"
    />
  ),
  sensor: (
    <path d="M9 17.5a15 11 0 0 1 30 0V20H9zM11 22h26v5.5H11zM22 29.5h4V38l7 6.5h-4.5L24 40.300l-4.5 4.200H15l7-6.5z" />
  ),
  tripod: (
    <path d="M15 3h18v8H15zM21 13h6v6.5L36.5 45h-4.200L25.600 27.300V45h-3.200V27.300L15.700 45h-4.200L21 19.5z" />
  ),
  case: (
    <path
      fillRule="evenodd"
      d="M18 6h12a4 4 0 0 1 4 4v3h8a3 3 0 0 1 3 3v8.5H3V16a3 3 0 0 1 3-3h8v-3a4 4 0 0 1 4-4zm0 4v3h12v-3zM3 27h17v3h8v-3h17v11a3 3 0 0 1-3 3H6a3 3 0 0 1-3-3z"
    />
  ),
};

export const SHAPES = Object.keys(DRAWINGS) as Shape[];

export function ShapeIcon({ shape, className }: { shape: Shape; className?: string }) {
  return (
    <svg viewBox="0 0 48 48" fill="currentColor" aria-hidden="true" className={className}>
      {DRAWINGS[shape]}
    </svg>
  );
}
