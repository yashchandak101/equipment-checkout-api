"use client";

import { useMutation } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { IdForm, idText } from "@/components/counter/id-form";
import { Button } from "@/components/ui/button";
import { Dialog, DialogButtons } from "@/components/ui/dialog";
import { Checkbox, Field, FormError, Input } from "@/components/ui/field";
import { QrCode } from "@/components/ui/qr-code";
import { rupees } from "@/lib/money";
import { AgreementText } from "./agreement-text";
import { forApi, isComplete, type Signature, SignatureFields } from "./signature";

type Rental = Schemas["RentalDetail"];
type Props = { rental: Rental; open: boolean; onClose: () => void };
type Step = "items" | "id" | "sign";

const TITLES: Record<Step, (rental: Rental) => string> = {
  items: ({ customer_name }) => `Hand over to ${customer_name}`,
  id: ({ customer_name }) => `Is it really ${customer_name}?`,
  sign: ({ customer_name }) => `${customer_name} signs here`,
};
const ABOUT: Record<Step, string> = {
  items:
    "Type or scan the tags of the items that they really take. Any item of the same kind will do.",
  id: "Look at their ID. Is the photo really them, and is the name the same?",
  sign: "Let them read it first. Then they sign with a finger or the mouse.",
};

export function HandOverDialog({ rental, open, onClose }: Props) {
  const [step, setStep] = useState<Step>("items");
  const close = () => {
    onClose();
    setStep("items");
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(isOpen) => !isOpen && close()}
      title={TITLES[step](rental)}
      description={ABOUT[step]}
    >
      <Steps rental={rental} step={step} setStep={setStep} onClose={close} />
    </Dialog>
  );
}

/** One item on its way out, with what belongs to it and what of that stays here. */
type Place = { name: string; tag: string; parts: string[]; kept: string[] };

/** One place for each item, filled in with the ones that were scanned or booked. */
function placesFor(rental: Rental, scanned: string[]): Place[] {
  return rental.lines.flatMap((line) => {
    const booked = rental.booked_items
      .filter(({ product }) => product === line.product)
      .map(({ asset_tag }) => asset_tag);
    const inHand = scanned
      .filter((one) => one.startsWith(`${line.product}:`))
      .map((one) => one.slice(line.product.length + 1));
    const tags = [...new Set([...inHand, ...booked])];
    return Array.from({ length: line.quantity }, (_, index) => ({
      name: line.quantity > 1 ? `${line.name}, ${index + 1} of ${line.quantity}` : line.name,
      tag: tags[index] ?? "",
      parts: line.parts,
      kept: [],
    }));
  });
}

const tagOf = ({ tag }: Place) => tag.trim().toUpperCase();

type Taken = Required<Schemas["TakenInputRequest"]>;

function takenIn(places: Place[]): Taken {
  const kept = places.filter((place) => place.kept.length > 0);
  return {
    asset_tags: places.map(tagOf),
    without: Object.fromEntries(kept.map((place) => [tagOf(place), place.kept])),
  };
}

type StepsProps = {
  rental: Rental;
  step: Step;
  setStep: (step: Step) => void;
  onClose: () => void;
};

function Steps({ rental, step, setStep, onClose }: StepsProps) {
  const scanned = useSearchParams().getAll("scanned");
  const [places, setPlaces] = useState(() => placesFor(rental, scanned));
  const [paysLater, setPaysLater] = useState(false);
  const path = { reference: rental.reference };
  const taken = takenIn(places);
  // This also finds out early if one of the items isn't here.
  const text = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/rentals/{reference}/agreement/", { params: { path }, body: taken })),
  });
  const handOver = useChange({
    run: (signature: Schemas["SignatureInputRequest"] | null) =>
      unwrap(
        api.POST("/api/v1/rentals/{reference}/hand-over/", {
          params: { path },
          body: { ...taken, pays_later: paysLater, signature },
        }),
      ),
    success: ({ customer_name }) => `${customer_name} has everything now.`,
    onDone: onClose,
    onError: (error) => {
      // They signed for another item, or the shop turned something on a minute ago.
      const code = error instanceof ApiError ? error.code : "";
      if (code === "signature_needed" || code === "agreement_changed") {
        text.mutate(undefined, { onSuccess: () => setStep("sign") });
      } else if (code === "id_needed") {
        setStep("id");
      }
    },
  });
  const isBusy = handOver.isPending || text.isPending;
  const needsMore = handOver.error instanceof ApiError && /_needed$/.test(handOver.error.code);
  const error = text.error ?? (needsMore ? null : handOver.error);
  const problem = error ? messageOf(error) : null;

  const afterId = () => (rental.needs_signature ? setStep("sign") : handOver.mutate(null));
  const afterItems = () => (rental.needs_id ? setStep("id") : afterId());

  if (step === "id") {
    return (
      <IdForm
        customer={rental.customer}
        submit="It's them"
        cancel="Back"
        onCancel={() => setStep("items")}
        onDone={afterId}
      />
    );
  }
  if (step === "sign" && text.data) {
    return (
      <SignStep
        rental={rental}
        taken={taken}
        draft={text.data}
        isBusy={isBusy}
        problem={problem}
        onBack={() => setStep("items")}
        onDone={handOver.mutate}
      />
    );
  }
  return (
    <ItemsStep
      rental={rental}
      places={places}
      onChange={setPlaces}
      paysLater={paysLater}
      onPaysLater={setPaysLater}
      isBusy={isBusy}
      problem={problem}
      onClose={onClose}
      onDone={() =>
        rental.needs_signature ? text.mutate(undefined, { onSuccess: afterItems }) : afterItems()
      }
    />
  );
}

type ItemsProps = {
  rental: Rental;
  places: Place[];
  onChange: (places: Place[]) => void;
  paysLater: boolean;
  onPaysLater: (paysLater: boolean) => void;
  isBusy: boolean;
  problem: string | null;
  onClose: () => void;
  onDone: () => void;
};

function ItemsStep(props: ItemsProps) {
  const { rental, places, onChange, paysLater, onPaysLater, isBusy, problem, onClose } = props;
  const isOpen = rental.owed > 0;
  const { id_check: seen } = rental.customer;
  const change = (index: number, next: Partial<Place>) =>
    onChange(places.map((place, other) => (other === index ? { ...place, ...next } : place)));
  const submit = (event: FormEvent) => {
    event.preventDefault();
    props.onDone();
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      {places.map((place, index) => (
        <div key={place.name} className="flex flex-col gap-2.5">
          <Field label={place.name}>
            {(control) => (
              <Input
                {...control}
                required
                autoComplete="off"
                value={place.tag}
                onChange={(event) => change(index, { tag: event.target.value })}
                className="tag-text uppercase"
              />
            )}
          </Field>
          {place.parts.length > 0 && (
            <fieldset className="flex flex-wrap gap-x-5 gap-y-1.5">
              <legend className="sr-only">What goes along with {place.name}</legend>
              {place.parts.map((part) => (
                <Checkbox
                  key={part}
                  label={part}
                  checked={!place.kept.includes(part)}
                  onChange={(event) =>
                    change(index, {
                      kept: event.target.checked
                        ? place.kept.filter((other) => other !== part)
                        : [...place.kept, part],
                    })
                  }
                />
              ))}
            </fieldset>
          )}
        </div>
      ))}
      {seen && (
        <p className="text-soft">
          {seen.seen_by} has seen their {idText(seen)}. Is it the same person?
        </p>
      )}
      {isOpen && (
        <div className="rounded-md bg-bench p-4">
          <p className="mb-2 font-semibold">{rupees(rental.owed)} is still open.</p>
          <Checkbox
            checked={paysLater}
            onChange={(event) => onPaysLater(event.target.checked)}
            label="They pay that later"
          />
        </div>
      )}
      <FormError>{problem}</FormError>
      <DialogButtons>
        <Button onClick={onClose}>Not now</Button>
        <Button type="submit" look="main" busy={isBusy} disabled={isOpen && !paysLater}>
          {rental.needs_id || rental.needs_signature ? "Next" : "They have it"}
        </Button>
      </DialogButtons>
    </form>
  );
}

type SignProps = {
  rental: Rental;
  taken: Taken;
  draft: Schemas["AgreementDraft"];
  isBusy: boolean;
  problem: string | null;
  onBack: () => void;
  onDone: (signature: Schemas["SignatureInputRequest"] | null) => void;
};

function SignStep({ rental, taken, draft, isBusy, problem, onBack, onDone }: SignProps) {
  const [signature, setSignature] = useState<Signature>({
    name: rental.customer_name,
    strokes: [],
    isTyped: false,
  });
  const isAsBooked = asBooked(rental, taken);
  // They may have done it on their own phone in the meantime.
  const isSigned = draft.is_signed || (isAsBooked && !rental.needs_signature);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    onDone(isSigned ? null : forApi(signature, draft.fingerprint));
  };
  return (
    <form onSubmit={submit} className="flex flex-col gap-5">
      <section
        aria-label="The agreement"
        // biome-ignore lint/a11y/noNoninteractiveTabindex: people without a mouse scroll it too.
        tabIndex={0}
        className="max-h-72 overflow-y-auto rounded-md bg-bench p-4"
      >
        <AgreementText content={draft.content} />
      </section>
      {isSigned ? (
        <p role="status" className="rounded-md bg-enamel p-4 font-semibold">
          {rental.customer_name} has signed for these items.
        </p>
      ) : (
        <>
          <SignatureFields value={signature} onChange={setSignature} />
          {isAsBooked && <OnTheirOwnPhone rental={rental} />}
        </>
      )}
      <FormError>{problem}</FormError>
      <DialogButtons>
        <Button onClick={onBack}>Back</Button>
        <Button
          type="submit"
          look="main"
          busy={isBusy}
          disabled={!(isSigned || isComplete(signature))}
        >
          {isSigned ? "They have it" : "Signed, they have it"}
        </Button>
      </DialogButtons>
    </form>
  );
}

/** Their own page only knows about what's booked. With anything else, they have to sign here. */
function asBooked(rental: Rental, taken: Taken): boolean {
  const booked = rental.booked_items.map(({ asset_tag }) => asset_tag).sort();
  const isSame = booked.join() === [...taken.asset_tags].sort().join();
  return isSame && Object.keys(taken.without).length === 0;
}

function OnTheirOwnPhone({ rental }: { rental: Rental }) {
  const address = `${window.location.origin}/rental/${rental.link_token}/agreement`;
  return (
    <details>
      <summary className="cursor-pointer font-semibold">Sign on their own phone instead</summary>
      <div className="mt-3 flex items-center gap-4">
        <QrCode text={address} label="The agreement, for their phone" className="size-32" />
        <p className="text-soft">
          They scan this with their camera, read it and sign. This page notices it by itself.
        </p>
      </div>
    </details>
  );
}
