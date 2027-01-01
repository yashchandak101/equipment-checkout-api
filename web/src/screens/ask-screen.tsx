"use client";

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, rowsOf, type Schemas } from "@/api/queries";
import { Composer } from "@/components/assistant/composer";
import { isUnfinished, type Turn, TurnView } from "@/components/assistant/turn";
import { useHere, useNow } from "@/components/shell/context";
import { Button } from "@/components/ui/button";
import { sayProblem } from "@/components/ui/messages";
import { More, PageHeader } from "@/components/ui/page";
import { agoText } from "@/lib/time";

export function AskScreen({ conversation }: { conversation?: string }) {
  const [id, setId] = useState(conversation);
  const cache = useQueryClient();
  const { data } = useQuery({
    ...queries.conversation(id ?? ""),
    enabled: id !== undefined,
    // A worker writes the answer, and this is how it gets here.
    refetchInterval: ({ state }) => (state.data?.turns.some(isUnfinished) ? 500 : false),
  });
  const turns = data?.turns ?? [];
  const unfinished = turns.find(isUnfinished);

  /** Shows a turn before the next look at the API does. */
  function show(turn: Turn) {
    const { queryKey } = queries.conversation(turn.conversation);
    cache.setQueryData(queryKey, (before) => ({
      id: turn.conversation,
      title: before?.title ?? turn.question,
      last_at: turn.created_at,
      turns: [...(before?.turns ?? []).filter((other) => other.id !== turn.id), turn],
    }));
  }

  const ask = useMutation({
    mutationFn: (question: string) =>
      unwrap(
        api.POST("/api/v1/assistant/questions/", {
          body: { question, ...(id ? { conversation: id } : {}) },
        }),
      ),
    onSuccess: (turn) => {
      show(turn);
      if (!id) {
        setId(turn.conversation);
        // The address is enough to come back to it. The page stays the same.
        window.history.replaceState(null, "", `/ask/${turn.conversation}`);
        void cache.invalidateQueries({ queryKey: queries.conversations().queryKey });
      }
    },
    onError: sayProblem,
  });
  const stop = useMutation({
    mutationFn: (turn: Turn) =>
      unwrap(api.POST("/api/v1/assistant/turns/{id}/stop/", { params: { path: { id: turn.id } } })),
    onSuccess: show,
    onError: sayProblem,
  });

  useStayAtTheEnd(turns);
  const composer = (
    <div className="max-w-2xl">
      <Composer
        onAsk={ask.mutate}
        isBusy={ask.isPending}
        onStop={unfinished && (() => stop.mutate(unfinished))}
      />
      <About />
    </div>
  );
  return (
    // The field sits at the very bottom, so this takes back the room below other pages.
    <div className="-mb-14 flex min-h-[calc(100dvh-17rem)] flex-col lg:-mb-16 lg:min-h-[calc(100dvh-5rem)]">
      <PageHeader
        title="Ask"
        lead="What you have, what's free, and how it works."
        actions={
          turns.length > 0 && (
            <Button
              onClick={() => {
                setId(undefined);
                window.history.replaceState(null, "", "/ask");
              }}
            >
              New conversation
            </Button>
          )
        }
      />
      {id ? (
        <>
          <div className="flex flex-col gap-10 pb-8">
            {turns.map((turn) => (
              <TurnView key={turn.id} turn={turn} onAskAgain={() => ask.mutate(turn.question)} />
            ))}
          </div>
          <div className="sticky bottom-14 mt-auto border-t border-rule bg-bench py-3 lg:bottom-0">
            {composer}
          </div>
        </>
      ) : (
        <>
          {composer}
          <Beginning onAsk={ask.mutate} isBusy={ask.isPending} />
        </>
      )}
    </div>
  );
}

/** Follows the answer while it's growing, unless someone is reading further up. */
function useStayAtTheEnd(turns: Turn[]) {
  const isReading = useRef(false);
  useEffect(() => {
    const look = () => {
      const { scrollHeight } = document.documentElement;
      isReading.current = scrollHeight - window.innerHeight - window.scrollY > 200;
    };
    window.addEventListener("scroll", look, { passive: true });
    return () => window.removeEventListener("scroll", look);
  }, []);
  const size = turns.reduce((sum, turn) => sum + turn.answer.length + turn.steps.length, 0);
  // biome-ignore lint/correctness/useExhaustiveDependencies: it's for when there's more to read.
  useEffect(() => {
    if (!isReading.current && turns.length > 0) {
      window.scrollTo({ top: document.documentElement.scrollHeight });
    }
  }, [turns.length, size]);
}

type BeginningProps = { onAsk: (question: string) => void; isBusy: boolean };

function Beginning({ onAsk, isBusy }: BeginningProps) {
  const { can } = useHere();
  const now = useNow();
  const earlier = useInfiniteQuery({ ...queries.conversations(), select: rowsOf });
  const examples = [
    "What do I have right now?",
    can("act_for_others") ? "What's late?" : "Which cameras are free?",
    "Book a drone for Friday",
    "How long does the battery of the drone last?",
  ];
  return (
    <div className="mt-10 pb-8">
      <h2 className="title mb-3 text-lg">For example</h2>
      <ul className="flex flex-wrap gap-2">
        {examples.map((question) => (
          <li key={question}>
            <Button disabled={isBusy} onClick={() => onAsk(question)}>
              {question}
            </Button>
          </li>
        ))}
      </ul>
      {earlier.data && earlier.data.length > 0 && (
        <section className="mt-12 max-w-2xl">
          <h2 className="title mb-3 text-lg">Earlier</h2>
          <ul>
            {earlier.data.map((row) => (
              <Earlier key={row.id} row={row} now={now} />
            ))}
          </ul>
          <More list={earlier} />
          <p className="border-t border-rule pt-3 text-xs text-soft">
            Only you can see these. They're erased after 30 days.
          </p>
        </section>
      )}
    </div>
  );
}

function Earlier({ row, now }: { row: Schemas["Conversation"]; now: number }) {
  return (
    <li className="flex items-baseline justify-between gap-4 border-t border-rule py-2.5">
      <Link href={`/ask/${row.id}`} className="min-w-0 truncate underline-offset-3 hover:underline">
        {row.title}
      </Link>
      <span className="shrink-0 text-xs text-soft">{agoText(row.last_at, now)}</span>
    </li>
  );
}

function About() {
  const { data } = useQuery(queries.assistant());
  return (
    <p className="mt-2 text-xs text-soft">
      {data?.is_practice
        ? "This is a practice model. It only knows a few kinds of questions."
        : "It can be wrong. Nothing changes before you press a button."}
    </p>
  );
}
