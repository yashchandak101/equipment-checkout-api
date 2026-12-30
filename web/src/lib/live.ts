/**
 * Hears about changes that other people make, over a WebSocket.
 *
 * It keeps trying to reconnect, more and more slowly, and at a random moment, so that a
 * thousand screens don't all come back in the same second after a restart.
 */

export type LiveMessage = {
  type: string;
  asset_id?: number | null;
  asset_status?: "AVAILABLE" | "CHECKED_OUT" | "MAINTENANCE" | null;
};

type Options = {
  url: string;
  getTicket: () => Promise<string>;
  /** Gets everything that arrived within a moment, so a burst causes one update. */
  onMessages: (messages: LiveMessage[]) => void;
  onStatus?: (isConnected: boolean) => void;
};

const SHORTEST_WAIT = 1000;
const LONGEST_WAIT = 30_000;
const GATHER_FOR = 150;

export function stayConnected({ url, getTicket, onMessages, onStatus }: Options): () => void {
  let socket: WebSocket | undefined;
  let retry: ReturnType<typeof setTimeout> | undefined;
  let gathering: ReturnType<typeof setTimeout> | undefined;
  let waiting: LiveMessage[] = [];
  let failures = 0;
  let hasBeenConnected = false;
  let isStopped = false;

  function deliver() {
    gathering = undefined;
    const messages = waiting;
    waiting = [];
    onMessages(messages);
  }

  function receive(message: LiveMessage) {
    waiting.push(message);
    gathering ??= setTimeout(deliver, GATHER_FOR);
  }

  async function connect() {
    try {
      const ticket = await getTicket();
      if (isStopped) {
        return;
      }
      socket = new WebSocket(`${url}?ticket=${encodeURIComponent(ticket)}`);
    } catch {
      tryLater();
      return;
    }
    socket.onopen = () => {
      failures = 0;
      onStatus?.(true);
      if (hasBeenConnected) {
        // Nobody kept what we missed while we were away.
        receive({ type: "refresh" });
      }
      hasBeenConnected = true;
    };
    socket.onmessage = (event) => receive(JSON.parse(event.data));
    socket.onclose = tryLater;
  }

  function tryLater() {
    onStatus?.(false);
    if (isStopped) {
      return;
    }
    const longest = Math.min(SHORTEST_WAIT * 2 ** failures, LONGEST_WAIT);
    failures += 1;
    retry = setTimeout(connect, longest / 2 + (Math.random() * longest) / 2);
  }

  void connect();
  return () => {
    isStopped = true;
    clearTimeout(retry);
    clearTimeout(gathering);
    if (socket) {
      socket.onclose = null;
      socket.close();
    }
  };
}
