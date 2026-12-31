import { router } from "expo-router";
import { Pressable } from "react-native";
import { LineIcon } from "./icons";
import { colors } from "./theme";

export function AccountButton() {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel="Your account"
      hitSlop={6}
      onPress={() => router.push("/account")}
      style={{ width: 44, height: 44, alignItems: "flex-end", justifyContent: "center" }}
    >
      <LineIcon name="person" size={26} color={colors.enamel} />
    </Pressable>
  );
}
