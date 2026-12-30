"use client";

import { type QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { makeQueryClient } from "@/api/client";
import { Messages } from "@/components/ui/messages";

export function Providers({ children }: { children: ReactNode }) {
  const [cache] = useState<QueryClient>(makeQueryClient);
  return (
    <QueryClientProvider client={cache}>
      <Messages>{children}</Messages>
    </QueryClientProvider>
  );
}
