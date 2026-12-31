import { StyleSheet, TextInput, type TextInputProps, View } from "react-native";
import { colors } from "./theme";
import { Words } from "./words";

type Props = TextInputProps & { label: string; isLabelHidden?: boolean; isOnWall?: boolean };

export function Field({ label, isLabelHidden, isOnWall, style, ...rest }: Props) {
  return (
    <View style={{ gap: 6 }}>
      {!isLabelHidden && (
        <Words as="strong" color={isOnWall ? colors.enamel : colors.ink}>
          {label}
        </Words>
      )}
      <TextInput
        accessibilityLabel={label}
        testID={label}
        placeholderTextColor="#5f7a75"
        selectionColor={colors.wall}
        style={[styles.input, rest.multiline && styles.large, style]}
        {...rest}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  input: {
    minHeight: 48,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: "#a9bab5",
    backgroundColor: colors.paper,
    color: colors.ink,
    fontFamily: "Archivo-Text",
    fontSize: 16,
  },
  large: { minHeight: 84, textAlignVertical: "top" },
});
