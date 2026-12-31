import { PrintButton } from "@/components/ui/print-button";
import { periodText } from "@/lib/days";
import { rupees } from "@/lib/money";

type Party = { name: string; address: string; state: string; gstin: string };

/** What the API kept when the invoice was made. */
export type InvoiceContent = {
  seller: Party;
  buyer: Party;
  reference: string;
  first_day: string;
  last_day: string;
  lines: { text: string; quantity: number; days: number | null; amount: number }[];
  amount: number;
  cgst: number;
  sgst: number;
  igst: number;
  total: number;
};

/** The code for renting out equipment without someone to operate it. */
const SAC = "9973";

const withYear = (date: string, timeZone: string) =>
  new Intl.DateTimeFormat("en-IN", { dateStyle: "long", timeZone }).format(Date.parse(date));

type Props = { number: string; date: string; timeZone: string; content: InvoiceContent };

export function InvoiceSheet({ number, date, timeZone, content }: Props) {
  const { seller, buyer, lines } = content;
  const taxes = [
    { name: "CGST 9%", amount: content.cgst },
    { name: "SGST 9%", amount: content.sgst },
    { name: "IGST 18%", amount: content.igst },
  ].filter(({ amount }) => amount > 0);
  const amountCell = "figures py-2.5 pl-4 text-right";
  return (
    <main className="mx-auto my-8 max-w-3xl bg-paper p-8 text-sm print:m-0 print:max-w-none print:p-[14mm] sm:p-12">
      <div className="mb-8 flex items-start justify-between gap-6">
        <h1 className="title text-2xl">{seller.gstin ? "Tax invoice" : "Bill of supply"}</h1>
        <PrintButton />
      </div>
      <div className="mb-8 grid gap-6 sm:grid-cols-3 print:grid-cols-3">
        <PartyDetails title="From" party={seller} />
        <PartyDetails title="To" party={buyer} />
        <dl className="grid grid-cols-[auto_1fr] content-start gap-x-4 gap-y-1">
          <dt className="text-soft">Number</dt>
          <dd className="font-semibold">{number}</dd>
          <dt className="text-soft">Date</dt>
          <dd>{withYear(date, timeZone)}</dd>
          <dt className="text-soft">Rental</dt>
          <dd>{content.reference}</dd>
          <dt className="text-soft">For</dt>
          <dd>{periodText(content.first_day, content.last_day)}</dd>
        </dl>
      </div>
      <table className="w-full">
        <thead className="border-b border-ink text-left text-xs">
          <tr>
            <th className="py-2 font-semibold">What</th>
            <th className="py-2 pl-4 font-semibold">SAC</th>
            <th className="py-2 pl-4 text-right font-semibold">Items</th>
            <th className="py-2 pl-4 text-right font-semibold">Days</th>
            <th className="py-2 pl-4 text-right font-semibold">Amount</th>
          </tr>
        </thead>
        <tbody>
          {lines.map((line) => (
            <tr key={line.text} className="border-b border-rule">
              <td className="py-2.5">{line.text}</td>
              <td className="py-2.5 pl-4">{SAC}</td>
              <td className={amountCell}>{line.quantity}</td>
              <td className={amountCell}>{line.days ?? ""}</td>
              <td className={amountCell}>{rupees(line.amount)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          {taxes.map(({ name, amount }) => (
            <tr key={name}>
              <th colSpan={4} className="py-1.5 text-right font-normal">
                {name}
              </th>
              <td className="figures py-1.5 pl-4 text-right">{rupees(amount)}</td>
            </tr>
          ))}
          <tr className="text-base">
            <th colSpan={4} className="py-2 text-right font-semibold">
              Total
            </th>
            <td className="figures py-2 pl-4 text-right font-semibold">{rupees(content.total)}</td>
          </tr>
        </tfoot>
      </table>
    </main>
  );
}

function PartyDetails({ title, party }: { title: string; party: Party }) {
  return (
    <div>
      <h2 className="text-soft">{title}</h2>
      <p className="font-semibold">{party.name}</p>
      <p className="whitespace-pre-line">{party.address}</p>
      <p>{party.state}</p>
      {party.gstin && <p>GSTIN {party.gstin}</p>}
    </div>
  );
}
