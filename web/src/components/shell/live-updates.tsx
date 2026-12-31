"use client";

import { type QueryClient, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import { queries, type Schemas } from "@/api/queries";
import { type LiveMessage, stayConnected } from "@/lib/live";

/** At most one reload in this time, however much is going on at the company. */
const PAUSE = 5000;
/** Spread out, so that every open screen doesn't ask the API in the same instant. */
const SPREAD = 1200;

export function LiveUpdates({ url }: { url: string }) {
  const cache = useQueryClient();
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let lastReload = 0;

    function reloadSoon() {
      const wait = Math.max(lastReload + PAUSE - Date.now(), 0) + Math.random() * SPREAD;
      timer ??= setTimeout(() => {
        timer = undefined;
        lastReload = Date.now();
        void reloadEverything(cache);
      }, wait);
    }

    const disconnect = stayConnected({
      url,
      getTicket: async () => (await unwrap(api.POST("/api/v1/live/ticket/"))).ticket,
      onMessages: (all) => {
        const messages = all.filter(({ type }) => type !== "trackers.moved");
        if (messages.length < all.length) {
          // This happens all day long, and it only matters to an open map.
          void cache.invalidateQueries({ queryKey: queries.map().queryKey });
        }
        if (messages.length === 0) {
          return;
        }
        // The board changes right away. The rest follows from the API.
        cache.setQueryData(queries.board().queryKey, (board) => board && apply(board, messages));
        reloadSoon();
      },
    });
    return () => {
      disconnect();
      clearTimeout(timer);
    };
  }, [cache, url]);
  return null;
}

/** Only what's on the screen loads again now. The rest does when it's needed. */
export function reloadEverything(cache: QueryClient): Promise<void> {
  return cache.invalidateQueries();
}

export function apply(board: Schemas["Board"], messages: LiveMessage[]): Schemas["Board"] {
  const statuses = new Map(messages.map((m) => [m.asset_id, m.asset_status]));
  const items = board.items.map((item) => {
    const status = statuses.get(item.id);
    if (!status || status === item.status) {
      return item;
    }
    // The message doesn't say who took it. That arrives with the reload.
    return {
      ...item,
      status,
      checkout_id: null,
      holder: null,
      due_at: null,
      is_mine: false,
      is_rented: false,
    };
  });
  return { ...board, items };
}
