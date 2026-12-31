export type Picture = { uri: string; width: number; height: number };

/** Plenty for a scratch on a lens cap, and a tenth of what a phone's camera makes. */
const LONGEST_SIDE = 2048;

export function sizeFor({ width, height }: Picture): { width: number; height: number } {
  const scale = Math.min(1, LONGEST_SIDE / Math.max(width, height));
  return { width: Math.round(width * scale), height: Math.round(height * scale) };
}
