import Svg, { Path } from "react-native-svg";
import type { components } from "@/api/schema";
import { SHAPE_PATHS } from "@/shared/shape-paths";
import { colors } from "./theme";

type Shape = components["schemas"]["Shape"];
const SHAPES: Record<Shape, { d: string; turned?: number }> = SHAPE_PATHS;

export function ShapeIcon({ shape, size, color }: { shape: Shape; size: number; color: string }) {
  const { d, turned } = SHAPES[shape];
  return (
    <Svg width={size} height={size} viewBox="0 0 48 48">
      <Path
        d={d}
        fill={color}
        fillRule="evenodd"
        transform={turned ? `rotate(${turned} 24 24)` : undefined}
      />
    </Svg>
  );
}

export function Mark({ size }: { size: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 32 32">
      <Path
        fill={colors.tape}
        fillRule="evenodd"
        d="M13 3h6l9 8v15a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3V11zm3 4.5a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"
      />
      <Path fill={colors.ink} d="M9 18h14v2.2H9zM9 22.5h9v2.2H9z" />
    </Svg>
  );
}

const LINES = {
  scan: "M4 9V5h4M20 9V5h-4M4 15v4h4M20 15v4h-4M8 9h3v3H8zM13 9h3v3h-3zM8 14h3v2H8zM14 14h2v2h-2z",
  items: "M4 5h16v14H4zM4 12h16M12 5v14",
  waiting: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4.500l3 2",
  person:
    "M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4.500 20c.8-3.700 3.700-5.500 7.500-5.500s6.700 1.800 7.500 5.500",
  back: "M14.500 5.500 8 12l6.500 6.500",
  camera: "M4 8h4l1.500-3h5L16 8h4v11H4zM12 10.500a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  close: "M6 6l12 12M18 6 6 18",
  minus: "M5 12h14",
  plus: "M5 12h14M12 5v14",
  check: "M5 12.500l4.500 4.500L19 7.500",
} as const;

export type LineIconName = keyof typeof LINES;

export function LineIcon({ name, size = 24, color = colors.ink }: LineIconProps) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24">
      <Path
        d={LINES[name]}
        fill="none"
        stroke={color}
        strokeWidth={1.8}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </Svg>
  );
}

type LineIconProps = { name: LineIconName; size?: number; color?: string };
