"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { api } from "@/api/browser";
import { messageOf, unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";
import { Button } from "@/components/ui/button";
import { FormError } from "@/components/ui/field";
import { rupees } from "@/lib/money";

type Outcome = Schemas["OutcomeEnum"];

/**
 * Stands in for the page of a real bank, which would be on the bank's own server. It looks
 * nothing like one on purpose: nobody should ever type a card number here.
 */
export function PracticeBankScreen({ order }: { order: Schemas["PracticeOrder"] }) {
  const router = useRouter();
  const choose = useMutation({
    mutationFn: (outcome: Outcome) =>
      unwrap(
        api.POST("/api/v1/practice-bank/{order_number}/", {
          params: { path: { order_number: order.order_number } },
          body: { outcome },
        }),
      ),
    onSuccess: ({ payment_number, signature }) => {
      const token = window.location.hash.slice(1);
      const { order_number } = order;
      const proof = new URLSearchParams({ order_number, payment_number, signature });
      router.push(`/rental/${token}${signature && `#${proof}`}`);
    },
  });
  return (
    <main className="mx-auto flex min-h-dvh max-w-lg flex-col justify-center gap-5 px-5 py-10">
      <h1 className="title text-3xl">The practice bank</h1>
      <p className="text-base">
        This isn't a real bank, and no money moves. In a real shop, you'd see the payment page of
        the shop's own provider here.
      </p>
      <p className="border-y border-rule py-4 text-base">
        Someone asks for <strong className="figures text-lg">{rupees(order.amount)}</strong>.
      </p>
      <Button look="main" busy={choose.isPending} onClick={() => choose.mutate("pay")}>
        Pay {rupees(order.amount)}
      </Button>
      <Button disabled={choose.isPending} onClick={() => choose.mutate("pay_silently")}>
        Pay, and lose the messages about it
      </Button>
      <Button disabled={choose.isPending} onClick={() => choose.mutate("decline")}>
        Don't pay
      </Button>
      <p className="text-soft">
        With the second button, neither your browser nor the bank says that you paid. The shop still
        finds out within five minutes, because it asks.
      </p>
      <FormError>{choose.isError && messageOf(choose.error)}</FormError>
    </main>
  );
}
