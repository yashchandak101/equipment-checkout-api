import { encode } from "uqr";

type Props = { text: string; label: string; className?: string };

/** Dark on white whatever is around it, with the white edge that scanners need. */
export function QrCode({ text, label, className }: Props) {
  // "M" still scans when a sixth of a printed label is scratched or dirty.
  const { data, size } = encode(text, { ecc: "M", border: 2 });
  return (
    <svg
      viewBox={`0 0 ${size} ${size}`}
      shapeRendering="crispEdges"
      role="img"
      aria-label={label}
      className={className}
    >
      <rect width={size} height={size} fill="#fff" />
      <path d={pathOf(data)} fill="#000" />
    </svg>
  );
}

/** One rectangle for each run of dark squares, which is much smaller than one per square. */
export function pathOf(rows: boolean[][]): string {
  let path = "";
  rows.forEach((row, y) => {
    let start = -1;
    for (let x = 0; x <= row.length; x++) {
      if (row[x] && start === -1) {
        start = x;
      } else if (!row[x] && start !== -1) {
        path += `M${start} ${y}h${x - start}v1h${start - x}z`;
        start = -1;
      }
    }
  });
  return path;
}
