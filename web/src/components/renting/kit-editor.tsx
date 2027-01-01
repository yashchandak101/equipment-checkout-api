"use client";

import { useQuery } from "@tanstack/react-query";
import { queries, type Schemas } from "@/api/queries";
import { Field, Select } from "@/components/ui/field";
import { Stepper } from "@/components/ui/stepper";
import { rupees } from "@/lib/money";

type Product = Schemas["Product"];
export type Inside = Product["contents"][number];

const MOST = 50;

type Props = {
  contents: Inside[];
  onChange: (contents: Inside[]) => void;
  /** The kit itself, which can't be in there. */
  except?: string | undefined;
  error?: string | undefined;
};

/** Other products, and how many of each. At zero, one of them is gone again. */
export function KitEditor({ contents, onChange, except, error }: Props) {
  const products = useProducts();
  const isIn = (slug: string) => contents.some(({ product }) => product === slug);
  const others = products.filter(
    ({ slug, contents: inside }) => inside.length === 0 && slug !== except && !isIn(slug),
  );
  const add = (slug: string) => {
    const chosen = products.find((product) => product.slug === slug);
    if (chosen) {
      onChange([...contents, { product: slug, name: chosen.name, quantity: 1 }]);
    }
  };
  const put = (slug: string, quantity: number) =>
    onChange(
      contents
        .map((one) => (one.product === slug ? { ...one, quantity } : one))
        .filter((one) => one.quantity > 0),
    );
  return (
    <div className="flex flex-col gap-3">
      <Field label="What's in it" error={error}>
        {(control) => (
          <Select {...control} value="" onChange={(event) => add(event.target.value)}>
            <option value="">{contents.length > 0 ? "Add one more thing" : "Add something"}</option>
            {others.map(({ slug, name }) => (
              <option key={slug} value={slug}>
                {name}
              </option>
            ))}
          </Select>
        )}
      </Field>
      {contents.length > 0 && (
        <ul aria-label="In this kit" className="border-b border-rule">
          {contents.map(({ product, name, quantity }) => (
            <li
              key={product}
              className="flex items-center justify-between gap-4 border-t border-rule py-2"
            >
              {name}
              <Stepper
                label={`How many of ${name}`}
                value={quantity}
                most={MOST}
                onChange={(next) => put(product, next)}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function useProducts(): Product[] {
  return useQuery(queries.products()).data ?? [];
}

/** What a day costs without the kit, and which rate of GST the things in it have at most. */
export function useAlone(contents: Inside[]): { price: string; rate: number | null } {
  const products = useProducts();
  let price = 0;
  let rate: number | null = null;
  for (const { product, quantity } of contents) {
    const found = products.find(({ slug }) => slug === product);
    price += quantity * (found?.daily_price ?? 0);
    rate = Math.max(rate ?? 0, found?.gst_percent ?? 0);
  }
  return { price: rupees(price), rate };
}
