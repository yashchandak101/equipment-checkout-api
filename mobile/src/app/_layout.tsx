import { useFonts } from "expo-font";
import { Stack } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import { StatusBar } from "expo-status-bar";
import { useEffect, useSyncExternalStore } from "react";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { accounts } from "@/phone/account";
import { KitroomProvider } from "@/ui/kitroom-context";
import { colors, fontFiles } from "@/ui/theme";

void SplashScreen.preventAutoHideAsync();

export default function Layout() {
  const [areFontsLoaded, fontProblem] = useFonts(fontFiles);
  const { kitroom } = useSyncExternalStore(accounts.subscribe, accounts.current, accounts.current);
  const isReady = (areFontsLoaded || fontProblem !== null) && kitroom !== undefined;

  useEffect(() => {
    void accounts.restore();
  }, []);
  useEffect(() => {
    if (isReady) {
      SplashScreen.hide();
    }
  }, [isReady]);

  if (!isReady) {
    return null;
  }
  const isSignedIn = kitroom !== null;
  return (
    <SafeAreaProvider>
      <StatusBar style="light" />
      <KitroomProvider kitroom={kitroom}>
        <Stack
          screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.bench } }}
        >
          <Stack.Protected guard={isSignedIn}>
            <Stack.Screen name="(tabs)" />
            <Stack.Screen name="item/[code]" />
            <Stack.Screen name="account" />
          </Stack.Protected>
          <Stack.Protected guard={!isSignedIn}>
            <Stack.Screen name="welcome" />
          </Stack.Protected>
        </Stack>
      </KitroomProvider>
    </SafeAreaProvider>
  );
}
