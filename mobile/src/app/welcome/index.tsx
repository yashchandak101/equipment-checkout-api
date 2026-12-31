import { router } from "expo-router";
import { useState, useSyncExternalStore } from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { read } from "@/offline/links";
import { accounts } from "@/phone/account";
import { Button } from "@/ui/button";
import { Mark } from "@/ui/icons";
import { Scanner } from "@/ui/scanner";
import { colors } from "@/ui/theme";
import { Wall } from "@/ui/wall";
import { Words } from "@/ui/words";

export default function WelcomeScreen() {
  const { top, bottom } = useSafeAreaInsets();
  const { endedFor } = useSyncExternalStore(accounts.subscribe, accounts.current, accounts.current);
  const [isScanning, setIsScanning] = useState(false);
  const [problem, setProblem] = useState("");

  const onScan = async (text: string) => {
    const scanned = read(text);
    if (scanned.kind !== "sign-in") {
      setProblem("This isn't a sign-in code. You'll find one in the web app, under your name.");
      return;
    }
    setProblem("Signing in…");
    const answer = await accounts.signIn({ server: scanned.server, code: scanned.code });
    if (answer.kind !== "ok") {
      setProblem(
        answer.kind === "refused" ? answer.problem : "The server can't be reached right now.",
      );
    }
  };

  return (
    <Wall style={{ flex: 1 }}>
      <ScrollView
        contentContainerStyle={[styles.page, { paddingTop: top + 40, paddingBottom: bottom + 28 }]}
      >
        <Mark size={64} />
        <Words as="title" color={colors.enamel} style={{ fontSize: 34, lineHeight: 38 }}>
          {endedFor ? "Please sign in again" : "Your equipment room, in your pocket"}
        </Words>
        <Words color={colors.enamel}>
          {endedFor
            ? `Your session at ${endedFor.company.name} has ended. What you did is still on this phone, and goes out when you sign in as ${endedFor.person.full_name}.`
            : "Take an item or bring it back by scanning its label. It also works where there's no internet."}
        </Words>
        {isScanning && (
          <View style={{ gap: 12 }}>
            <Scanner onScan={(text) => void onScan(text)} />
            <Words color={colors.enamel} accessibilityLiveRegion="polite">
              {problem ||
                "Open Kitroom on your computer, press your name, and choose \u201cUse it on your phone\u201d."}
            </Words>
          </View>
        )}
        <View style={{ gap: 12, marginTop: "auto" }}>
          {!isScanning && (
            <Button look="main" onPress={() => setIsScanning(true)}>
              Scan a sign-in code
            </Button>
          )}
          <Button look="on-wall" onPress={() => router.push("/welcome/sign-in")}>
            Use an email and password
          </Button>
        </View>
      </ScrollView>
    </Wall>
  );
}

const styles = StyleSheet.create({
  page: { flexGrow: 1, gap: 18, paddingHorizontal: 24 },
});
