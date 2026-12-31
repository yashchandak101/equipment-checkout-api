import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Schemas } from "@/api/queries";
import { apply } from "@/components/shell/live-updates";
import { type LiveMessage, stayConnected } from "@/lib/live";

/** A WebSocket that the test opens, closes and speaks through. */
class FakeSocket {
  static all: FakeSocket[] = [];
  onopen: (() => void) | null = null;
  onclose: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  readonly url: string;
  constructor(url: string) {
    this.url = url;
    FakeSocket.all.push(this);
  }
  close() {
    this.onclose?.();
  }
  say(message: LiveMessage) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }
}

const latest = () => FakeSocket.all.at(-1) as FakeSocket;

describe("the live connection", () => {
  let received: LiveMessage[][];
  let getTicket: ReturnType<typeof vi.fn<() => Promise<string>>>;
  let stop: () => void;

  beforeEach(async () => {
    vi.useFakeTimers();
    vi.stubGlobal("WebSocket", FakeSocket);
    FakeSocket.all = [];
    received = [];
    getTicket = vi.fn(async () => `ticket ${getTicket.mock.calls.length}`);
    stop = stayConnected({
      url: "ws://live/",
      getTicket,
      onMessages: (messages) => received.push(messages),
    });
    await vi.advanceTimersByTimeAsync(0);
  });

  afterEach(() => {
    stop();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("asks for a new ticket each time it connects", async () => {
    latest().onopen?.();
    latest().close();
    await vi.advanceTimersByTimeAsync(1000);

    expect(FakeSocket.all.map(({ url }) => url)).toEqual([
      "ws://live/?ticket=ticket%201",
      "ws://live/?ticket=ticket%202",
    ]);
  });

  it("passes on a burst of messages as one", async () => {
    latest().onopen?.();
    latest().say({ type: "checkout.created", asset_id: 1 });
    latest().say({ type: "checkout.created", asset_id: 2 });
    await vi.advanceTimersByTimeAsync(200);

    expect(received).toEqual([
      [
        { type: "checkout.created", asset_id: 1 },
        { type: "checkout.created", asset_id: 2 },
      ],
    ]);
  });

  it("asks for a reload after a gap, because nobody kept what it missed", async () => {
    latest().onopen?.();
    latest().close();
    await vi.advanceTimersByTimeAsync(1000);
    latest().onopen?.();
    await vi.advanceTimersByTimeAsync(200);

    expect(received).toEqual([[{ type: "refresh" }]]);
  });

  it("waits longer after each failure, but keeps trying", async () => {
    getTicket.mockRejectedValue(new Error("offline"));
    latest().close();
    await vi.advanceTimersByTimeAsync(60_000);
    const inTheFirstMinute = getTicket.mock.calls.length;
    await vi.advanceTimersByTimeAsync(60_000);
    const inTheSecond = getTicket.mock.calls.length - inTheFirstMinute;

    expect(inTheFirstMinute).toBeGreaterThan(inTheSecond);
    expect(inTheSecond).toBeGreaterThanOrEqual(2);
  });

  it("stays closed once it's stopped", async () => {
    stop();
    latest().close();
    await vi.advanceTimersByTimeAsync(60_000);
    expect(FakeSocket.all).toHaveLength(1);
  });
});

it("moves an item on the board as soon as the message arrives", () => {
  const item = {
    id: 7,
    asset_tag: "CAM-1",
    label_code: "A2B3C4D5E6",
    name: "Camera",
    category: "cameras",
    status: "CHECKED_OUT",
    checkout_id: 41,
    due_at: "2026-06-10T12:00:00Z",
    holder: "Asha Mehta",
    is_mine: true,
    is_rented: false,
  } as const;
  const board: Schemas["Board"] = { categories: [], items: [item, { ...item, id: 8 }], total: 2 };

  const after = apply(board, [
    { type: "checkout.returned", asset_id: 7, asset_status: "AVAILABLE" },
  ]);

  expect(after.items[0]).toMatchObject({ status: "AVAILABLE", holder: null, is_mine: false });
  expect(after.items[1]).toBe(board.items[1]);
});
