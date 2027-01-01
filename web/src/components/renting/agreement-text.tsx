import type { Schemas } from "@/api/queries";
import { AmountRow, signed } from "@/components/shop/amounts";
import { PrintButton } from "@/components/ui/print-button";
import { periodText } from "@/lib/days";
import { listText } from "@/lib/lists";
import { rupees } from "@/lib/money";
import { Lines } from "./signature";

type Content = Schemas["AgreementText"];

/** What they sign, word for word. Whatever isn't in the content mustn't be added here. */
export function AgreementText({ content }: { content: Content }) {
  const { shop, customer, items, rent, tax, rounding, deposit, total } = content;
  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-4 sm:grid-cols-2 print:grid-cols-2">
        <Side
          title="Shop"
          details={[shop.address, shop.phone, shop.gstin && `GSTIN ${shop.gstin}`]}
        >
          {shop.name}
        </Side>
        <Side title="Customer" details={[customer.address, customer.phone]}>
          {customer.name}
        </Side>
      </div>
      <p>
        <span className="text-soft">Rental</span>{" "}
        <span className="tag-text">{content.reference}</span>,{" "}
        {periodText(content.first_day, content.last_day)} {content.last_day.slice(0, 4)}
      </p>
      <ul className="border-b border-rule">
        {items.map((item) => (
          <li key={item.tag} className="border-t border-rule py-2.5">
            <p className="flex flex-wrap justify-between gap-x-4">
              <span>
                <span className="font-semibold">{item.name}</span>{" "}
                <span className="tag-text">{item.tag}</span>
              </span>
              {item.worth !== null && (
                <span className="figures text-soft">A new one costs {rupees(item.worth)}</span>
              )}
            </p>
            {item.serial_number && <p className="text-soft">Serial number {item.serial_number}</p>}
            {item.parts.length > 0 && <p>With {listText(item.parts)}</p>}
          </li>
        ))}
      </ul>
      <dl className="flex flex-col gap-1.5">
        <AmountRow name="Rent">{rupees(rent)}</AmountRow>
        {tax > 0 && <AmountRow name="GST">{rupees(tax)}</AmountRow>}
        {rounding !== 0 && <AmountRow name="Rounding">{signed(rounding)}</AmountRow>}
        {deposit > 0 && <AmountRow name="Deposit">{rupees(deposit)}</AmountRow>}
        <AmountRow name="Total" isTotal>
          {rupees(total)}
        </AmountRow>
      </dl>
      <p className="font-semibold">{content.promise}</p>
      {content.terms && <p className="whitespace-pre-line">{content.terms}</p>}
    </div>
  );
}

type SideProps = { title: string; details: string[]; children: string };

function Side({ title, details, children }: SideProps) {
  return (
    <div>
      <p className="text-soft">{title}</p>
      <p className="font-semibold">{children}</p>
      <p className="whitespace-pre-line">{details.filter(Boolean).join("\n")}</p>
    </div>
  );
}

type SheetProps = { agreement: Schemas["Agreement"]; timeZone: string };

/** The signed copy, for printing. */
export function SignedSheet({ agreement, timeZone }: SheetProps) {
  const { content, signed_by, signed_at, strokes, witness, fingerprint } = agreement;
  const when = new Intl.DateTimeFormat("en-IN", {
    dateStyle: "long",
    timeStyle: "short",
    timeZone,
  }).format(Date.parse(signed_at));
  return (
    <main className="mx-auto my-8 max-w-3xl bg-paper p-8 text-sm print:m-0 print:max-w-none print:p-[14mm] sm:p-12">
      <div className="mb-8 flex items-start justify-between gap-6">
        <h1 className="title text-2xl">Rental agreement</h1>
        <PrintButton />
      </div>
      <AgreementText content={content} />
      <div className="mt-8 break-inside-avoid border-t border-ink pt-5">
        {strokes.length > 0 ? (
          <Lines
            strokes={strokes}
            label={`Signature of ${signed_by}`}
            className="w-72 max-w-full"
          />
        ) : (
          <p className="title mb-3 text-2xl">{signed_by}</p>
        )}
        <p>
          Signed by <strong>{signed_by}</strong> on {when},{" "}
          {witness ? `at the counter with ${witness}` : "on their own page"}
        </p>
        <p className="mt-3 text-xs break-all text-soft">
          Fingerprint of this agreement: {fingerprint}
        </p>
      </div>
    </main>
  );
}
