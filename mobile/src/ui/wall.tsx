import { type ReactNode, useId } from "react";
import { StyleSheet, View, type ViewStyle } from "react-native";
import Svg, { Circle, Defs, Pattern, Rect } from "react-native-svg";
import type { Item } from "@/offline/changes";
import { ShapeIcon } from "./icons";
import { useKitroom } from "./kitroom-context";
import { colors } from "./theme";
import { Words } from "./words";

/** The pegboard. Its holes are part of the wall, so they also show where nothing hangs. */
export function Wall({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  const holes = useId();
  return (
    <View style={[{ backgroundColor: colors.wall }, style]}>
      <Svg style={StyleSheet.absoluteFill} width="100%" height="100%">
        <Defs>
          <Pattern id={holes} width={24} height={24} patternUnits="userSpaceOnUse">
            <Circle cx={12} cy={12} r={2.2} fill={colors.wallHole} />
          </Pattern>
        </Defs>
        <Rect width="100%" height="100%" fill={`url(#${holes})`} />
      </Svg>
      {children}
    </View>
  );
}

export type Place = "here" | "mine" | "late" | "out" | "repair";

export function placeOf(item: Item, now = Date.now()): Place {
  switch (item.status) {
    case "AVAILABLE":
      return "here";
    case "MAINTENANCE":
      return "repair";
    case "CHECKED_OUT":
      if (item.due_at && Date.parse(item.due_at) < now) {
        return "late";
      }
      return item.is_mine ? "mine" : "out";
  }
}

const TAPE: Record<Place, string> = {
  here: "transparent",
  mine: colors.tape,
  late: colors.late,
  out: "#f7faf8",
  repair: "#3d6f69",
};

/** An item on its hook. When it's out, its painted shadow stays, with a tag of who has it. */
export function Peg({ item, size }: { item: Item; size: number }) {
  const { shapeOf } = useKitroom();
  const place = placeOf(item);
  return (
    <View
      style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}
      aria-hidden
    >
      <ShapeIcon
        shape={shapeOf(item)}
        size={size * 0.82}
        color={place === "here" ? colors.enamel : colors.shadow}
      />
      {place !== "here" && (
        <View
          style={[
            styles.tag,
            { backgroundColor: TAPE[place], top: size * 0.5, paddingHorizontal: size * 0.08 },
          ]}
        >
          <Words
            as="tag"
            color={place === "repair" ? colors.enamel : colors.ink}
            allowFontScaling={false}
            style={{ fontSize: size * 0.24, lineHeight: size * 0.32 }}
          >
            {tagFor(item, place)}
          </Words>
        </View>
      )}
    </View>
  );
}

function tagFor(item: Item, place: Place): string {
  if (place === "repair") {
    return "Fix";
  }
  if (item.is_mine) {
    return "You";
  }
  if (item.is_rented) {
    return "Rent";
  }
  const names = (item.holder ?? "Out").split(" ");
  return names.length > 1 ? `${names[0]?.[0]}${names.at(-1)?.[0]}` : (names[0] ?? "Out");
}

const styles = StyleSheet.create({
  tag: { position: "absolute", borderRadius: 3, transform: [{ rotate: "-3deg" }] },
});
