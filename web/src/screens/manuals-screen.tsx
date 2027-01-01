"use client";

import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { AddManualDialog, EditManualDialog } from "@/components/manuals/manual-dialogs";
import { useHere } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/field";
import { Magnifier } from "@/components/ui/icons";
import { More, Nothing, PageHeader, Waiting } from "@/components/ui/page";
import { countText } from "@/lib/count";
import { highlight } from "@/lib/highlight";
import { sizeText } from "@/lib/manuals";

type Manual = Schemas["Document"];

export function ManualsScreen({ question }: { question: string }) {
  const { can } = useHere();
  const [typed, setTyped] = useState(question);
  const [asked, setAsked] = useState(question);
  const [isAdding, setIsAdding] = useState(false);
  const [editing, setEditing] = useState<Manual | null>(null);
  const list = useInfiniteQuery({
    ...queries.documents(),
    select: rowsOf,
    // A worker reads new ones, and nobody should have to press reload for that.
    refetchInterval: ({ state }) =>
      state.data?.pages.some((page) => page.results.some(isWaiting)) ? 2000 : false,
  });

  useNewText(list.data?.filter(isWaiting).length ?? 0);

  function ask(event: FormEvent) {
    event.preventDefault();
    const wanted = typed.trim();
    setAsked(wanted);
    // So that "back" and a link to this page bring the same answer.
    window.history.replaceState(null, "", wanted ? `?q=${encodeURIComponent(wanted)}` : "?");
  }

  return (
    <>
      <PageHeader
        title="Manuals"
        lead="How things work, and the rules of the house."
        actions={
          can("manage_assets") && (
            <Button look="main" onClick={() => setIsAdding(true)}>
              Add a manual
            </Button>
          )
        }
      />
      <search>
        <form onSubmit={ask} className="mb-10 flex max-w-2xl gap-2">
          <div className="relative grow">
            <span className="pointer-events-none absolute inset-y-0 left-3 grid place-items-center text-soft">
              <Magnifier />
            </span>
            <Input
              type="search"
              aria-label="What do you want to know?"
              placeholder="How long does a battery last?"
              className="pl-10"
              maxLength={300}
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
            />
          </div>
          <Button type="submit">Find</Button>
        </form>
      </search>
      {asked && <Answers question={asked} />}
      <section>
        <h2 className="title mb-3 text-xl">All manuals</h2>
        <Waiting list={list} />
        {list.data?.length === 0 && (
          <Nothing
            action={
              can("manage_assets") && (
                <Button look="main" onClick={() => setIsAdding(true)}>
                  Add a manual
                </Button>
              )
            }
          >
            There are none yet. Add what people keep asking you about, such as how to charge the
            batteries.
          </Nothing>
        )}
        <ul>
          {list.data?.map((manual) => (
            <li
              key={manual.id}
              className="flex items-center justify-between gap-4 border-t border-rule py-3"
            >
              <span className="min-w-0">
                <ManualLink href={manual.url}>{manual.title}</ManualLink>
                <span className="block text-soft">{detailsOf(manual)}</span>
                {manual.problem && (
                  <span className="block font-semibold text-late-ink">{manual.problem}</span>
                )}
              </span>
              {can("manage_assets") && (
                <Button
                  size="small"
                  aria-label={`Edit ${manual.title}`}
                  onClick={() => setEditing(manual)}
                >
                  Edit
                </Button>
              )}
            </li>
          ))}
        </ul>
        <More list={list} />
      </section>
      <AddManualDialog open={isAdding} onClose={() => setIsAdding(false)} />
      <EditManualDialog manual={editing} onClose={() => setEditing(null)} />
    </>
  );
}

/** Once another manual has been read, it may have a better answer. */
function useNewText(waiting: number) {
  const cache = useQueryClient();
  const before = useRef(waiting);
  useEffect(() => {
    if (waiting < before.current) {
      void cache.invalidateQueries({ queryKey: ["documents", "search"] });
    }
    before.current = waiting;
  }, [waiting, cache]);
}

const isWaiting = ({ status }: Manual) => status === "WAITING";

const KINDS: Record<Manual["kind"], string> = { PDF: "PDF", WORD: "Word", TEXT: "Text" };

function detailsOf(manual: Manual): string {
  if (isWaiting(manual)) {
    return "Being read";
  }
  const pages = manual.pages === null ? [] : [countText(manual.pages, "page")];
  return [KINDS[manual.kind], ...pages, sizeText(manual.size)].join(", ");
}

/** The file opens next to the app. The address is null until it's there. */
function ManualLink({ href, children }: { href: string | null; children: ReactNode }) {
  return href ? (
    <a
      href={href}
      target="_blank"
      rel="noreferrer"
      className="font-semibold underline-offset-3 hover:underline"
    >
      {children}
    </a>
  ) : (
    <span className="font-semibold">{children}</span>
  );
}

function Answers({ question }: { question: string }) {
  const answer = useQuery(queries.passages(question));
  return (
    <section className="mb-12" aria-live="polite">
      <h2 className="title mb-3 text-xl">Found in your manuals</h2>
      <Waiting list={answer} />
      {answer.data?.passages.length === 0 && (
        <Nothing>None of them says anything about that. Try it with other words.</Nothing>
      )}
      {answer.data?.passages.map((passage) => (
        <article key={passage.id} className="border-t border-rule py-5">
          <h3>
            <ManualLink href={passage.url}>{passage.title}</ManualLink>
            <span className="text-soft">
              {passage.heading && `, ${passage.heading}`}
              {passage.page && `, page ${passage.page}`}
            </span>
          </h3>
          <p className="mt-1.5 max-w-prose text-base whitespace-pre-line">
            <Marked text={passage.text} question={question} />
          </p>
        </article>
      ))}
    </section>
  );
}

function Marked({ text, question }: { text: string; question: string }) {
  let place = 0;
  return highlight(text, question).map((piece) => {
    const key = place;
    place += piece.text.length;
    return piece.isHit ? (
      <mark key={key} className="bg-tape/55 text-ink">
        {piece.text}
      </mark>
    ) : (
      <span key={key}>{piece.text}</span>
    );
  });
}
