"use client";

import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useHere } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, Input, Select } from "@/components/ui/field";
import { sayProblem } from "@/components/ui/messages";
import { useChange } from "./use-change";

type Person = Schemas["Employee"];
type Props = { open: boolean; onOpenChange: (open: boolean) => void; person?: Person | undefined };

export const ROLES: { value: Schemas["Role"]; name: string; can: string }[] = [
  { value: "MEMBER", name: "Member", can: "Takes, returns and books items for themselves." },
  { value: "MANAGER", name: "Manager", can: "Also acts for others and looks after the equipment." },
  { value: "OWNER", name: "Owner", can: "Also changes roles, API keys and the company." },
];

/** Emails someone a link to join. An earlier link stops working. */
export function useInvite() {
  return useChange({
    run: (employeeCode: string) =>
      unwrap(
        api.POST("/api/v1/employees/{employee_code}/invite/", {
          params: { path: { employee_code: employeeCode } },
        }),
      ),
    success: () => "Sent an invitation. The link works for 7 days.",
    onError: sayProblem,
  });
}

export function PersonDialog(props: Props) {
  return (
    <Dialog
      open={props.open}
      onOpenChange={props.onOpenChange}
      title={props.person ? props.person.full_name : "Add a person"}
    >
      <PersonForm {...props} />
    </Dialog>
  );
}

function PersonForm({ person, onOpenChange }: Props) {
  const { can, isDemo } = useHere();
  const [fullName, setFullName] = useState(person?.full_name ?? "");
  const [email, setEmail] = useState(person?.email ?? "");
  const [role, setRole] = useState<Schemas["Role"]>(person?.role ?? "MEMBER");
  const [isActive, setIsActive] = useState(person?.is_active ?? true);
  const [invites, setInvites] = useState(!person && !isDemo);

  const invite = useInvite();
  const save = useChange({
    run: async (body: Schemas["EmployeeRequest"]) => {
      if (person) {
        const path = { employee_code: person.employee_code };
        return unwrap(api.PATCH("/api/v1/employees/{employee_code}/", { body, params: { path } }));
      }
      return unwrap(api.POST("/api/v1/employees/", { body }));
    },
    success: ({ full_name }) => `${person ? "Saved" : "Added"} ${full_name}.`,
    onDone: ({ employee_code }) => {
      onOpenChange(false);
      if (!person && invites) {
        invite.mutate(employee_code);
      }
    },
  });
  const errors = save.error instanceof ApiError ? save.error.fields : {};

  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate({
      full_name: fullName,
      email,
      // Only owners can change roles, so nobody else sees the field.
      ...(can("manage_company") ? { role } : {}),
      ...(person ? { is_active: isActive } : {}),
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Field label="Full name" error={errors.full_name}>
        {(control) => (
          <Input
            {...control}
            value={fullName}
            onChange={(event) => setFullName(event.target.value)}
            required
            maxLength={120}
          />
        )}
      </Field>
      <Field label="Email" error={errors.email}>
        {(control) => (
          <Input
            {...control}
            type="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        )}
      </Field>
      {can("manage_company") && (
        <Field
          label="Role"
          hint={ROLES.find(({ value }) => value === role)?.can}
          error={errors.role}
        >
          {(control) => (
            <Select
              {...control}
              value={role}
              onChange={(event) => setRole(event.target.value as Schemas["Role"])}
            >
              {ROLES.map(({ value, name }) => (
                <option key={value} value={value}>
                  {name}
                </option>
              ))}
            </Select>
          )}
        </Field>
      )}
      {person ? (
        <Checkbox
          checked={isActive}
          onChange={(event) => setIsActive(event.target.checked)}
          label={
            <>
              Works here.{" "}
              <span className="text-soft">
                Without this, they can't sign in or take anything. Their history stays.
              </span>
            </>
          }
        />
      ) : (
        <Checkbox
          checked={invites}
          disabled={isDemo}
          onChange={(event) => setInvites(event.target.checked)}
          label={
            <>
              Send an invitation, so they can sign in themselves.{" "}
              {isDemo && <span className="text-soft">Demo companies don't send emails.</span>}
            </>
          }
        />
      )}
      <FormError>
        {save.isError && Object.keys(errors).length === 0 && messageOf(save.error)}
      </FormError>
      <DialogButtons>
        <Button onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button type="submit" look="main" busy={save.isPending}>
          {person ? "Save" : "Add person"}
        </Button>
      </DialogButtons>
    </form>
  );
}
