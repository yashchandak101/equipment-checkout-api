"use client";

import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { SHAPES, type Shape, ShapeIcon } from "@/components/board/shapes";
import { PaymentSection } from "@/components/renting/payment-section";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, Input, Select } from "@/components/ui/field";
import { sayProblem } from "@/components/ui/messages";
import { PageHeader, Section } from "@/components/ui/page";
import { ShownOnce } from "@/components/ui/shown-once";
import { EVENT_NAMES } from "@/lib/events";
import { agoText, dateTime } from "@/lib/time";

export function SettingsScreen({ mcpUrl }: { mcpUrl: string }) {
  const { can } = useHere();
  return (
    <>
      <PageHeader title="Settings" />
      {can("manage_company") && <CompanySection />}
      <CategorySection />
      <PlaceSection />
      {can("manage_company") && <PaymentSection />}
      {can("manage_company") && <ApiKeySection mcpUrl={mcpUrl} />}
      {can("manage_webhooks") && <WebhookSection />}
    </>
  );
}

const rowClass = "flex items-center justify-between gap-4 border-b border-rule py-2.5 first:pt-0";

function CompanySection() {
  const { me } = useHere();
  const router = useRouter();
  const [name, setName] = useState(me.company.name);
  const [timezone, setTimezone] = useState(me.company.timezone);
  const [items, setItems] = useState(me.company.items_per_person);
  const [days, setDays] = useState(me.company.longest_loan_days);
  const [monthlyReport, setMonthlyReport] = useState(me.company.monthly_report);
  const [predictsLate, setPredictsLate] = useState(me.company.predicts_late);
  const [usesAssistant, setUsesAssistant] = useState(me.company.uses_assistant);
  const { data: assistant } = useQuery(queries.assistant());
  const save = useChange({
    run: (body: Schemas["PatchedCompanyRequest"]) =>
      unwrap(api.PATCH("/api/v1/company/", { body })),
    success: () => "Saved the company.",
    // The name and time zone are part of the frame around every page.
    onDone: () => router.refresh(),
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    save.mutate({
      name,
      timezone,
      items_per_person: items,
      longest_loan_days: days,
      monthly_report: monthlyReport,
      predicts_late: predictsLate,
      uses_assistant: usesAssistant,
    });
  }
  return (
    <Section
      title="Company"
      about="Everyone sees dates and times in the company's time zone, wherever they are."
    >
      <form onSubmit={submit} className="flex max-w-md flex-col gap-5">
        <Field label="Name">
          {(control) => (
            <Input
              {...control}
              value={name}
              onChange={(event) => setName(event.target.value)}
              required
              maxLength={120}
            />
          )}
        </Field>
        <Field label="Time zone">
          {(control) => (
            <Select
              {...control}
              value={timezone}
              onChange={(event) => setTimezone(event.target.value)}
            >
              {timeZones(me.company.timezone).map((zone) => (
                <option key={zone} value={zone}>
                  {zone.replaceAll("_", " ")}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <div className="grid grid-cols-2 gap-5">
          <Field label="Items per person" hint="At the same time.">
            {(control) => (
              <Input
                {...control}
                type="number"
                min={1}
                max={100}
                required
                value={items}
                onChange={(event) => setItems(event.target.valueAsNumber)}
              />
            )}
          </Field>
          <Field label="Longest loan" hint="In days.">
            {(control) => (
              <Input
                {...control}
                type="number"
                min={1}
                max={365}
                required
                value={days}
                onChange={(event) => setDays(event.target.valueAsNumber)}
              />
            )}
          </Field>
        </div>
        <Checkbox
          label="Email managers the numbers of the last month, on the first of every month."
          checked={monthlyReport}
          onChange={(event) => setMonthlyReport(event.target.checked)}
        />
        <Checkbox
          label="Tell managers what will probably come back late. It learns from your own check-outs, and nobody else's."
          checked={predictsLate}
          onChange={(event) => setPredictsLate(event.target.checked)}
        />
        <Checkbox
          label={
            <>
              Let people ask the assistant.{" "}
              {assistant && assistant.goes_to.length > 0
                ? `Their questions, and what it looks up for them, are sent to ${assistant.goes_to.join(" and ")}.`
                : "Questions stay on this server."}
            </>
          }
          checked={usesAssistant}
          onChange={(event) => setUsesAssistant(event.target.checked)}
        />
        <FormError>{save.isError && messageOf(save.error)}</FormError>
        <div>
          <Button type="submit" busy={save.isPending}>
            Save
          </Button>
        </div>
      </form>
    </Section>
  );
}

function timeZones(current: string): string[] {
  const all = Intl.supportedValuesOf("timeZone");
  return all.includes(current) ? all : [current, ...all];
}

function CategorySection() {
  const { data } = useQuery(queries.categories());
  const add = useChange({
    run: (body: Schemas["CategoryRequest"]) => unwrap(api.POST("/api/v1/categories/", { body })),
    success: ({ name }) => `Added ${name}.`,
  });
  const change = useChange({
    run: ({ id, shape }: { id: number; shape: Shape }) =>
      unwrap(api.PATCH("/api/v1/categories/{id}/", { body: { shape }, params: { path: { id } } })),
    success: ({ name }) => `Saved ${name}.`,
    onError: sayProblem,
  });
  const remove = useChange({
    run: (id: number) =>
      unwrap(api.DELETE("/api/v1/categories/{id}/", { params: { path: { id } } })),
    success: () => "Removed the category.",
    onError: sayProblem,
  });
  return (
    <Section title="Categories" about="Each has its own part of the board, and a shape.">
      <ul className="max-w-xl">
        {data?.map(({ id, name, shape }) => (
          <li key={id} className={rowClass}>
            <span className="flex items-center gap-3">
              <ShapeIcon shape={shape} className="size-7 text-wall" />
              {name}
            </span>
            <span className="flex items-center gap-2">
              <Select
                aria-label={`Shape for ${name}`}
                value={shape}
                onChange={(event) => change.mutate({ id, shape: event.target.value as Shape })}
                className="min-h-8 w-auto sm:text-xs"
              >
                {SHAPES.map((value) => (
                  <option key={value} value={value}>
                    {value[0]?.toUpperCase() + value.slice(1)}
                  </option>
                ))}
              </Select>
              <Button size="small" aria-label={`Remove ${name}`} onClick={() => remove.mutate(id)}>
                Remove
              </Button>
            </span>
          </li>
        ))}
      </ul>
      <AddByName label="New category" change={add} />
    </Section>
  );
}

function PlaceSection() {
  const { data } = useQuery(queries.locations());
  const add = useChange({
    run: (body: Schemas["LocationRequest"]) => unwrap(api.POST("/api/v1/locations/", { body })),
    success: ({ name }) => `Added ${name}.`,
  });
  const remove = useChange({
    run: (id: number) =>
      unwrap(api.DELETE("/api/v1/locations/{id}/", { params: { path: { id } } })),
    success: () => "Removed the place.",
    onError: sayProblem,
  });
  return (
    <Section title="Places" about="Where equipment is kept, such as an office or a warehouse.">
      <ul className="max-w-xl">
        {data?.map(({ id, name, address }) => (
          <li key={id} className={rowClass}>
            <span>
              {name}
              {address && <span className="block text-xs text-soft">{address}</span>}
            </span>
            <Button size="small" aria-label={`Remove ${name}`} onClick={() => remove.mutate(id)}>
              Remove
            </Button>
          </li>
        ))}
      </ul>
      <AddByName label="New place" change={add} />
    </Section>
  );
}

type AddByNameProps = {
  label: string;
  change: {
    mutate: (body: { name: string }, options: { onSuccess: () => void }) => void;
    isPending: boolean;
    isError: boolean;
    error: unknown;
  };
};

function AddByName({ label, change }: AddByNameProps) {
  const [name, setName] = useState("");
  function submit(event: FormEvent) {
    event.preventDefault();
    change.mutate({ name: name.trim() }, { onSuccess: () => setName("") });
  }
  return (
    <form onSubmit={submit} className="mt-4 flex max-w-xl flex-col gap-2">
      <div className="flex items-end gap-2">
        <div className="grow">
          <Field label={label} error={change.isError ? messageOf(change.error) : undefined}>
            {(control) => (
              <Input
                {...control}
                value={name}
                onChange={(event) => setName(event.target.value)}
                required
                maxLength={60}
              />
            )}
          </Field>
        </div>
        <Button type="submit" busy={change.isPending} className={change.isError ? "mb-6" : ""}>
          Add
        </Button>
      </div>
    </form>
  );
}

const PERMISSION_NAMES: Record<Schemas["Permission"], string> = {
  act_for_others: "Check out, return and book for anyone",
  manage_assets: "Add and change equipment",
  manage_people: "Add and change people",
  view_reports: "Read reports and history",
  track_items: "See where items are",
  manage_rentals: "Rent to customers and see payments",
  manage_webhooks: "Change webhooks",
  manage_company: "Change the company, roles and API keys",
};

function ApiKeySection({ mcpUrl }: { mcpUrl: string }) {
  const { timeZone } = useHere();
  const now = useNow();
  const { data } = useInfiniteQuery({ ...queries.apiKeys(), select: rowsOf });
  const [isAdding, setIsAdding] = useState(false);
  const revoke = useChange({
    run: (id: number) => unwrap(api.DELETE("/api/v1/api-keys/{id}/", { params: { path: { id } } })),
    success: () => "Revoked the key. It stopped working.",
    onError: sayProblem,
  });
  return (
    <Section
      title="API keys"
      about="Let other programs use Kitroom. A key can never do more than you can."
      action={<Button onClick={() => setIsAdding(true)}>Create key</Button>}
    >
      {data?.length === 0 && <p className="text-soft">There are no keys.</p>}
      <ul>
        {data?.map((key) => (
          <li key={key.id} className={rowClass}>
            <span className="min-w-0">
              <span className="font-semibold">{key.name}</span>{" "}
              <span className="tag-text text-soft">{key.shown_as}</span>
              <span className="block text-xs text-soft">
                Created by {key.created_by} on {dateTime(key.created_at, timeZone, now)}.{" "}
                {key.last_used_at ? `Used ${agoText(key.last_used_at, now)}.` : "Never used."}
              </span>
            </span>
            <Button
              size="small"
              aria-label={`Revoke ${key.name}`}
              busy={revoke.isPending && revoke.variables === key.id}
              onClick={() => revoke.mutate(key.id)}
            >
              Revoke
            </Button>
          </li>
        ))}
      </ul>
      <p className="mt-4 max-w-prose text-soft">
        AI programs can use a key too, such as Claude Code. They connect with MCP, at this address:{" "}
        <code className="font-[inherit] font-semibold text-ink select-all">{mcpUrl}</code>
      </p>
      <Dialog open={isAdding} onOpenChange={setIsAdding} title="Create an API key">
        <ApiKeyForm onClose={() => setIsAdding(false)} />
      </Dialog>
    </Section>
  );
}

function ApiKeyForm({ onClose }: { onClose: () => void }) {
  const { me } = useHere();
  const [name, setName] = useState("");
  const [permissions, setPermissions] = useState<Schemas["Permission"][]>([]);
  const create = useChange({
    run: (body: Schemas["ApiKeyRequest"]) => unwrap(api.POST("/api/v1/api-keys/", { body })),
  });
  if (create.data) {
    return <ShownOnce what="key" secret={create.data.key} onClose={onClose} />;
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    create.mutate({ name, permissions });
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Field label="Name" hint="What will use it, so you know which one to revoke later.">
        {(control) => (
          <Input
            {...control}
            value={name}
            onChange={(event) => setName(event.target.value)}
            required
            maxLength={80}
            placeholder="Inventory sync"
          />
        )}
      </Field>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 font-semibold">It may also</legend>
        {me.permissions.map((permission) => (
          <Checkbox
            key={permission}
            label={PERMISSION_NAMES[permission]}
            checked={permissions.includes(permission)}
            onChange={(event) =>
              setPermissions((before) =>
                event.target.checked
                  ? [...before, permission]
                  : before.filter((other) => other !== permission),
              )
            }
          />
        ))}
      </fieldset>
      <FormError>{create.isError && messageOf(create.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={create.isPending}>
          Create key
        </Button>
      </DialogButtons>
    </form>
  );
}

function WebhookSection() {
  const { data } = useInfiniteQuery({ ...queries.webhooks(), select: rowsOf });
  const [isAdding, setIsAdding] = useState(false);
  const change = useChange({
    run: ({ id, is_active }: { id: string; is_active: boolean }) =>
      unwrap(
        api.PATCH("/api/v1/webhooks/{id}/", { body: { is_active }, params: { path: { id } } }),
      ),
    success: ({ is_active }) => (is_active ? "Turned on." : "Turned off."),
    onError: sayProblem,
  });
  const remove = useChange({
    run: (id: string) => unwrap(api.DELETE("/api/v1/webhooks/{id}/", { params: { path: { id } } })),
    success: () => "Removed the address.",
    onError: sayProblem,
  });
  return (
    <Section
      title="Webhooks"
      about="Kitroom can tell your other systems about changes the moment they happen. Every message is signed."
      action={<Button onClick={() => setIsAdding(true)}>Add address</Button>}
    >
      {data?.length === 0 && <p className="text-soft">No system is listening yet.</p>}
      <ul>
        {data?.map((hook) => (
          <li key={hook.id} className={rowClass}>
            <span className="min-w-0">
              <span className="block truncate font-semibold">{hook.url}</span>
              <span className="block text-xs text-soft">
                {hook.is_active ? "" : "Off. "}
                {hook.event_types.length
                  ? hook.event_types.map((type) => EVENT_NAMES[type]).join(", ")
                  : "Every event"}
              </span>
            </span>
            <span className="flex shrink-0 gap-2">
              <Button
                size="small"
                onClick={() => change.mutate({ id: hook.id, is_active: !hook.is_active })}
              >
                {hook.is_active ? "Turn off" : "Turn on"}
              </Button>
              <Button
                size="small"
                aria-label={`Remove ${hook.url}`}
                onClick={() => remove.mutate(hook.id)}
              >
                Remove
              </Button>
            </span>
          </li>
        ))}
      </ul>
      {data && data.length > 0 && <FailedDeliveries />}
      <Dialog open={isAdding} onOpenChange={setIsAdding} title="Add an address">
        <WebhookForm onClose={() => setIsAdding(false)} />
      </Dialog>
    </Section>
  );
}

function WebhookForm({ onClose }: { onClose: () => void }) {
  const [url, setUrl] = useState("");
  const create = useChange({
    run: (body: Schemas["WebhookEndpointRequest"]) =>
      unwrap(api.POST("/api/v1/webhooks/", { body })),
  });
  if (create.data) {
    return <ShownOnce what="signing secret" secret={create.data.secret} onClose={onClose} />;
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    create.mutate({ url });
  }
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <Field
        label="Address"
        hint="It has to start with https://"
        error={create.isError ? messageOf(create.error) : undefined}
      >
        {(control) => (
          <Input
            {...control}
            type="url"
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            required
            placeholder="https://example.com/kitroom"
          />
        )}
      </Field>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={create.isPending}>
          Add address
        </Button>
      </DialogButtons>
    </form>
  );
}

/** Only the ones that need someone. The rest take care of themselves. */
function FailedDeliveries() {
  const { data } = useInfiniteQuery({ ...queries.deliveries({ status: "DEAD" }), select: rowsOf });
  const retry = useChange({
    run: (id: number) =>
      unwrap(api.POST("/api/v1/webhook-deliveries/{id}/retry/", { params: { path: { id } } })),
    success: () => "It will be sent again in a moment.",
    onError: sayProblem,
  });
  if (!data?.length) {
    return <p className="mt-4 text-xs text-soft">Every message has arrived so far.</p>;
  }
  return (
    <>
      <h3 className="mt-6 font-semibold">These never arrived</h3>
      <ul>
        {data.map((delivery) => (
          <li key={delivery.id} className={rowClass}>
            <span className="min-w-0">
              {EVENT_NAMES[delivery.event_type as Schemas["EventType"]] ?? delivery.event_type}
              <span className="block truncate text-xs text-soft">
                {delivery.attempts} attempts. {delivery.last_error}
              </span>
            </span>
            <Button size="small" onClick={() => retry.mutate(delivery.id)}>
              Send again
            </Button>
          </li>
        ))}
      </ul>
    </>
  );
}
