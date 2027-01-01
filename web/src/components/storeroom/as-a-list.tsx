import Link from "next/link";
import { type Item, stateText } from "@/components/board/board";
import { Sideways } from "@/components/ui/sideways";
import type { Rack } from "@/lib/storeroom";

type Props = { racks: Rack[]; items: Map<number, Item>; now: number };

/** The same storeroom in words, for whoever can't see the picture or doesn't want to. */
export function AsAList({ racks, items, now }: Props) {
  return (
    <details className="mt-8 border-t border-rule pt-4">
      <summary className="cursor-pointer font-semibold">The same as a list</summary>
      {racks.map((rack) => {
        const at = new Map(rack.spots.map((spot) => [`${spot.row} ${spot.column}`, spot.asset_id]));
        const columns = Array.from({ length: rack.columns }, (_, index) => index + 1);
        const rows = Array.from({ length: rack.rows }, (_, index) => index + 1);
        return (
          <Sideways key={rack.id} label={rack.name} className="mt-6">
            <table className="w-full min-w-max border-collapse text-xs">
              <caption className="title pb-2 text-left text-lg">{rack.name}</caption>
              <thead>
                <tr>
                  <th className="py-1 pr-4 text-left font-normal text-soft">Row</th>
                  {columns.map((column) => (
                    <th key={column} className="py-1 pr-4 text-left font-normal text-soft">
                      Hook {column}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row} className="border-t border-rule align-top">
                    <th className="py-2 pr-4 text-left font-normal text-soft">{row}</th>
                    {columns.map((column) => {
                      const item = items.get(at.get(`${row} ${column}`) ?? -1);
                      return (
                        <td key={column} className="py-2 pr-4">
                          {item ? (
                            <>
                              <Link
                                href={`/equipment/${item.id}`}
                                prefetch={false}
                                className="tag-text underline underline-offset-3"
                              >
                                {item.asset_tag}
                              </Link>
                              <span className="block">{item.name}</span>
                              <span className="block text-soft">{stateText(item, now)}</span>
                            </>
                          ) : (
                            <span className="text-soft">Empty</span>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </Sideways>
        );
      })}
    </details>
  );
}
