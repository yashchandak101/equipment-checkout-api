import { router, useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
} from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { Item } from "@/offline/changes";
import { Button } from "@/ui/button";
import { ConnectionNote } from "@/ui/connection-note";
import { LineIcon } from "@/ui/icons";
import { useKitroom } from "@/ui/kitroom-context";
import { ReturnForm, TakeForm } from "@/ui/next-step";
import { stateText } from "@/ui/state-text";
import { colors } from "@/ui/theme";
import { Peg, Wall } from "@/ui/wall";
import { Words } from "@/ui/words";

export default function ItemScreen() {
  const { code } = useLocalSearchParams<{ code: string }>();
  const { items, kitroom, connection } = useKitroom();
  const item = items.find(({ label_code }) => label_code === code);
  const [problem, setProblem] = useState<"unknown" | "later" | null>(null);

  // A label can be newer than the list on this phone. Ask again when the connection changes.
  // biome-ignore lint/correctness/useExhaustiveDependencies: `connection` is only a reason to ask.
  useEffect(() => {
    if (!item) {
      void kitroom.find(code).then((found) => {
        setProblem(typeof found === "string" ? found : null);
      });
    }
  }, [item, kitroom, code, connection]);

  return (
    <KeyboardAvoidingView
      style={{ flex: 1 }}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      {item ? <ItemPage key={item.id} item={item} /> : <NoItem problem={problem} />}
    </KeyboardAvoidingView>
  );
}

function ItemPage({ item }: { item: Item }) {
  const { kitroom, changes, now } = useKitroom();
  const { person, company } = kitroom.session;
  const [justDid, setJustDid] = useState<"took" | "returned" | null>(null);
  const own = changes.filter(({ itemId }) => itemId === item.id);
  const refused = own.filter(({ state }) => state === "refused");
  const isWaiting = own.length > refused.length;
  const mayReturn =
    item.status === "CHECKED_OUT" &&
    (item.is_mine || person.permissions.includes("act_for_others"));

  return (
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: 40 }}>
      <Top>
        <Peg item={item} size={150} />
      </Top>
      <View style={styles.body}>
        <View style={{ gap: 4 }}>
          <Words as="tag" color={colors.soft}>
            {item.asset_tag}
          </Words>
          <Words as="title">{item.name}</Words>
          <Words accessibilityLiveRegion="polite">
            {stateText(item, now, company.timezone, "long")}
          </Words>
          {isWaiting && (
            <Words as="small" color={colors.soft}>
              It's saved on this phone, and goes out as soon as there's internet.
            </Words>
          )}
        </View>
        {refused.map((change) => (
          <View key={change.id} style={styles.refused} accessibilityLiveRegion="assertive">
            <Words as="strong" color={colors.lateInk}>
              {change.kind === "take" ? "You couldn't take it" : "You couldn't return it"}
            </Words>
            <Words color={colors.lateInk}>{change.problem}</Words>
            <Button
              onPress={() => {
                setJustDid(null);
                void kitroom.drop(change);
              }}
              style={{ alignSelf: "flex-start" }}
            >
              Got it
            </Button>
          </View>
        ))}
        {justDid && refused.length === 0 ? (
          <Button look="main" onPress={() => router.dismissTo("/")}>
            Scan the next one
          </Button>
        ) : (
          <>
            {item.status === "AVAILABLE" && refused.length === 0 && (
              <TakeForm item={item} onDone={() => setJustDid("took")} />
            )}
            {mayReturn && <ReturnForm item={item} onDone={() => setJustDid("returned")} />}
          </>
        )}
      </View>
      <ConnectionNote />
    </ScrollView>
  );
}

function NoItem({ problem }: { problem: "unknown" | "later" | null }) {
  const message = {
    unknown: "This label doesn't belong to your company, or its item was removed.",
    later: "This phone doesn't know this label yet. It needs internet once to look it up.",
  };
  return (
    <View style={{ flex: 1 }}>
      <Top />
      <View style={styles.body}>
        <Words as="title">
          {problem === null ? "Looking it up…" : problem === "later" ? "Not here yet" : "No item"}
        </Words>
        {problem && <Words>{message[problem]}</Words>}
        {problem && <Button onPress={() => router.dismissTo("/")}>Scan another label</Button>}
      </View>
    </View>
  );
}

function Top({ children }: { children?: React.ReactNode }) {
  const { top } = useSafeAreaInsets();
  return (
    <Wall style={{ ...styles.top, paddingTop: top + 8 }}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Back"
        hitSlop={8}
        onPress={() => (router.canGoBack() ? router.back() : router.replace("/"))}
        style={styles.back}
      >
        <LineIcon name="back" size={28} color={colors.enamel} />
      </Pressable>
      {children}
    </Wall>
  );
}

const styles = StyleSheet.create({
  top: { alignItems: "center", paddingBottom: 26 },
  back: {
    alignSelf: "flex-start",
    width: 56,
    height: 48,
    paddingLeft: 14,
    justifyContent: "center",
  },
  body: { gap: 22, padding: 20 },
  refused: { gap: 10, padding: 16, borderRadius: 6, backgroundColor: colors.lateWash },
});
