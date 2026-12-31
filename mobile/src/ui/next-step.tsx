import * as Haptics from "expo-haptics";
import { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import type { Item } from "@/offline/changes";
import { dateTime, fromFieldValue, toFieldValue, usualDueTimes } from "@/shared/time";
import { Button } from "./button";
import { Field } from "./field";
import { LineIcon } from "./icons";
import { useKitroom } from "./kitroom-context";
import { PhotoStrip } from "./photo-strip";
import { colors } from "./theme";
import { Words } from "./words";

const DAY = 24 * 60 * 60 * 1000;

type Props = { item: Item; onDone: () => void };

export function TakeForm({ item, onDone }: Props) {
  const { kitroom, now } = useKitroom();
  const { timezone, longest_loan_days } = kitroom.session.company;
  const longest = now + longest_loan_days * DAY;
  const choices = usualDueTimes(now, timezone).flatMap(({ label, value }) => {
    const moment = fromFieldValue(value, timezone);
    return moment && moment.getTime() <= longest ? [{ label, moment }] : [];
  });
  const [picked, setPicked] = useState<string | null>(null);
  const [days, setDays] = useState<number | null>(null);
  const [photos, setPhotos] = useState<string[]>([]);

  const usual = choices.find(({ label }) => label === picked) ?? choices[0];
  const otherDay = days === null ? null : eveningIn(days, now, timezone);
  const dueAt = otherDay ?? usual?.moment;

  const take = async () => {
    if (dueAt) {
      await kitroom.take(item, { dueAt: dueAt.toISOString(), photos });
      void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
      onDone();
    }
  };

  return (
    <View style={{ gap: 18 }}>
      <View style={{ gap: 10 }}>
        <Words as="heading">When will you bring it back?</Words>
        <View accessibilityRole="radiogroup" style={styles.choices}>
          {choices.map(({ label }) => (
            <Choice
              key={label}
              label={label}
              isPicked={days === null && label === usual?.label}
              onPress={() => {
                setPicked(label);
                setDays(null);
              }}
            />
          ))}
          <Choice
            label="Another day"
            isPicked={days !== null}
            onPress={() => setDays(Math.min(2, longest_loan_days - 1))}
          />
        </View>
        {days !== null && otherDay && (
          <View style={styles.stepper}>
            <Step
              name="minus"
              label="A day earlier"
              onPress={() => setDays(Math.max(1, days - 1))}
            />
            <Words as="strong" accessibilityLiveRegion="polite">
              {dateTime(otherDay, timezone, now)}
            </Words>
            <Step
              name="plus"
              label="A day later"
              onPress={() => setDays(Math.min(longest_loan_days - 1, days + 1))}
            />
          </View>
        )}
      </View>
      <PhotoStrip names={photos} onChange={setPhotos} />
      <Button look="main" disabled={!dueAt} onPress={() => void take()}>
        Take it
      </Button>
    </View>
  );
}

function eveningIn(days: number, now: number, timezone: string): Date | null {
  const date = toFieldValue(now + days * DAY, timezone).slice(0, 10);
  return fromFieldValue(`${date}T18:00`, timezone);
}

export function ReturnForm({ item, onDone }: Props) {
  const { kitroom } = useKitroom();
  const [note, setNote] = useState("");
  const [needsRepair, setNeedsRepair] = useState(false);
  const [photos, setPhotos] = useState<string[]>([]);

  const giveBack = async () => {
    await kitroom.giveBack(item, { note: note.trim(), needsRepair, photos });
    void Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success);
    onDone();
  };

  return (
    <View style={{ gap: 18 }}>
      <Words as="heading">Bring it back</Words>
      <Field
        label="Anything the next person should know?"
        placeholder="Optional, such as a missing lens cap"
        multiline
        maxLength={1000}
        value={note}
        onChangeText={setNote}
      />
      <Pressable
        accessibilityRole="switch"
        accessibilityState={{ checked: needsRepair }}
        accessibilityLabel="It needs a repair"
        onPress={() => setNeedsRepair(!needsRepair)}
        style={styles.toggle}
      >
        <View style={{ flex: 1 }}>
          <Words as="strong">It needs a repair</Words>
          <Words as="small" color={colors.soft}>
            Nobody can take it until it's fixed.
          </Words>
        </View>
        <View style={[styles.track, needsRepair && { backgroundColor: colors.wall }]}>
          <View style={[styles.thumb, needsRepair && { marginLeft: "auto" }]} />
        </View>
      </Pressable>
      <PhotoStrip names={photos} onChange={setPhotos} />
      <Button look="main" onPress={() => void giveBack()}>
        Return it
      </Button>
    </View>
  );
}

function Choice({ label, isPicked, onPress }: ChoiceProps) {
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ checked: isPicked }}
      onPress={onPress}
      style={[styles.choice, isPicked && styles.picked]}
    >
      <Words as={isPicked ? "strong" : "body"} color={isPicked ? colors.enamel : colors.ink}>
        {label}
      </Words>
    </Pressable>
  );
}

type ChoiceProps = { label: string; isPicked: boolean; onPress: () => void };

function Step({ name, label, onPress }: { name: "plus" | "minus"; label: string } & Tap) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      onPress={onPress}
      style={styles.step}
    >
      <LineIcon name={name} />
    </Pressable>
  );
}

type Tap = { onPress: () => void };

const styles = StyleSheet.create({
  choices: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  choice: {
    minHeight: 46,
    justifyContent: "center",
    paddingHorizontal: 14,
    borderRadius: 6,
    borderWidth: 1,
    borderColor: "#a9bab5",
    backgroundColor: colors.paper,
  },
  picked: { backgroundColor: colors.wall, borderColor: colors.wall },
  stepper: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    borderRadius: 6,
    borderWidth: 1,
    borderColor: colors.rule,
    backgroundColor: colors.paper,
  },
  step: { width: 54, height: 50, alignItems: "center", justifyContent: "center" },
  track: { width: 50, height: 30, padding: 3, borderRadius: 15, backgroundColor: "#8ba29d" },
  thumb: { width: 24, height: 24, borderRadius: 12, backgroundColor: colors.paper },
  toggle: { flexDirection: "row", alignItems: "center", gap: 14 },
});
