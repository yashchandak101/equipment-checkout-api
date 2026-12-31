import { ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { Change } from "@/offline/changes";
import { dateTime } from "@/shared/time";
import { AccountButton } from "@/ui/account-button";
import { Button } from "@/ui/button";
import { useKitroom } from "@/ui/kitroom-context";
import { colors } from "@/ui/theme";
import { Wall } from "@/ui/wall";
import { Words } from "@/ui/words";

export default function WaitingScreen() {
  const { changes, connection, kitroom } = useKitroom();
  const { top } = useSafeAreaInsets();
  const waiting = changes.filter(({ state }) => state === "waiting").length;
  const refused = changes.length - waiting;

  return (
    <View style={{ flex: 1 }}>
      <Wall style={{ ...styles.header, paddingTop: top + 16 }}>
        <View style={styles.title}>
          <Words as="title" color={colors.enamel} style={{ flex: 1 }}>
            {titleFor(waiting, refused)}
          </Words>
          <AccountButton />
        </View>
        <Words color={colors.enamel}>
          {waiting > 0
            ? "It's safe on this phone, and goes out as soon as there's internet."
            : `${kitroom.session.company.name} knows about everything else you did.`}
        </Words>
      </Wall>
      <ScrollView contentContainerStyle={{ padding: 20, gap: 12 }}>
        {changes.map((change) => (
          <WaitingChange key={change.id} change={change} />
        ))}
        {waiting > 0 && (
          <Button disabled={connection === "busy"} onPress={() => void kitroom.sync()}>
            {connection === "busy" ? "Sending…" : "Try now"}
          </Button>
        )}
      </ScrollView>
    </View>
  );
}

function titleFor(waiting: number, refused: number): string {
  if (waiting > 0) {
    return waiting === 1 ? "1 thing is waiting" : `${waiting} things are waiting`;
  }
  return refused > 0 ? "Some things didn't work" : "Nothing is waiting";
}

export function WaitingChange({ change }: { change: Change }) {
  const { kitroom, now } = useKitroom();
  const isRefused = change.state === "refused";
  return (
    <View style={[styles.change, isRefused && styles.refused]}>
      <Words as="strong">{`${change.kind === "take" ? "Take" : "Return"} ${change.name}`}</Words>
      <Words as="small" color={colors.soft}>
        <Words as="tag" style={{ fontSize: 14 }}>
          {change.tag}
        </Words>
        {`  ${dateTime(change.happenedAt, kitroom.session.company.timezone, now)}`}
      </Words>
      {isRefused && <Words color={colors.lateInk}>{change.problem}</Words>}
      <Button onPress={() => void kitroom.drop(change)} style={{ alignSelf: "flex-start" }}>
        {isRefused ? "Got it" : "Undo"}
      </Button>
    </View>
  );
}

const styles = StyleSheet.create({
  header: { gap: 10, paddingHorizontal: 20, paddingBottom: 18 },
  title: { flexDirection: "row", alignItems: "center" },
  change: {
    gap: 8,
    padding: 16,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: colors.rule,
    backgroundColor: colors.paper,
  },
  refused: { backgroundColor: colors.lateWash, borderColor: "#f3c4b2" },
});
