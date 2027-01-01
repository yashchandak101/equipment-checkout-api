import { randomUUID } from "expo-crypto";
import { type Answer, ask } from "@/api/answers";
import { connect, type TokenBox, type Tokens } from "@/api/client";
import { kitroomServer } from "@/api/kitroom-server";
import { ownerNameOf, type Session, sessionFrom } from "@/api/session";
import { type Kitroom, openKitroom } from "@/kitroom";
import { openStoreNamed } from "./database";
import { photosOf } from "./photos";
import { vault } from "./vault";

/** Who is signed in on this phone. The screens and the background task share this. */
export type Account = {
  /** Undefined until the phone's storage was read. */
  kitroom: Kitroom | null | undefined;
  /** Set when a session ended on its own, while its changes are still here. */
  endedFor: Session | null;
};

export type Proof =
  // What the phone scanned from a computer's screen.
  | { server: string; code: string }
  // This code is from an authenticator app, and empty for people who don't use one.
  | { server: string; email: string; password: string; code: string };

let account: Account = { kitroom: undefined, endedFor: null };
let tokens: Tokens | null = null;
let restoring: Promise<void> | null = null;
const listeners = new Set<() => void>();

const box: TokenBox = {
  get: () => tokens,
  async set(next) {
    tokens = next;
    await (next ? vault.write("tokens", JSON.stringify(next)) : vault.erase("tokens"));
  },
};

function change(next: Account) {
  account = next;
  for (const listener of listeners) {
    listener();
  }
}

export const accounts = {
  current: () => account,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },

  /** Continues where the person left off. Calling this again waits for the first time. */
  restore(): Promise<void> {
    restoring ??= readSession().catch((error: unknown) => {
      // The phone can lose the key to its own storage, for example when its lock screen is
      // removed. Signing in again is better than an app that never starts.
      console.error("The session can't be read", error);
      change({ kitroom: null, endedFor: null });
    });
    return restoring;
  },

  async signIn({ server, ...proof }: Proof): Promise<Answer<Session>> {
    const visitor = connect(server);
    const answer = await ask(
      "email" in proof
        ? visitor.POST("/api/v1/auth/token/", { body: proof })
        : visitor.POST("/api/v1/phone-link/claim/", { body: proof }),
    );
    if (answer.kind !== "ok") {
      return answer;
    }
    const { access, refresh } = answer.data;
    await box.set({ access, refresh });
    const me = await ask(connect(server, box).GET("/api/v1/me/"));
    if (me.kind !== "ok") {
      await box.set(null);
      return me;
    }
    const session = sessionFrom(server, me.data);
    await vault.write("session", JSON.stringify(session));
    await open(session);
    return { kind: "ok", data: session };
  },

  /** Also deletes what was never sent. */
  async signOut(): Promise<void> {
    await account.kitroom?.close({ erase: true });
    await box.set(null);
    await vault.erase("session");
    change({ kitroom: null, endedFor: null });
  },
};

async function readSession(): Promise<void> {
  const [session, saved] = await Promise.all([vault.read("session"), vault.read("tokens")]);
  if (session && saved) {
    tokens = JSON.parse(saved) as Tokens;
    await open(JSON.parse(session) as Session);
  } else {
    change({ kitroom: null, endedFor: null });
  }
}

async function open(session: Session): Promise<void> {
  const owner = ownerNameOf(session);
  const photos = photosOf(owner);
  const kitroom = await openKitroom({
    session,
    store: await openStoreNamed(`${owner}.db`),
    server: kitroomServer(connect(session.server, box), session.person, photos),
    photos,
    newId: randomUUID,
    // What's waiting stays on the phone, and goes out when the same person signs in again.
    onSignedOut: () => {
      void kitroom.close({ erase: false });
      void box.set(null);
      change({ kitroom: null, endedFor: session });
    },
  });
  change({ kitroom, endedFor: null });
}
