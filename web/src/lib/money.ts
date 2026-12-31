/** The API counts in paise, so nothing is ever rounded on the way. */
const WHOLE = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});
const EXACT = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });

/** "₹1,25,000", and "₹10.50" when there are paise. */
export function rupees(paise: number): string {
  return (paise % 100 === 0 ? WHOLE : EXACT).format(paise / 100);
}

/** What someone typed, such as "2,500.50", in paise. Null if it isn't an amount. */
export function toPaise(text: string): number | null {
  const clean = text.replace(/[₹,\s]/g, "");
  return /^\d{1,9}(\.\d{1,2})?$/.test(clean) ? Math.round(Number(clean) * 100) : null;
}

/** For the value of a field that `toPaise` reads. */
export function toField(paise: number | null): string {
  return paise === null ? "" : String(paise / 100);
}
