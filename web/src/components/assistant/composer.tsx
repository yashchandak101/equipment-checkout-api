"use client";

import { type FormEvent, type KeyboardEvent, useState } from "react";
import { Button } from "@/components/ui/button";
import { useEarlyChanges } from "@/components/ui/early";
import { controlClass } from "@/components/ui/field";
import { cx } from "@/lib/cx";

type Props = {
  onAsk: (question: string) => void;
  /** Only while an answer is being written. */
  onStop: (() => void) | undefined;
  isBusy: boolean;
};

export function Composer({ onAsk, onStop, isBusy }: Props) {
  const [question, setQuestion] = useState("");
  const canAsk = question.trim() !== "" && !onStop && !isBusy;
  const field = useEarlyChanges<HTMLTextAreaElement>();

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (canAsk) {
      onAsk(question.trim());
      setQuestion("");
    }
  }

  function onKeyDown(event: KeyboardEvent) {
    // While someone writes Japanese, for example, Enter chooses a word.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  }

  return (
    <form onSubmit={submit} className="flex items-end gap-2">
      {/* The hidden copy of the text makes the field as tall as it has to be. */}
      <div className="grid max-h-48 grow overflow-y-auto rounded-md">
        <span
          aria-hidden="true"
          className={cx(
            controlClass,
            "invisible col-start-1 row-start-1 py-2.5 whitespace-pre-wrap",
          )}
        >
          {question}{" "}
        </span>
        <textarea
          ref={field}
          aria-label="Your question"
          placeholder="Ask about your equipment"
          rows={1}
          maxLength={2000}
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
          onKeyDown={onKeyDown}
          className={cx(controlClass, "col-start-1 row-start-1 resize-none overflow-hidden py-2.5")}
        />
      </div>
      {onStop ? (
        <Button onClick={onStop} className="min-h-11">
          Stop
        </Button>
      ) : (
        <Button type="submit" look="main" disabled={!canAsk} className="min-h-11">
          Ask
        </Button>
      )}
    </form>
  );
}
