type Payee = { upi_id: string; name: string };

/**
 * Every UPI app in India understands this. Someone scans it, and the amount is filled in already,
 * so nobody types a zero too many.
 */
export function upiLink({ upi_id, name }: Payee, paise: number, note: string): string {
  const fields = {
    pa: upi_id,
    pn: name,
    am: (paise / 100).toFixed(2),
    cu: "INR",
    tn: note,
  };
  const query = Object.entries(fields).map(([key, value]) => `${key}=${encodeURIComponent(value)}`);
  return `upi://pay?${query.join("&")}`;
}
