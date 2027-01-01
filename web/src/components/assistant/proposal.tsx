"use client";

import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { useChange } from "@/components/actions/use-change";
import { Button } from "@/components/ui/button";
import { Check } from "@/components/ui/icons";
import { sayProblem } from "@/components/ui/messages";

type Proposal = Schemas["Proposal"];

/** A change that the assistant has prepared. It hangs there until someone decides. */
export function ProposalCard({ proposal }: { proposal: Proposal }) {
  const params = { path: { id: proposal.id } };
  const accept = useChange({
    run: () => unwrap(api.POST("/api/v1/assistant/proposals/{id}/accept/", { params })),
    onError: sayProblem,
  });
  const refuse = useChange({
    run: () => unwrap(api.POST("/api/v1/assistant/proposals/{id}/refuse/", { params })),
    onError: sayProblem,
  });
  const isBusy = accept.isPending || refuse.isPending;
  return (
    <div className="relative max-w-prose rounded-md bg-paper py-4 pr-4 pl-11 ring-1 ring-[#9fb2ac] ring-inset">
      {/* The hole that a label hangs by. */}
      <span
        aria-hidden="true"
        className="absolute top-5 left-4 size-3.5 rounded-full bg-bench ring-1 ring-[#9fb2ac] ring-inset"
      />
      <Outcome proposal={proposal} />
      {proposal.status === "OPEN" && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button look="main" busy={isBusy} onClick={() => accept.mutate(undefined)}>
            Do it
          </Button>
          <Button disabled={isBusy} onClick={() => refuse.mutate(undefined)}>
            No, thanks
          </Button>
        </div>
      )}
    </div>
  );
}

function Outcome({ proposal: { status, summary, result } }: { proposal: Proposal }) {
  switch (status) {
    case "OPEN":
      return (
        <>
          <p className="font-semibold">{summary}</p>
          {/* Small models like to say "I've booked it". This sentence doesn't come from a model. */}
          <p className="mt-0.5 text-soft">Nothing has changed yet.</p>
        </>
      );
    case "DONE":
      return (
        <p className="flex gap-2 font-semibold">
          <span className="mt-0.5 text-wall">
            <Check />
          </span>
          {result}
        </p>
      );
    case "REFUSED":
      return (
        <p className="text-soft">
          <s>{summary}</s>
        </p>
      );
    case "FAILED":
      return (
        <>
          <p className="text-soft">{summary}</p>
          <p className="mt-1 font-semibold text-late-ink">{result}</p>
        </>
      );
  }
}
