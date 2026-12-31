import { router } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useState } from "react";
import { ScrollView, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { accounts } from "@/phone/account";
import { Button } from "@/ui/button";
import { useKitroom } from "@/ui/kitroom-context";
import { colors } from "@/ui/theme";
import { Words } from "@/ui/words";

export default function AccountScreen() {
  const { kitroom, changes } = useKitroom();
  const { top } = useSafeAreaInsets();
  const { person, company, server } = kitroom.session;
  const [isSure, setIsSure] = useState(false);
  const waiting = changes.filter(({ state }) => state === "waiting").length;
  const things = waiting === 1 ? "1 thing" : `${waiting} things`;

  return (
    <ScrollView contentContainerStyle={{ gap: 20, padding: 24, paddingTop: top + 28 }}>
      <StatusBar style="dark" />
      <View style={{ gap: 4 }}>
        <Words as="title">{person.full_name}</Words>
        <Words>{company.name}</Words>
        <Words as="small" color={colors.soft}>
          {new URL(server).host}
        </Words>
      </View>
      {isSure && waiting > 0 && (
        <Words color={colors.lateInk} accessibilityLiveRegion="assertive">
          {`${things} you did can't be sent any more if you sign out now. Connect to the internet first.`}
        </Words>
      )}
      <View style={{ gap: 12 }}>
        <Button onPress={() => (waiting > 0 && !isSure ? setIsSure(true) : void signOut())}>
          {isSure ? "Sign out and lose them" : "Sign out"}
        </Button>
        <Button onPress={() => router.back()}>Back</Button>
      </View>
    </ScrollView>
  );
}

const signOut = () => accounts.signOut();
