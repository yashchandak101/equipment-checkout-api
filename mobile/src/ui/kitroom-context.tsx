import { addNetworkStateListener } from "expo-network";
import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
} from "react";
import { AppState } from "react-native";
import type { components } from "@/api/schema";
import type { Kitroom, Snapshot } from "@/kitroom";
import type { Item } from "@/offline/changes";
import { sendInBackground } from "@/phone/background";

type Shape = components["schemas"]["Shape"];

type Value = Snapshot & {
  kitroom: Kitroom;
  shapeOf(item: Item): Shape;
  /** Moves on every half minute, so "due in 5 minutes" doesn't stay on the screen for an hour. */
  now: number;
};

const Context = createContext<Value | null>(null);

type Props = { kitroom: Kitroom | null; children: ReactNode };

const nothing = () => () => {};
const none = () => null;

export function KitroomProvider({ kitroom, children }: Props) {
  const read = kitroom?.snapshot ?? none;
  const snapshot = useSyncExternalStore(kitroom?.subscribe ?? nothing, read, read);
  const [now, setNow] = useState(Date.now);

  useEffect(() => {
    if (!kitroom) {
      return;
    }
    void kitroom.sync();
    void sendInBackground();
    const network = addNetworkStateListener(({ isConnected }) => {
      if (isConnected) {
        void kitroom.sync();
      }
    });
    const app = AppState.addEventListener("change", (state) => {
      if (state === "active") {
        setNow(Date.now());
        void kitroom.sync();
      }
    });
    const clock = setInterval(() => setNow(Date.now()), 30_000);
    return () => {
      network.remove();
      app.remove();
      clearInterval(clock);
    };
  }, [kitroom]);

  const value = useMemo(
    () =>
      kitroom && snapshot
        ? {
            ...snapshot,
            kitroom,
            now,
            shapeOf: (item: Item) => snapshot.shapes[item.category] ?? "case",
          }
        : null,
    [snapshot, kitroom, now],
  );
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useKitroom(): Value {
  const value = useContext(Context);
  if (!value) {
    throw new Error("Nobody is signed in here.");
  }
  return value;
}
