import type { ReactNode } from "react";
import { Pressable, StyleSheet, type ViewStyle } from "react-native";
import { colors } from "./theme";
import { Words } from "./words";

type Props = {
  children: string;
  onPress: () => void;
  look?: "main" | "plain" | "on-wall";
  icon?: ReactNode;
  disabled?: boolean;
  style?: ViewStyle;
};

export function Button({ children, onPress, look = "plain", icon, disabled, style }: Props) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled }}
      disabled={disabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        styles[look],
        pressed && pressedStyles[look],
        disabled && { opacity: 0.55 },
        style,
      ]}
    >
      {icon}
      <Words as="strong" color={look === "on-wall" ? colors.enamel : colors.ink}>
        {children}
      </Words>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  button: {
    minHeight: 50,
    paddingHorizontal: 18,
    paddingVertical: 10,
    borderRadius: 6,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 10,
  },
  main: { backgroundColor: colors.tape },
  plain: { backgroundColor: colors.paper, borderWidth: 1, borderColor: "#a9bab5" },
  "on-wall": { borderWidth: 1, borderColor: "#5d8a83" },
});

const pressedStyles = StyleSheet.create({
  main: { backgroundColor: colors.tapeDeep },
  plain: { backgroundColor: colors.bench },
  "on-wall": { backgroundColor: colors.wallHole },
});
