/** What a scanned QR code means to this app. */
export type Scanned =
  | { kind: "label"; code: string }
  | { kind: "sign-in"; server: string; code: string }
  | { kind: "unknown" };

const LABEL = /^\/i\/([0-9A-Za-z]{6,16})\/?$/;

export function read(text: string): Scanned {
  let address: URL;
  try {
    address = new URL(text.trim());
  } catch {
    return { kind: "unknown" };
  }
  const label = LABEL.exec(address.pathname)?.[1];
  if (label) {
    // Any server's address will do. The code decides, and it's unique everywhere.
    return { kind: "label", code: label.toUpperCase() };
  }
  if (address.pathname === "/phone") {
    const details = new URLSearchParams(address.hash.slice(1));
    const [server, code] = [details.get("server"), details.get("code")];
    if (server && code && isSafe(server)) {
      return { kind: "sign-in", server: server.replace(/\/$/, ""), code };
    }
  }
  return { kind: "unknown" };
}

const IP_ADDRESS = /^\d+\.\d+\.\d+\.\d+$/;
const LOCAL_RANGES = /^(127|10|192\.168|172\.(1[6-9]|2\d|3[01]))\./;

/** Tokens only travel over HTTPS, except to a server on your own network while developing. */
export function isSafe(server: string): boolean {
  try {
    const { protocol, hostname } = new URL(server);
    const isNearby =
      hostname === "localhost" || (IP_ADDRESS.test(hostname) && LOCAL_RANGES.test(hostname));
    return protocol === "https:" || (protocol === "http:" && isNearby);
  } catch {
    return false;
  }
}
