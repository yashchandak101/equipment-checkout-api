import { StyleSheet, Text, type TextProps } from "react-native";
import { colors } from "./theme";

type Kind = keyof typeof styles;
type Props = TextProps & { as?: Kind; color?: string };

export function Words({ as = "body", color = colors.ink, style, ...rest }: Props) {
  const isTitle = as === "title" || as === "heading";
  return (
    <Text
      accessibilityRole={isTitle ? "header" : undefined}
      // Titles are large already. At twice their size, one word would fill the screen.
      maxFontSizeMultiplier={isTitle ? 1.4 : 2}
      style={[styles[as], { color }, style]}
      {...rest}
    />
  );
}

const styles = StyleSheet.create({
  title: { fontFamily: "Archivo-Title", fontSize: 28, lineHeight: 32, letterSpacing: -0.5 },
  heading: { fontFamily: "Archivo-Title", fontSize: 18, lineHeight: 23, letterSpacing: -0.2 },
  strong: { fontFamily: "Archivo-Strong", fontSize: 16, lineHeight: 22 },
  body: { fontFamily: "Archivo-Text", fontSize: 16, lineHeight: 23 },
  small: { fontFamily: "Archivo-Text", fontSize: 14, lineHeight: 20 },
  tag: { fontFamily: "Archivo-Tag", fontSize: 15, lineHeight: 20, letterSpacing: 0.2 },
});
