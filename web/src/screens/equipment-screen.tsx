"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { ImportDialog } from "@/components/actions/import-dialog";
import { ItemDialog } from "@/components/actions/item-dialog";
import { useHere } from "@/components/shell/context";
import { Button, buttonClass } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/field";
import { Magnifier } from "@/components/ui/icons";
import { Menu, MenuItem } from "@/components/ui/menu";
import { cell, headCell, More, Nothing, PageHeader, Waiting } from "@/components/ui/page";

export const STATUS_NAMES: Record<Schemas["AssetStatus"], string> = {
  AVAILABLE: "Here",
  CHECKED_OUT: "Out",
  MAINTENANCE: "Being repaired",
};

export function Status({ status }: { status: Schemas["AssetStatus"] }) {
  const color = {
    AVAILABLE: "bg-wall",
    CHECKED_OUT: "bg-tape ring-1 ring-ink/25",
    MAINTENANCE: "bg-[#8aa39d]",
  }[status];
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <span aria-hidden="true" className={`size-2.5 rounded-[2px] ${color}`} />
      {STATUS_NAMES[status]}
    </span>
  );
}

type Filters = Parameters<typeof queries.assets>[0];

export function EquipmentScreen() {
  const { can } = useHere();
  const [filters, setFilters] = useState<Filters>({});
  const [open, setOpen] = useState<"item" | "import" | null>(null);
  const wanted = useDeferredValue(filters);
  const list = useInfiniteQuery({ ...queries.assets(wanted), select: rowsOf });
  const categories = useQuery(queries.categories());
  const locations = useQuery(queries.locations());
  const nameOf = (slug: string) => categories.data?.find((c) => c.slug === slug)?.name ?? slug;
  const change = (name: keyof Filters, value: string) =>
    setFilters((before) => ({ ...before, [name]: value || undefined }));
  const isFiltered = Object.values(filters).some(Boolean);

  return (
    <>
      <PageHeader
        title="Equipment"
        actions={
          can("manage_assets") && (
            <>
              <Link href="/labels" className={buttonClass("plain")}>
                Print labels
              </Link>
              <Menu triggerClassName={buttonClass("plain")} trigger="Spreadsheet">
                <MenuItem onClick={() => setOpen("import")}>Import from Excel or CSV</MenuItem>
                {/* Plain links, because the browser saves the file by itself. */}
                <MenuItem render={<a href="/api/v1/assets/export/?file_type=xlsx" />}>
                  Export to Excel
                </MenuItem>
                <MenuItem render={<a href="/api/v1/assets/export/?file_type=csv" />}>
                  Export to CSV
                </MenuItem>
              </Menu>
              <Button look="main" onClick={() => setOpen("item")}>
                Add item
              </Button>
            </>
          )
        }
      />
      <search className="mb-4 flex flex-wrap gap-2">
        <div className="relative w-full sm:max-w-sm">
          <span className="pointer-events-none absolute inset-y-0 left-3 grid place-items-center text-soft">
            <Magnifier />
          </span>
          <Input
            type="search"
            aria-label="Search equipment"
            placeholder="Name, tag or serial number"
            className="pl-10"
            value={filters.search ?? ""}
            onChange={(event) => change("search", event.target.value)}
          />
        </div>
        <Select
          aria-label="Category"
          className="min-w-0 flex-1 px-2.5 pr-6 sm:w-auto sm:flex-none sm:px-3 sm:pr-8"
          value={filters.category ?? ""}
          onChange={(event) => change("category", event.target.value)}
        >
          <option value="">Category</option>
          {categories.data?.map(({ slug, name }) => (
            <option key={slug} value={slug}>
              {name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Place"
          className="min-w-0 flex-1 px-2.5 pr-6 sm:w-auto sm:flex-none sm:px-3 sm:pr-8"
          value={filters.location ?? ""}
          onChange={(event) => change("location", event.target.value)}
        >
          <option value="">Place</option>
          {locations.data?.map(({ id, name }) => (
            <option key={id} value={name}>
              {name}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Status"
          className="min-w-0 flex-1 px-2.5 pr-6 sm:w-auto sm:flex-none sm:px-3 sm:pr-8"
          value={filters.status ?? ""}
          onChange={(event) => change("status", event.target.value)}
        >
          <option value="">Status</option>
          {Object.entries(STATUS_NAMES).map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </Select>
      </search>
      <Waiting list={list} />
      {list.data?.length === 0 && (
        <Nothing
          action={isFiltered && <Button onClick={() => setFilters({})}>Clear the filters</Button>}
        >
          {isFiltered ? "Nothing matches these filters." : "There's no equipment yet."}
        </Nothing>
      )}
      {list.data && list.data.length > 0 && (
        <table className="w-full" aria-busy={wanted !== filters || undefined}>
          <thead>
            <tr>
              <th className={headCell}>Item</th>
              <th className={`${headCell} max-md:hidden`}>Category</th>
              <th className={`${headCell} max-md:hidden`}>Kept at</th>
              <th className={headCell}>Now</th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((item) => (
              <tr key={item.id} className="relative border-t border-rule hover:bg-paper">
                <td className={cell}>
                  {/* The link covers the whole row. */}
                  <Link href={`/equipment/${item.id}`} className="after:absolute after:inset-0">
                    <span className="tag-text mr-3 inline-block min-w-18 text-soft">
                      {item.asset_tag}
                    </span>
                    <span className="font-semibold">{item.name}</span>
                  </Link>
                </td>
                <td className={`${cell} max-md:hidden`}>{nameOf(item.category)}</td>
                <td className={`${cell} max-md:hidden`}>{item.location}</td>
                <td className={cell}>
                  <Status status={item.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <More list={list} />
      <ItemDialog open={open === "item"} onOpenChange={() => setOpen(null)} />
      <ImportDialog open={open === "import"} onOpenChange={() => setOpen(null)} />
    </>
  );
}
