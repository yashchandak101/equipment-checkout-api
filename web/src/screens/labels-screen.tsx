"use client";

import { useSuspenseQuery } from "@tanstack/react-query";
import Link from "next/link";
import { type CSSProperties, useState } from "react";
import { queries } from "@/api/queries";
import type { Item } from "@/components/board/board";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/field";
import { QrCode } from "@/components/ui/qr-code";
import { layOut, SHEETS, type Sheet } from "@/lib/label-sheets";

type Props = { company: string; address: string; only?: number | undefined };

export function LabelsScreen({ company, address, only }: Props) {
  const { data: board } = useSuspenseQuery(queries.board());
  const [sheet, setSheet] = useState<Sheet>(SHEETS[0]);
  const [category, setCategory] = useState("");
  const [used, setUsed] = useState(0);
  const items = board.items.filter(
    (item) => (only === undefined || item.id === only) && (!category || item.category === category),
  );
  const perSheet = sheet.columns * sheet.rows;
  const sheets = layOut(items, perSheet, Math.min(used, perSheet - 1));

  return (
    <main className="min-h-dvh bg-[#dfe7e4] print:bg-white">
      <div className="border-b border-rule bg-paper print:hidden">
        <div className="mx-auto flex max-w-5xl flex-wrap items-end gap-x-5 gap-y-4 px-5 py-6">
          <div className="grow basis-full">
            <Link href="/equipment" className="text-xs text-soft underline underline-offset-3">
              Back to equipment
            </Link>
            <h1 className="title mt-2 text-3xl">Print labels</h1>
            <p className="mt-1.5 text-soft">
              Print at 100%, without "fit to page". Scanning a label opens its item.
            </p>
          </div>
          <Field label="Label sheet">
            {(control) => (
              <Select
                {...control}
                value={sheet.id}
                onChange={(event) =>
                  setSheet(SHEETS.find(({ id }) => id === event.target.value) ?? SHEETS[0])
                }
              >
                {SHEETS.map(({ id, name }) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {only === undefined && (
            <Field label="Which items">
              {(control) => (
                <Select
                  {...control}
                  value={category}
                  onChange={(event) => setCategory(event.target.value)}
                >
                  <option value="">Everything</option>
                  {board.categories.map(({ slug, name }) => (
                    <option key={slug} value={slug}>
                      {name}
                    </option>
                  ))}
                </Select>
              )}
            </Field>
          )}
          <Field label="Labels already used">
            {(control) => (
              <Input
                {...control}
                type="number"
                min={0}
                max={perSheet - 1}
                value={used}
                onChange={(event) => setUsed(event.target.valueAsNumber || 0)}
                className="w-28"
              />
            )}
          </Field>
          <Button look="main" onClick={() => window.print()} disabled={items.length === 0}>
            Print {items.length} {items.length === 1 ? "label" : "labels"}
          </Button>
        </div>
      </div>
      {/* The paper is wider than a phone. The keyboard has to be able to scroll it too. */}
      <section
        aria-label="Preview"
        // biome-ignore lint/a11y/noNoninteractiveTabindex: that's what makes it scroll.
        tabIndex={0}
        className="flex flex-col gap-6 overflow-x-auto p-6 min-[230mm]:items-center print:block print:p-0"
      >
        {sheets.map((places, index) => (
          // biome-ignore lint/suspicious/noArrayIndexKey: a sheet is only its position.
          <SheetOfLabels key={index} {...{ sheet, places, company, address }} />
        ))}
      </section>
    </main>
  );
}

type SheetProps = { sheet: Sheet; places: (Item | null)[] } & Pick<Props, "company" | "address">;

function SheetOfLabels({ sheet, places, company, address }: SheetProps) {
  const style: CSSProperties = {
    padding: `${sheet.top}mm 0 0 ${sheet.left}mm`,
    gridTemplateColumns: `repeat(${sheet.columns}, ${sheet.width}mm)`,
    gridAutoRows: `${sheet.height}mm`,
    columnGap: `${sheet.gap}mm`,
  };
  const isUpright = sheet.height > sheet.width;
  return (
    <div
      className="label-sheet grid shrink-0 content-start bg-white shadow-lg print:shadow-none"
      style={style}
    >
      {places.map((item, index) =>
        item ? (
          <div
            key={item.id}
            className={`flex overflow-hidden rounded-[2mm] p-[2.5mm] text-black outline outline-dashed outline-[#c3cfcb] print:outline-none ${isUpright ? "flex-col items-center text-center" : "items-center gap-[2mm]"}`}
          >
            <QrCode
              text={`${address}/i/${item.label_code}`}
              label={`The code of ${item.asset_tag}`}
              className={isUpright ? "w-[42mm] shrink-0" : "h-full max-w-[45%] shrink-0"}
            />
            <div className="min-w-0 leading-tight">
              <p className="tag-text text-[13pt]">{item.asset_tag}</p>
              <p className="mt-[0.6mm] line-clamp-2 text-[7.5pt]">{item.name}</p>
              <p className="mt-[0.6mm] line-clamp-1 text-[6.5pt]">{company}</p>
            </div>
          </div>
        ) : (
          // biome-ignore lint/suspicious/noArrayIndexKey: an empty place is only its position.
          <span key={`empty ${index}`} />
        ),
      )}
    </div>
  );
}
