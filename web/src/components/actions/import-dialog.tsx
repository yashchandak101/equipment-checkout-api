"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { FormError } from "@/components/ui/field";
import { useChange } from "./use-change";

type Props = { open: boolean; onOpenChange: (open: boolean) => void };

export function ImportDialog({ open, onOpenChange }: Props) {
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Import from a spreadsheet"
      description="An Excel or CSV file with one item per row."
    >
      <ImportForm onOpenChange={onOpenChange} />
    </Dialog>
  );
}

const COLUMNS = [
  { name: "Asset tag", example: "CAM-014" },
  { name: "Name", example: "Sony FX3" },
  { name: "Category", example: "Cameras" },
  { name: "Purchase date", example: "2025-04-30" },
  { name: "Location", example: "Main studio" },
  { name: "Serial number", example: "SN0042" },
];
const REQUIRED = 4;

function ImportForm({ onOpenChange }: Pick<Props, "onOpenChange">) {
  const [file, setFile] = useState<File | null>(null);
  const load = useChange({
    run: (chosen: File) =>
      unwrap(
        api.POST("/api/v1/assets/import/", {
          // The description says "string", because that's how OpenAPI writes "a file".
          body: { file: chosen as unknown as string },
          bodySerializer: () => {
            const form = new FormData();
            form.append("file", chosen);
            return form;
          },
        }),
      ),
    success: ({ added }) => `Imported ${added} ${added === 1 ? "item" : "items"}.`,
    onDone: () => onOpenChange(false),
  });
  const rows = load.error instanceof ApiError ? load.error.rows : [];

  function submit(event: FormEvent) {
    event.preventDefault();
    if (file) {
      load.mutate(file);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <div className="overflow-x-auto rounded-sm ring-1 ring-rule">
        <table className="w-full text-xs whitespace-nowrap">
          <thead className="bg-bench text-left">
            <tr>
              {COLUMNS.map(({ name }, index) => (
                <th key={name} className="px-2.5 py-1.5 font-semibold">
                  {name}
                  {index >= REQUIRED && <span className="font-normal text-soft"> (optional)</span>}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr>
              {COLUMNS.map(({ name, example }) => (
                <td key={name} className="px-2.5 py-1.5 text-soft">
                  {example}
                </td>
              ))}
            </tr>
          </tbody>
        </table>
      </div>
      <input
        type="file"
        aria-label="The file to import"
        accept=".xlsx,.csv"
        onChange={(event) => {
          setFile(event.target.files?.[0] ?? null);
          load.reset();
        }}
        className="rounded-md bg-bench p-2.5 text-xs file:mr-3 file:cursor-pointer file:rounded-md file:border-0 file:bg-paper file:px-3 file:py-1.5 file:font-semibold file:text-ink file:ring-1 file:ring-[#9fb2ac] file:ring-inset"
      />
      <FormError>{load.isError && messageOf(load.error)}</FormError>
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
        <Button type="submit" look="main" busy={load.isPending} disabled={!file}>
          Import
        </Button>
      </DialogButtons>
    </form>
  );
}
