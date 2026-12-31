"use client";

import { type ReactNode, useState } from "react";
import { Button } from "./button";
import { DialogButtons } from "./dialog";
import { Input } from "./field";

type Props = { what: string; secret: string; onClose: () => void; children?: ReactNode };

/** A key that nobody can look up later, because only a hash of it is saved. */
export function ShownOnce({ what, secret, onClose, children }: Props) {
  const [isCopied, setIsCopied] = useState(false);
  return (
    <div className="flex flex-col gap-4">
      <p>Copy the {what} now. It isn't shown again.</p>
      <Input
        readOnly
        aria-label={`The ${what}`}
        value={secret}
        onFocus={(event) => event.target.select()}
        className="figures"
      />
      {children}
      <DialogButtons>
        <Button
          onClick={async () => {
            await navigator.clipboard.writeText(secret);
            setIsCopied(true);
          }}
        >
          {isCopied ? "Copied" : "Copy"}
        </Button>
        <Button look="main" onClick={onClose}>
          Done
        </Button>
      </DialogButtons>
    </div>
  );
}
