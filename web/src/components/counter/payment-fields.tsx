"use client";

import { useQuery } from "@tanstack/react-query";
import { queries, type Schemas } from "@/api/queries";
import { useHere } from "@/components/shell/context";
import { Choices } from "@/components/ui/choices";
import { Field, Input } from "@/components/ui/field";
import { QrCode } from "@/components/ui/qr-code";
import { rupees, toPaise } from "@/lib/money";
import { upiLink } from "@/lib/upi";

export type ByHand = Schemas["ByHand"];
export type PaymentDraft = { amount: string; provider: ByHand; note: string };

export const WAYS: { value: ByHand; name: string }[] = [
  { value: "cash", name: "Cash" },
  { value: "upi", name: "UPI" },
  { value: "card", name: "Card machine" },
  { value: "transfer", name: "Bank transfer" },
];

/** In paise, or null if it isn't an amount that they can pay. */
export function amountOf(draft: PaymentDraft, owed: number): number | null {
  const amount = toPaise(draft.amount);
  return amount !== null && amount > 0 && amount <= owed ? amount : null;
}

type Props = {
  draft: PaymentDraft;
  onChange: (draft: PaymentDraft) => void;
  /** What's open. Nobody can pay more than that. */
  owed: number;
  /** What the UPI app shows, such as the number of the rental. */
  about: string;
};

/** How someone at the counter pays. With UPI, they scan the amount instead of typing it. */
export function PaymentFields({ draft, onChange, owed, about }: Props) {
  const { me } = useHere();
  const { data: shop } = useQuery(queries.shop());
  const amount = amountOf(draft, owed);
  const isUpi = draft.provider === "upi";
  return (
    <div className="flex flex-col gap-4">
      <Field
        label="Amount, in rupees"
        error={amount === null ? `Between ₹1 and ${rupees(owed)}.` : undefined}
      >
        {(control) => (
          <Input
            {...control}
            inputMode="decimal"
            value={draft.amount}
            onChange={(event) => onChange({ ...draft, amount: event.target.value })}
            className="sm:max-w-44"
          />
        )}
      </Field>
      <div>
        <Choices
          label="How they pay"
          value={draft.provider}
          onChange={(provider) => onChange({ ...draft, provider })}
          choices={WAYS}
        />
        {isUpi && shop?.upi_id && amount !== null && (
          <figure className="flex items-center gap-4 rounded-md bg-bench p-3">
            <QrCode
              text={upiLink(
                { upi_id: shop.upi_id, name: shop.legal_name || me.company.name },
                amount,
                about,
              )}
              label={`UPI code for ${rupees(amount)}`}
              className="size-36 shrink-0 rounded-sm"
            />
            <figcaption className="text-soft">
              They scan this with any UPI app, and {rupees(amount)} is filled in. Look at your phone
              before you go on: nobody tells Kitroom that it arrived.
            </figcaption>
          </figure>
        )}
        {isUpi && shop && !shop.upi_id && (
          <p className="text-soft">
            Add your UPI ID in the shop settings. Then customers can scan the amount from here.
          </p>
        )}
      </div>
      {draft.provider !== "cash" && (
        <Field label="Number of the payment" hint="You can leave it empty.">
          {(control) => (
            <Input
              {...control}
              maxLength={80}
              autoComplete="off"
              value={draft.note}
              onChange={(event) => onChange({ ...draft, note: event.target.value })}
            />
          )}
        </Field>
      )}
    </div>
  );
}
