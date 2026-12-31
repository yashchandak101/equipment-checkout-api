import { router } from "expo-router";
import { useState } from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { read } from "@/offline/links";
import { AccountButton } from "@/ui/account-button";
import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { Scanner } from "@/ui/scanner";
import { colors } from "@/ui/theme";
import { Wall } from "@/ui/wall";
import { Words } from "@/ui/words";

const WHAT_IT_DOES = "Point your phone at an item's label to take it or bring it back.";

export default function ScanScreen() {
  const { top } = useSafeAreaInsets();
  const [hint, setHint] = useState(WHAT_IT_DOES);
  const [isTyping, setIsTyping] = useState(false);
  const [typed, setTyped] = useState("");

  const open = (code: string) => {
    setHint(WHAT_IT_DOES);
    setTyped("");
    setIsTyping(false);
    router.push({ pathname: "/item/[code]", params: { code } });
  };
  const onScan = (text: string) => {
    const scanned = read(text);
    if (scanned.kind === "label") {
      open(scanned.code);
    }
    // Right after signing in, the phone is still pointed at the sign-in code. That's no mistake.
    if (scanned.kind === "unknown") {
      setHint("This isn't a Kitroom label.");
    }
  };
  const typedCode = typed.replace(/[^0-9a-z]/gi, "").toUpperCase();

  return (
    <Wall style={{ flex: 1 }}>
      <ScrollView
        contentContainerStyle={[styles.page, { paddingTop: top + 16 }]}
        keyboardShouldPersistTaps="handled"
      >
        <View style={styles.header}>
          <Words as="title" color={colors.enamel} style={{ flex: 1 }}>
            Scan a label
          </Words>
          <AccountButton />
        </View>
        <Scanner onScan={onScan} />
        <Words color={colors.enamel} accessibilityLiveRegion="polite">
          {hint}
        </Words>
        {isTyping ? (
          <View style={{ gap: 12 }}>
            <Field
              label="The code under the squares"
              isOnWall
              autoFocus
              autoCapitalize="characters"
              autoCorrect={false}
              value={typed}
              onChangeText={setTyped}
              onSubmitEditing={() => typedCode && open(typedCode)}
            />
            <Button look="main" disabled={typedCode.length < 6} onPress={() => open(typedCode)}>
              Find it
            </Button>
          </View>
        ) : (
          <Button look="on-wall" onPress={() => setIsTyping(true)}>
            Type the code instead
          </Button>
        )}
      </ScrollView>
    </Wall>
  );
}

const styles = StyleSheet.create({
  page: { flexGrow: 1, gap: 16, padding: 20 },
  header: { flexDirection: "row", alignItems: "center" },
});
