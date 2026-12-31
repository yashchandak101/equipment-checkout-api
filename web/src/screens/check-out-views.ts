/** The views of the check-outs page. The server needs them too, to load the right one. */
export const VIEWS = {
  out: { name: "Out now", filters: { open: true }, empty: "Nothing is out." },
  late: { name: "Late", filters: { late: true }, empty: "Nothing is late." },
  returned: { name: "Returned", filters: { open: false }, empty: "Nothing was returned yet." },
} as const;

export type View = keyof typeof VIEWS;

/** What will probably come back late. Only managers see it, if their company wants it. */
export const RISKY = "risky";

export const isView = (value: unknown): value is View =>
  typeof value === "string" && Object.hasOwn(VIEWS, value);

export const filtersFor = (view: View) => VIEWS[view].filters;
