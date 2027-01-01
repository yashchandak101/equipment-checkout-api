"use client";

import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";
import { api } from "@/api/browser";
import { ApiError, messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { AgreementText } from "@/components/renting/agreement-text";
import {
  forApi,
  isComplete,
  type Signature,
  SignatureFields,
} from "@/components/renting/signature";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/field";

type Props = { token: string; draft: Schemas["AgreementDraft"] };

/** A customer signs at home, or on their own phone at the counter. */
export function AgreementScreen({ token, draft }: Props) {
  const router = useRouter();
  const { content, fingerprint } = draft;
  const [signature, setSignature] = useState<Signature>({
    name: content.customer.name,
    strokes: [],
    isTyped: false,
  });
  const sign = useMutation({
    mutationFn: (body: Schemas["SignatureInputRequest"]) =>
      unwrap(
        api.POST("/api/v1/rental-links/{token}/agreement/", {
          params: { path: { token } },
          body,
        }),
      ),
    onSuccess: () => router.replace(`/rental/${token}`),
    onError: (error) => {
      if (error instanceof ApiError && error.code === "agreement_changed") {
        router.refresh();
      }
    },
  });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    sign.mutate(forApi(signature, fingerprint));
  };
  return (
    <main className="mx-auto my-8 max-w-3xl px-4 sm:px-8">
      <Link href={`/rental/${token}`} className="text-soft underline-offset-3 hover:underline">
        Your rental
      </Link>
      <h1 className="title mt-3 mb-6 text-3xl">Rental agreement</h1>
      <div className="rounded-lg bg-paper p-5 ring-1 ring-rule sm:p-8">
        <AgreementText content={content} />
      </div>
      <form onSubmit={submit} className="mt-8 flex max-w-xl flex-col gap-5">
        <SignatureFields value={signature} onChange={setSignature} />
        <FormError>{sign.isError && messageOf(sign.error)}</FormError>
        <div>
          <Button
            type="submit"
            look="main"
            busy={sign.isPending || sign.isSuccess}
            disabled={!isComplete(signature)}
          >
            Sign it
          </Button>
        </div>
      </form>
    </main>
  );
}
