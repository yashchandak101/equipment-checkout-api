"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useDeferredValue } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, TextArea } from "@/components/ui/field";
import { STATE_CHOICES } from "@/lib/states";

type Known = Schemas["KnownCustomer"];
export type Someone = {
  known: Known | null;
  phone: string;
  full_name: string;
  email: string;
  address: string;
  gstin: string;
  state: Schemas["State"];
};

type Props = {
  value: Someone;
  onChange: (value: Someone) => void;
  problems: Record<string, string>;
};

/** Who rents. The phone number comes first, because that finds everyone who was here before. */
export function Who({ value, onChange, problems }: Props) {
  const set = (change: Partial<Someone>) => onChange({ ...value, ...change });
  if (value.known) {
    return <KnownCustomer customer={value.known} onForget={() => set({ known: null })} />;
  }
  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Phone number" error={problems.phone}>
          {(control) => (
            <Input
              {...control}
              type="tel"
              required
              autoComplete="off"
              value={value.phone}
              onChange={(event) => set({ phone: event.target.value })}
            />
          )}
        </Field>
        <Field label="Name" error={problems.full_name}>
          {(control) => (
            <Input
              {...control}
              required
              autoComplete="off"
              maxLength={120}
              value={value.full_name}
              onChange={(event) => set({ full_name: event.target.value })}
            />
          )}
        </Field>
      </div>
      <Matches value={value} onPick={(known) => set({ known, state: known.state })} />
      <Field
        label="Email"
        hint="If they have one, they get the details and a link to their rental."
        error={problems.email}
      >
        {(control) => (
          <Input
            {...control}
            type="email"
            autoComplete="off"
            value={value.email}
            onChange={(event) => set({ email: event.target.value })}
          />
        )}
      </Field>
      <details>
        <summary className="cursor-pointer font-semibold underline-offset-3 hover:underline">
          Address and GST number
        </summary>
        <div className="mt-4 grid gap-5 sm:grid-cols-2">
          <div className="sm:col-span-2">
            <Field label="Address" error={problems.address}>
              {(control) => (
                <TextArea
                  {...control}
                  rows={2}
                  maxLength={500}
                  value={value.address}
                  onChange={(event) => set({ address: event.target.value })}
                />
              )}
            </Field>
          </div>
          <Field label="State" hint="It decides which GST applies.">
            {(control) => (
              <Select
                {...control}
                value={value.state}
                onChange={(event) => set({ state: event.target.value as Schemas["State"] })}
              >
                {STATE_CHOICES.map(({ code, name }) => (
                  <option key={code} value={code}>
                    {name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          <Field label="GST number" hint="Only for companies." error={problems.gstin}>
            {(control) => (
              <Input
                {...control}
                maxLength={15}
                value={value.gstin}
                onChange={(event) => set({ gstin: event.target.value })}
              />
            )}
          </Field>
        </div>
      </details>
    </div>
  );
}

function Matches({ value, onPick }: { value: Someone; onPick: (known: Known) => void }) {
  const typed = value.phone.replace(/\D/g, "").length >= 4 ? value.phone : value.full_name;
  const search = useDeferredValue(typed.trim());
  const list = useInfiniteQuery({
    ...queries.customers({ search }),
    select: rowsOf,
    enabled: search.length >= 3,
  });
  const found = search.length >= 3 ? (list.data ?? []).slice(0, 4) : [];
  if (found.length === 0) {
    return null;
  }
  return (
    <div>
      <p className="mb-1 text-soft">You know someone like that:</p>
      <ul className="border-b border-rule">
        {found.map((known) => (
          <li key={known.id} className="border-t border-rule">
            <button
              type="button"
              onClick={() => onPick(known)}
              className="flex w-full cursor-pointer flex-wrap justify-between gap-x-4 px-2 py-2.5 text-left hover:bg-bench"
            >
              <span className="font-semibold">{known.full_name}</span>
              <span className="figures text-soft">{known.phone}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function KnownCustomer({ customer, onForget }: { customer: Known; onForget: () => void }) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-md bg-bench p-4">
      <div>
        <p className="text-base font-semibold">{customer.full_name}</p>
        <p className="figures">{customer.phone}</p>
        <p className="mt-1 text-soft">{historyOf(customer)}</p>
        {customer.note && <p className="mt-2 whitespace-pre-line">{customer.note}</p>}
        {customer.is_blocked && (
          <p role="alert" className="mt-2 font-semibold text-late-ink">
            You don't rent to them any more.
          </p>
        )}
      </div>
      <Button size="small" onClick={onForget}>
        Someone else
      </Button>
    </div>
  );
}

/** "Rented 4 times, and was late once." */
export function historyOf({
  rental_count,
  late_count,
}: Pick<Known, "rental_count" | "late_count">): string {
  const times = (count: number) =>
    count === 1 ? "once" : count === 2 ? "twice" : `${count} times`;
  if (rental_count === 0) {
    return "Hasn't picked anything up yet.";
  }
  const late = late_count === 0 ? "and never late" : `and was late ${times(late_count)}`;
  return `Rented ${times(rental_count)}, ${late}.`;
}
