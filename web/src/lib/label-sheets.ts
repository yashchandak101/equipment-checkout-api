/** The label sheets that shops sell, in millimeters on A4 paper. */
export type Sheet = {
  id: string;
  name: string;
  columns: number;
  rows: number;
  width: number;
  height: number;
  top: number;
  left: number;
  gap: number;
};

export const SHEETS: [Sheet, ...Sheet[]] = [
  {
    id: "21",
    name: "21 on a sheet, 63.5 × 38.1 mm",
    columns: 3,
    rows: 7,
    width: 63.5,
    height: 38.1,
    top: 15.1,
    left: 7.2,
    gap: 2.5,
  },
  {
    id: "40",
    name: "40 on a sheet, 52.5 × 29.7 mm",
    columns: 4,
    rows: 10,
    width: 52.5,
    height: 29.7,
    top: 0,
    left: 0,
    gap: 0,
  },
  {
    id: "12",
    name: "12 on a sheet, 63.5 × 72 mm",
    columns: 3,
    rows: 4,
    width: 63.5,
    height: 72,
    top: 4.5,
    left: 7.2,
    gap: 2.5,
  },
];

/** Splits labels over sheets. The first `used` places are empty, for a sheet begun earlier. */
export function layOut<Item>(items: Item[], perSheet: number, used: number): (Item | null)[][] {
  const places = [...Array<null>(used).fill(null), ...items];
  const sheets: (Item | null)[][] = [];
  for (let start = 0; start < places.length; start += perSheet) {
    sheets.push(places.slice(start, start + perSheet));
  }
  return sheets;
}
