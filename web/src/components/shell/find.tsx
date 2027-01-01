"use client";

import { Autocomplete } from "@base-ui/react/autocomplete";
import { Dialog } from "@base-ui/react/dialog";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useDeferredValue, useEffect, useState, useSyncExternalStore } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { Cross, Magnifier } from "@/components/ui/icons";
import { sayProblem } from "@/components/ui/messages";
import { useHere } from "./context";
import { usePlaces } from "./places";

type Hit = Schemas["Hit"];
/** Something to go to: what the API found, or one of the pages. */
type Goal = Pick<Hit, "code" | "title" | "details"> & { href: string; kind: string };

const KINDS: Record<Hit["kind"], { name: string; hrefOf: (hit: Hit) => string }> = {
  item: { name: "Item", hrefOf: ({ key }) => `/equipment/${key}` },
  rental: { name: "Rental", hrefOf: ({ key }) => `/rentals/${key}` },
  person: { name: "Person", hrefOf: ({ code }) => `/people?q=${encodeURIComponent(code)}` },
  product: { name: "Product", hrefOf: () => "/shop" },
};

/** Opens with Ctrl+K, or ⌘K on a Mac, from anywhere. */
export function Find({ short }: { short?: boolean }) {
  const [isOpen, setIsOpen] = useState(false);
  const isMac = useSyncExternalStore(
    () => () => {},
    () => /mac/i.test(navigator.platform),
    () => false,
  );
  useEffect(() => {
    // The page has two of these, for wide and for narrow screens. Only one may answer.
    if (short) {
      return;
    }
    const open = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setIsOpen((before) => !before);
      }
    };
    window.addEventListener("keydown", open);
    return () => window.removeEventListener("keydown", open);
  }, [short]);
  return (
    <Dialog.Root open={isOpen} onOpenChange={setIsOpen}>
      {short ? (
        <Dialog.Trigger
          aria-label="Find anything"
          className="grid size-9 shrink-0 cursor-pointer place-items-center rounded-md text-soft hover:bg-bench"
        >
          <Magnifier />
        </Dialog.Trigger>
      ) : (
        <Dialog.Trigger
          aria-keyshortcuts="Control+K Meta+K"
          className="flex h-10 w-full cursor-pointer items-center gap-2 rounded-md bg-bench px-3 text-soft hover:text-ink"
        >
          <Magnifier />
          Find anything
          <kbd className="ml-auto font-[inherit] text-xs">{isMac ? "⌘ K" : "Ctrl K"}</kbd>
        </Dialog.Trigger>
      )}
      <Dialog.Portal>
        <Dialog.Backdrop className="fixed inset-0 z-40 bg-[#0b2623]/60" />
        <Dialog.Popup className="fixed inset-x-0 top-0 z-50 flex max-h-[85dvh] flex-col overflow-hidden bg-paper outline-none sm:inset-x-auto sm:top-[12vh] sm:left-1/2 sm:max-h-[70vh] sm:w-[min(36rem,calc(100vw-2rem))] sm:-translate-x-1/2 sm:rounded-lg">
          <Dialog.Title className="sr-only">Find anything</Dialog.Title>
          <FindBox onDone={() => setIsOpen(false)} />
        </Dialog.Popup>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function FindBox({ onDone }: { onDone: () => void }) {
  const router = useRouter();
  const places = usePlaces();
  const { me } = useHere();
  const [text, setText] = useState("");
  const words = useDeferredValue(text.trim());
  const found = useQuery({
    ...queries.search(words),
    enabled: words.length > 0,
    placeholderData: keepPreviousData,
  });

  const pages: Goal[] = places
    .filter(({ name }) => words && name.toLowerCase().startsWith(words.toLowerCase()))
    .map(({ name, href }) => ({ code: "", title: name, details: "", kind: "Page", href }));
  const hits: Goal[] = (words ? (found.data?.hits ?? []) : []).map((hit) => ({
    ...hit,
    kind: KINDS[hit.kind].name,
    href: KINDS[hit.kind].hrefOf(hit),
  }));
  // Someone who writes a question wants an answer, and not something with that name.
  const isQuestion = words.split(/\s+/).length > 2;
  const answer: Goal = {
    code: "",
    title: me.company.uses_assistant ? `Ask "${words}"` : `Look for "${words}" in the manuals`,
    details: "",
    kind: me.company.uses_assistant ? "Assistant" : "Manuals",
    href: me.company.uses_assistant ? "/ask" : `/manuals?q=${encodeURIComponent(words)}`,
  };
  const isGuess = !isQuestion && pages.length === 0 && found.data?.is_guess;
  const things = isQuestion && found.data?.is_guess ? pages : [...pages, ...hits];
  const goals = isQuestion ? [...things, answer] : things;
  const ask = useMutation({
    mutationFn: (question: string) =>
      unwrap(api.POST("/api/v1/assistant/questions/", { body: { question } })),
    onSuccess: ({ conversation }) => {
      onDone();
      router.push(`/ask/${conversation}`);
    },
    onError: sayProblem,
  });
  const go = ({ href, kind }: Goal) => {
    if (kind === "Assistant") {
      ask.mutate(words);
      return;
    }
    onDone();
    router.push(href);
  };

  return (
    <Autocomplete.Root
      inline
      open
      items={goals}
      filter={null}
      value={text}
      onValueChange={setText}
      itemToStringValue={(goal) => (goal as Goal).title}
      autoHighlight="always"
      keepHighlight
    >
      <div className="flex items-center gap-3 border-b border-rule pr-2 pl-5">
        <Magnifier />
        <Autocomplete.Input
          aria-label="What are you looking for?"
          placeholder={
            places.some(({ href }) => href === "/rentals")
              ? "Item, person, customer or number"
              : "Name or tag of an item"
          }
          maxLength={80}
          className="h-14 min-w-0 grow bg-transparent text-base outline-none placeholder:text-soft"
        />
        <Dialog.Close
          aria-label="Close"
          className="grid size-9 shrink-0 cursor-pointer place-items-center rounded-md hover:bg-bench"
        >
          <Cross />
        </Dialog.Close>
      </div>
      <Autocomplete.Status className="px-5 text-soft">
        <Answer words={words} found={found} count={goals.length} isGuess={isGuess} />
      </Autocomplete.Status>
      <Autocomplete.List className="overflow-y-auto overscroll-contain py-2 data-empty:hidden">
        {(goal: Goal) => (
          <Autocomplete.Item
            key={goal.href}
            value={goal}
            onClick={() => go(goal)}
            className="flex cursor-pointer items-baseline gap-3 px-5 py-2.5 outline-none select-none data-highlighted:bg-bench"
          >
            <span className="min-w-0 grow truncate">
              {goal.code && <span className="tag-text mr-2">{goal.code}</span>}
              <span className="font-semibold">{goal.title}</span>
              {goal.details && <span className="ml-2 text-soft">{goal.details}</span>}
            </span>
            <span className="text-xs text-soft">{goal.kind}</span>
          </Autocomplete.Item>
        )}
      </Autocomplete.List>
    </Autocomplete.Root>
  );
}

type AnswerProps = {
  words: string;
  found: { isError: boolean; isFetching: boolean };
  count: number;
  isGuess: boolean | undefined;
};

/** Said out loud by screen readers too. */
function Answer({ words, found, count, isGuess }: AnswerProps) {
  if (!words) {
    return null;
  }
  if (found.isError) {
    return <p className="py-4">The search failed. Try again in a moment.</p>;
  }
  if (count === 0) {
    return found.isFetching ? null : <p className="py-4">Nothing matches "{words}".</p>;
  }
  return isGuess ? (
    <p className="pt-4">Nothing is called "{words}". Did you mean one of these?</p>
  ) : null;
}
