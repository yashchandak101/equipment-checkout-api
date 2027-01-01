import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import { rupees } from "@/lib/money";

type Amounts = {
  discount: number;
  rent: number;
  cgst: number;
  sgst: number;
  igst: number;
  deposit: number;
  total: number;
};

/** The sum at the bottom of a bill. Taxes that don't apply aren't there. */
export function AmountRows({ discount, rent, cgst, sgst, igst, deposit, total }: Amounts) {
  const rows = [
    { name: "Rent", amount: rent + discount },
    { name: "Discount", amount: -discount },
    { name: "CGST, 9%", amount: cgst },
    { name: "SGST, 9%", amount: sgst },
    { name: "IGST, 18%", amount: igst },
    { name: "Deposit, paid back at the end", amount: deposit },
  ].filter(({ amount }) => amount !== 0);
  return (
    <dl className="flex flex-col gap-1.5">
      {rows.map(({ name, amount }) => (
        <AmountRow key={name} name={name}>
          {amount < 0 ? `−${rupees(-amount)}` : rupees(amount)}
        </AmountRow>
      ))}
      <AmountRow name="Total" isTotal>
        {rupees(total)}
      </AmountRow>
    </dl>
  );
}

type RowProps = { name: ReactNode; isTotal?: boolean; children: ReactNode };

export function AmountRow({ name, isTotal, children }: RowProps) {
  return (
    <div
      className={cx(
        "flex justify-between gap-6",
        isTotal && "mt-1 border-t border-rule pt-2.5 text-base font-semibold",
      )}
    >
      <dt className={isTotal ? "" : "text-soft"}>{name}</dt>
      <dd className="figures">{children}</dd>
    </div>
  );
}
