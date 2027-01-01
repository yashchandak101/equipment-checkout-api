import type { Schemas } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { cx } from "@/lib/cx";
import { AnswerText } from "./answer-text";
import { ProposalCard } from "./proposal";

export type Turn = Schemas["Turn"];

export const isUnfinished = ({ status }: Turn) => status === "WAITING" || status === "WORKING";

type Props = { turn: Turn; onAskAgain: () => void };

export function TurnView({ turn, onAskAgain }: Props) {
  const isWorking = isUnfinished(turn);
  return (
    <article className="flex flex-col items-start gap-4" aria-busy={isWorking}>
      <h2 className="max-w-prose rounded-tag bg-tape px-3 py-1.5 text-base font-semibold whitespace-pre-line">
        {turn.question}
      </h2>
      {(turn.steps.length > 0 || isWorking) && <Steps turn={turn} isWorking={isWorking} />}
      {turn.answer && <AnswerText answer={turn.answer} links={turn.links} sources={turn.sources} />}
      {turn.proposals.map((proposal) => (
        <ProposalCard key={proposal.id} proposal={proposal} />
      ))}
      {turn.sources.length > 0 && <Sources sources={turn.sources} />}
      {turn.status === "STOPPED" && <p className="text-soft">You stopped this answer.</p>}
      {turn.status === "FAILED" && (
        <div className="flex flex-wrap items-center gap-3">
          <p className="font-semibold text-late-ink">The assistant can't answer right now.</p>
          <Button size="small" onClick={onAskAgain}>
            Ask again
          </Button>
        </div>
      )}
    </article>
  );
}

/** What it did to find out. So people can see that it looked, and where. */
function Steps({ turn, isWorking }: { turn: Turn; isWorking: boolean }) {
  return (
    <ul className="flex flex-col gap-0.5 text-xs text-soft">
      {turn.steps.map((step, place) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: steps are only ever added at the end.
        <li key={place}>{step.says}</li>
      ))}
      {isWorking && !turn.answer && (
        <li className="animate-pulse">
          {turn.steps.length > 0 ? "Thinking about it" : "Thinking"}
        </li>
      )}
    </ul>
  );
}

function Sources({ sources }: { sources: Turn["sources"] }) {
  return (
    <ul className="flex flex-col gap-1 border-t border-rule pt-3 text-xs" aria-label="Sources">
      {sources.map(({ number, title, heading, page, url }) => (
        <li key={number} className="flex gap-2">
          <span className="rounded-tag bg-enamel px-1 font-semibold">{number}</span>
          <a
            href={url}
            target="_blank"
            rel="noreferrer"
            className={cx("underline-offset-3 hover:underline")}
          >
            {[title, heading, page && `page ${page}`].filter(Boolean).join(", ")}
          </a>
        </li>
      ))}
    </ul>
  );
}
