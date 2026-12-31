"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useDeferredValue, useState } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { PersonDialog, useInvite } from "@/components/actions/person-dialog";
import { useHere } from "@/components/shell/context";
import { ROLE_NAMES } from "@/components/shell/nav";
import { Button } from "@/components/ui/button";
import { Choices } from "@/components/ui/choices";
import { Input } from "@/components/ui/field";
import { Magnifier } from "@/components/ui/icons";
import { cell, headCell, More, Nothing, PageHeader, Waiting } from "@/components/ui/page";

type Person = Schemas["Employee"];

export function PeopleScreen({ initialSearch = "" }: { initialSearch?: string }) {
  const { can, isDemo } = useHere();
  const [search, setSearch] = useState(initialSearch);
  const [works, setWorks] = useState<"here" | "left">("here");
  const [editing, setEditing] = useState<Person | "new" | null>(null);
  const wanted = useDeferredValue(search) || undefined;
  const list = useInfiniteQuery({
    ...queries.people({ search: wanted, is_active: works === "here" }),
    select: rowsOf,
  });
  const invite = useInvite();

  return (
    <>
      <PageHeader
        title="People"
        actions={
          <Button look="main" onClick={() => setEditing("new")}>
            Add person
          </Button>
        }
      />
      <div className="flex flex-wrap items-start justify-between gap-x-4">
        <search className="relative mb-4 min-w-56 grow sm:max-w-sm">
          <span className="pointer-events-none absolute inset-y-0 left-3 grid place-items-center text-soft">
            <Magnifier />
          </span>
          <Input
            type="search"
            aria-label="Search people"
            placeholder="Name, email or code"
            className="pl-10"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
        </search>
        <Choices
          label="Which people"
          value={works}
          onChange={setWorks}
          choices={[
            { value: "here", name: "Work here" },
            { value: "left", name: "Left" },
          ]}
        />
      </div>
      <Waiting list={list} />
      {list.data?.length === 0 && (
        <Nothing>{wanted ? "Nobody matches that." : "Nobody has left."}</Nothing>
      )}
      {list.data && list.data.length > 0 && (
        <table className="w-full">
          <thead>
            <tr>
              <th className={headCell}>Name</th>
              <th className={`${headCell} max-md:hidden`}>Code</th>
              <th className={`${headCell} max-sm:hidden`}>Role</th>
              <th className={headCell}>
                <span className="sr-only">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {list.data.map((person) => (
              <tr key={person.id} className="border-t border-rule">
                <td className={cell}>
                  <span className="font-semibold">{person.full_name}</span>
                  <span className="block text-soft">{person.email}</span>
                  <span className="block text-soft sm:hidden">{ROLE_NAMES[person.role]}</span>
                </td>
                <td className={`${cell} max-md:hidden`}>
                  <span className="tag-text text-soft">{person.employee_code}</span>
                </td>
                <td className={`${cell} max-sm:hidden`}>{ROLE_NAMES[person.role]}</td>
                <td className={`${cell} text-right`}>
                  <span className="inline-flex flex-wrap justify-end gap-2">
                    {person.is_active && !person.can_sign_in && !isDemo && (
                      <Button
                        size="small"
                        busy={invite.isPending && invite.variables === person.employee_code}
                        onClick={() => invite.mutate(person.employee_code)}
                      >
                        Invite
                      </Button>
                    )}
                    {(person.role !== "OWNER" || can("manage_company")) && (
                      <Button
                        size="small"
                        aria-label={`Edit ${person.full_name}`}
                        onClick={() => setEditing(person)}
                      >
                        Edit
                      </Button>
                    )}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <More list={list} />
      <PersonDialog
        open={editing !== null}
        onOpenChange={() => setEditing(null)}
        person={editing === "new" || editing === null ? undefined : editing}
      />
    </>
  );
}
