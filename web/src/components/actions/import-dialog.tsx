"use client";

import { useMutation } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { FormError } from "@/components/ui/field";
import { listText } from "@/lib/lists";
import { useChange } from "./use-change";

type Props = { open: boolean; onOpenChange: (open: boolean) => void };

export function ImportDialog({ open, onOpenChange }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Import from a spreadsheet"
      description="Take the list that you have already, as an Excel or CSV file. Only the names have to be in it."
    >
      <ImportForm onOpenChange={onOpenChange} />
    </Dialog>
  );
}

const EXAMPLE = [
  "Name,Category,Quantity,Rent per day,Rent per week,Deposit,GST,Value",
  "Sony FX3,Cameras,2,3500,17500,30000,18%,340000",
  "Aputure 600d,Lights,3,1500,,10000,18%,145000",
  "C-stand,Lights,12,100,,,18%,",
  "Mavic 4,Drones,1,3000,15000,30000,5%,250000",
].join("\n");

/** With `isCheck`, the API only says what it would do. */
function send(file: File, isCheck: boolean): Promise<Schemas["Imported"]> {
  return unwrap(
    api.POST("/api/v1/assets/import/", {
      // The description says "string", because that's how OpenAPI writes "a file".
      body: { file: file as unknown as string, only_check: isCheck },
      bodySerializer: () => {
        const form = new FormData();
        form.append("file", file);
        form.append("only_check", String(isCheck));
        return form;
      },
    }),
  );
}

function ImportForm({ onOpenChange }: Pick<Props, "onOpenChange">) {
  const [file, setFile] = useState<File | null>(null);
  const check = useMutation({ mutationFn: (chosen: File) => send(chosen, true) });
  const load = useChange({
    run: (chosen: File) => send(chosen, false),
    success: ({ added, products }) =>
      `Imported ${itemsText(added)}.${products > 0 ? ` ${thingsText(products)} in your shop now.` : ""}`,
    onDone: () => onOpenChange(false),
  });
  const error = load.error ?? check.error;
  const rows = error instanceof ApiError ? error.rows : [];
  const understood = check.data;

  const choose = (chosen: File | null) => {
    setFile(chosen);
    load.reset();
    check.reset();
    if (chosen) {
      check.mutate(chosen);
    }
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (file && understood) {
      load.mutate(file);
    }
  };

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <p className="text-soft">
        Kitroom also understands the category, how many there are, the price for a day or a week,
        the deposit, GST, tags, serial numbers, when you bought it, and where it is. What has a
        price gets into your shop.{" "}
        <a
          href={`data:text/csv;charset=utf-8,${encodeURIComponent(EXAMPLE)}`}
          download="example.csv"
          className="font-semibold text-ink underline underline-offset-3"
        >
          Download an example
        </a>
      </p>
      <input
        type="file"
        aria-label="The file to import"
        accept=".xlsx,.csv"
        onChange={(event) => choose(event.target.files?.[0] ?? null)}
        className="rounded-md bg-bench p-2.5 text-xs file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-paper file:px-3 file:py-1.5 file:font-semibold file:text-ink file:ring-1 file:ring-[#9fb2ac] file:ring-inset"
      />
      {check.isPending && <p className="text-soft">Reading it…</p>}
      {understood && !load.isError && <Understood {...understood} />}
      <FormError>{error && messageOf(error)}</FormError>
      {rows.length > 0 && (
        <ul className="figures max-h-48 overflow-y-auto text-xs">
          {rows.map(({ row, column, message }) => (
            <li key={`${row} ${column} ${message}`} className="border-t border-rule py-1.5">
              <span className="font-semibold">
                Row {row}, {column.replaceAll("_", " ")}:
              </span>{" "}
              {message}
            </li>
          ))}
        </ul>
      )}
      <DialogButtons>
        <Button onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button type="submit" look="main" busy={load.isPending} disabled={!understood}>
          {understood ? `Import ${itemsText(understood.added)}` : "Import"}
        </Button>
      </DialogButtons>
    </form>
  );
}

/** What will happen, before it does. */
function Understood(understood: Schemas["Imported"]) {
  const { added, products, without_price, new_tags, categories, not_used } = understood;
  return (
    <div aria-live="polite" className="rounded-md bg-bench px-4 py-3">
      <p className="font-semibold">
        {itemsText(added)} in {listText(categories)}
      </p>
      <ul className="mt-1.5 flex flex-col gap-1 text-soft">
        <li>
          {products > 0
            ? `${thingsText(products)} ready to rent, because they have a price.`
            : "Nothing has a price in it. Afterwards, you can set them all at once."}
        </li>
        {products > 0 && without_price.length > 0 && (
          <li>Without a price: {firstOf(without_price)}.</li>
        )}
        {new_tags > 0 && (
          <li>
            {new_tags === added ? "They all get" : `${new_tags} of them get`} a new tag, such as
            CAM-001.
          </li>
        )}
        {not_used.length > 0 && <li>Kitroom leaves out: {not_used.join(", ")}.</li>}
      </ul>
    </div>
  );
}

/** Whoever reads this sees at once if a note at the end of the list became an item. */
const firstOf = (names: string[]) =>
  listText(names.length > 6 ? [...names.slice(0, 5), `${names.length - 5} others`] : names);
const itemsText = (count: number) => (count === 1 ? "1 item" : `${count} items`);
const thingsText = (count: number) => (count === 1 ? "1 thing is" : `${count} things are`);
