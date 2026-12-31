"use client";

import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useEffect, useRef } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";

export type Proof = Schemas["ProofInputRequest"];
type Rental = Schemas["CustomerRental"];

/**
 * Takes the customer to whoever collects the money, and gives back the proof that they paid.
 *
 * The proof only makes it faster. If the browser is closed too early, the provider still tells
 * our server.
 */
export function usePayment(token: string, rental: Rental, onProof: (proof: Proof) => void) {
  const router = useRouter();
  const { mutate, isPending, error } = useMutation({
    mutationFn: () =>
      unwrap(api.POST("/api/v1/rental-links/{token}/pay/", { params: { path: { token } } })),
    onSuccess: async ({ provider, details }) => {
      if (provider === "practice") {
        router.push(`/practice-bank/${details.order_id}#${token}`);
        return;
      }
      await openRazorpay(details, rental, onProof);
    },
  });

  // Someone who comes from the shop wants to pay right away, and someone who comes from the
  // practice bank brings the proof along. Both are behind the "#", which is never sent anywhere.
  const isRead = useRef(false);
  useEffect(() => {
    if (isRead.current) {
      return;
    }
    isRead.current = true;
    const hash = window.location.hash.slice(1);
    if (!hash) {
      return;
    }
    window.history.replaceState(null, "", window.location.pathname);
    if (hash === "pay") {
      mutate();
      return;
    }
    const proof = Object.fromEntries(new URLSearchParams(hash));
    if (proof.order_number && proof.payment_number && proof.signature) {
      onProof(proof as Proof);
    }
  }, [mutate, onProof]);

  return { start: () => mutate(), isStarting: isPending, error };
}

type RazorpayAnswer = {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
};
type RazorpayWindow = Window & {
  Razorpay?: new (options: object) => { open: () => void };
};

/** Razorpay's own window. Card numbers and passwords never touch our page. */
async function openRazorpay(details: object, rental: Rental, onProof: (proof: Proof) => void) {
  await loadScript("https://checkout.razorpay.com/v1/checkout.js");
  const { Razorpay } = window as RazorpayWindow;
  if (!Razorpay) {
    throw new Error("Razorpay didn't load.");
  }
  new Razorpay({
    ...details,
    name: rental.shop.name,
    description: `Rental ${rental.reference}`,
    prefill: { name: rental.customer_name, email: rental.email },
    theme: { color: "#174b46" },
    handler: (answer: RazorpayAnswer) =>
      onProof({
        order_number: answer.razorpay_order_id,
        payment_number: answer.razorpay_payment_id,
        signature: answer.razorpay_signature,
      }),
  }).open();
}

function loadScript(src: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Razorpay can't be reached."));
    document.head.append(script);
  });
}
