"use client";

import { useQuery } from "@tanstack/react-query";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { useHere, useNow } from "@/components/shell/context";
import { Button, buttonClass } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Field, FormError, TextArea } from "@/components/ui/field";
import { Chevron } from "@/components/ui/icons";
import { Menu, MenuHeading, MenuItem } from "@/components/ui/menu";
import { sayProblem } from "@/components/ui/messages";
import { dateTime } from "@/lib/time";

type Rental = Schemas["RentalDetail"];
type NewContact = Schemas["ContactInputRequest"];

const save = (reference: string, body: NewContact) =>
  unwrap(
    api.POST("/api/v1/rentals/{reference}/contacts/", { params: { path: { reference } }, body }),
  );

/** Opens WhatsApp with a text that fits. A person presses send there, or changes it first. */
export function WhatsAppMenu({ rental }: { rental: Rental }) {
  const { isDemo } = useHere();
  const { data: messages = [] } = useQuery(queries.messages(rental.reference));
  const writeDown = useChange({
    run: (body: NewContact) => save(rental.reference, body),
    onError: sayProblem,
  });
  return (
    <Menu
      triggerClassName={buttonClass()}
      trigger={
        <>
          WhatsApp <Chevron />
        </>
      }
    >
      <MenuHeading>
        {isDemo ? "In a demo, you choose who gets it" : `To ${rental.customer_name}`}
      </MenuHeading>
      {messages.map(({ about, whatsapp }) => (
        <MenuItem
          key={about}
          render={<a href={whatsapp} target="_blank" rel="noopener noreferrer" />}
          onClick={() => writeDown.mutate({ way: "WHATSAPP", about, note: "" })}
        >
          {about}
        </MenuItem>
      ))}
    </Menu>
  );
}

const WAYS: Record<Schemas["ContactWay"], string> = {
  EMAIL: "Email",
  WHATSAPP: "WhatsApp",
  CALL: "Phone call",
};

/** Who wrote to them or called, and when. */
export function ContactList({ rental }: { rental: Rental }) {
  const { timeZone } = useHere();
  const now = useNow();
  const [isWriting, setIsWriting] = useState(false);
  return (
    <>
      <ul>
        {rental.contacts.map((contact) => (
          <li key={contact.id} className="border-t border-rule py-3 last:border-b">
            <span className="flex flex-wrap justify-between gap-x-4">
              <span>{contact.note || contact.about}</span>
              <span className="text-soft">
                {WAYS[contact.way]}
                {contact.by && `, ${contact.by}`}{" "}
                <span className="figures">{dateTime(contact.at, timeZone, now)}</span>
              </span>
            </span>
          </li>
        ))}
      </ul>
      {rental.contacts.length === 0 && (
        <p className="text-soft">Nobody has written to them or called them yet.</p>
      )}
      <Button size="small" onClick={() => setIsWriting(true)} className="mt-3">
        Write down a call
      </Button>
      <Dialog
        open={isWriting}
        onOpenChange={setIsWriting}
        title={`You called ${rental.customer_name}`}
        description="Your colleagues see this, so nobody has to ask them twice."
      >
        <CallForm rental={rental} onClose={() => setIsWriting(false)} />
      </Dialog>
    </>
  );
}

function CallForm({ rental, onClose }: { rental: Rental; onClose: () => void }) {
  const [note, setNote] = useState("");
  const call = useChange({
    run: (body: NewContact) => save(rental.reference, body),
    success: () => "Wrote down your call.",
    onDone: onClose,
  });
  function submit(event: FormEvent) {
    event.preventDefault();
    call.mutate({ way: "CALL", about: "Phone call", note: note.trim() });
  }
  return (
    <form onSubmit={submit}>
      <Field label="What did they say?">
        {(control) => (
          <TextArea
            {...control}
            required
            maxLength={500}
            value={note}
            onChange={(event) => setNote(event.target.value)}
            placeholder="Brings it back tomorrow at 10"
          />
        )}
      </Field>
      <FormError>{call.isError && messageOf(call.error)}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Cancel</Button>
        <Button type="submit" look="main" busy={call.isPending}>
          Save
        </Button>
      </DialogButtons>
    </form>
  );
}

/** The phone numbers in a demo are made up, and a stranger may have them. So nobody calls those. */
export function PhoneNumber({ number }: { number: string }) {
  const { isDemo } = useHere();
  return isDemo ? (
    <span>{number}</span>
  ) : (
    <a href={`tel:${number}`} className="underline underline-offset-3">
      {number}
    </a>
  );
}
