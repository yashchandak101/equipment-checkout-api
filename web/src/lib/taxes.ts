import { rupees } from "./money";

/** Everything on a bill with the same rate of GST. */
export type Taxed = {
  percent: number;
  amount: number;
  cgst: number;
  sgst: number;
  igst: number;
};

/** "CGST, 9%". With more than one rate, it also says what each of them is on. */
export function taxRows(taxes: Taxed[]): { name: string; amount: number }[] {
  const isMixed = taxes.length > 1;
  return taxes
    .flatMap(({ percent, amount, cgst, sgst, igst }) => {
      const on = isMixed ? ` on ${rupees(amount)}` : "";
      return [
        { name: `CGST, ${percent / 2}%${on}`, amount: cgst },
        { name: `SGST, ${percent / 2}%${on}`, amount: sgst },
        { name: `IGST, ${percent}%${on}`, amount: igst },
      ];
    })
    .filter(({ amount }) => amount > 0);
}
