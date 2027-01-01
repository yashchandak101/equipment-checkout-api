import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useState, useSyncExternalStore } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { isSafe } from "@/offline/links";
import { accounts } from "@/phone/account";
import { Button } from "@/ui/button";
import { Field } from "@/ui/field";
import { colors } from "@/ui/theme";
import { Words } from "@/ui/words";

export default function SignInScreen() {
  const { top } = useSafeAreaInsets();
  const { endedFor } = useSyncExternalStore(accounts.subscribe, accounts.current, accounts.current);
  const [server, setServer] = useState(
    endedFor?.server ?? process.env.EXPO_PUBLIC_SERVER ?? "https://",
  );
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [needsCode, setNeedsCode] = useState(false);
  const [problem, setProblem] = useState("");
  const [isBusy, setIsBusy] = useState(false);

  const signIn = async () => {
    const address = server.trim().replace(/\/+$/, "");
    if (!isSafe(address)) {
      setProblem("The server's address has to start with https://.");
      return;
    }
    setIsBusy(true);
    setProblem("");
    const answer = await accounts.signIn({ server: address, email: email.trim(), password, code });
    setIsBusy(false);
    setCode("");
    if (answer.kind === "ok") {
      return;
    }
    if (answer.code === "code_needed") {
      setNeedsCode(true);
    } else if (answer.kind === "signed-out") {
      setNeedsCode(false);
      setProblem("This email and password don't match.");
    } else {
      setProblem(
        answer.kind === "refused"
          ? answer.problem
          : "The server can't be reached right now. Is its address right?",
      );
    }
  };

  return (
    <KeyboardAvoidingView
      style={{ flex: 1 }}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <StatusBar style="dark" />
      <ScrollView
        contentContainerStyle={{ gap: 18, padding: 24, paddingTop: top + 28 }}
        keyboardShouldPersistTaps="handled"
      >
        <Words as="title">Sign in</Words>
        <Field
          label="Email"
          autoCapitalize="none"
          autoComplete="email"
          keyboardType="email-address"
          value={email}
          onChangeText={setEmail}
        />
        <Field
          label="Password"
          secureTextEntry
          autoCapitalize="none"
          autoComplete="current-password"
          value={password}
          onChangeText={setPassword}
        />
        <Field
          label="Your company's Kitroom server"
          autoCapitalize="none"
          autoCorrect={false}
          keyboardType="url"
          value={server}
          onChangeText={setServer}
          onSubmitEditing={() => void signIn()}
        />
        {needsCode && (
          <Field
            label="The code from your authenticator app, or a recovery code"
            autoCapitalize="characters"
            autoComplete="one-time-code"
            textContentType="oneTimeCode"
            autoFocus
            value={code}
            onChangeText={setCode}
            onSubmitEditing={() => void signIn()}
          />
        )}
        {problem !== "" && (
          <Words color={colors.lateInk} accessibilityLiveRegion="assertive">
            {problem}
          </Words>
        )}
        <View style={{ gap: 12 }}>
          <Button
            look="main"
            disabled={isBusy || !email || !password || (needsCode && !code)}
            onPress={() => void signIn()}
          >
            {isBusy ? "Signing in…" : "Sign in"}
          </Button>
          <Button onPress={() => router.back()}>Back</Button>
        </View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
