"use client";

import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { Picker } from "@/components/ui/picker";

type Control = { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean };
type Asset = Pick<Schemas["Asset"], "id" | "asset_tag" | "name">;
type Person = Pick<Schemas["Employee"], "employee_code" | "full_name" | "email">;

type ItemPickerProps = {
  value: Asset | null;
  onChange: (value: Asset | null) => void;
  /** For a check-out only what's here can be chosen. For a booking anything can. */
  onlyHere?: boolean;
  control: Control;
};

export function ItemPicker({ value, onChange, onlyHere, control }: ItemPickerProps) {
  const status = onlyHere ? ("AVAILABLE" as const) : undefined;
  return (
    <Picker<Asset>
      value={value}
      onChange={onChange}
      control={control}
      placeholder="Search by name or tag"
      nothingFound={onlyHere ? "Nothing here matches that." : "Nothing matches that."}
      labelOf={(item) => `${item.asset_tag} ${item.name}`}
      keyOf={(item) => item.id}
      row={(item) => (
        <>
          <span className="tag-text mr-2.5 text-soft">{item.asset_tag}</span>
          {item.name}
        </>
      )}
      search={(text) => ({
        queryKey: ["assets", "picker", text, status],
        queryFn: async () => {
          const query = { search: text || undefined, status, page_size: 20 };
          return (await unwrap(api.GET("/api/v1/assets/", { params: { query } }))).results;
        },
      })}
    />
  );
}

type PersonPickerProps = {
  value: Person | null;
  onChange: (value: Person | null) => void;
  control: Control;
};

export function PersonPicker({ value, onChange, control }: PersonPickerProps) {
  return (
    <Picker<Person>
      value={value}
      onChange={onChange}
      control={control}
      placeholder="Search by name or email"
      nothingFound="Nobody matches that."
      labelOf={(person) => person.full_name}
      keyOf={(person) => person.employee_code}
      row={(person) => (
        <>
          {person.full_name}
          <span className="ml-2.5 text-xs text-soft">{person.email}</span>
        </>
      )}
      search={(text) => ({
        queryKey: ["people", "picker", text],
        queryFn: async () => {
          const query = { search: text || undefined, is_active: true, page_size: 20 };
          return (await unwrap(api.GET("/api/v1/employees/", { params: { query } }))).results;
        },
      })}
    />
  );
}
