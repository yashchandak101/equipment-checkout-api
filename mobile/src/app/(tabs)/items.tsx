import { router } from "expo-router";
import { useState } from "react";
import { Pressable, RefreshControl, SectionList, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import type { Item } from "@/offline/changes";
import { AccountButton } from "@/ui/account-button";
import { ConnectionNote } from "@/ui/connection-note";
import { Field } from "@/ui/field";
import { useKitroom } from "@/ui/kitroom-context";
import { stateText } from "@/ui/state-text";
import { colors } from "@/ui/theme";
import { Peg, placeOf, Wall } from "@/ui/wall";
import { Words } from "@/ui/words";

export default function ItemsScreen() {
  const { items, kitroom, connection } = useKitroom();
  const { top } = useSafeAreaInsets();
  const [search, setSearch] = useState("");

  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const found = items.filter((item) => {
    const text = `${item.name} ${item.asset_tag} ${item.category} ${item.holder ?? ""}`;
    return words.every((word) => text.toLowerCase().includes(word));
  });
  const mine = found
    .filter(({ is_mine }) => is_mine)
    .sort((a, b) => (a.due_at ?? "").localeCompare(b.due_at ?? ""));
  const others = found.filter(({ is_mine }) => !is_mine);
  const sections = [
    { title: "With you", data: mine },
    { title: "Everything else", data: others },
  ].filter(({ data }) => data.length > 0);

  return (
    <View style={{ flex: 1 }}>
      <Wall style={{ ...styles.header, paddingTop: top + 16 }}>
        <View style={styles.title}>
          <Words as="title" color={colors.enamel} style={{ flex: 1 }}>
            {mine.length === 0 && !search
              ? "Nothing is with you"
              : `${mine.length} ${mine.length === 1 ? "item is" : "items are"} with you`}
          </Words>
          <AccountButton />
        </View>
        <Field
          label="Find an item"
          isLabelHidden
          isOnWall
          placeholder="Name, tag or person"
          autoCorrect={false}
          value={search}
          onChangeText={setSearch}
        />
      </Wall>
      <SectionList
        sections={sections}
        keyExtractor={({ id }) => String(id)}
        renderItem={({ item }) => <Row item={item} />}
        renderSectionHeader={({ section }) => (
          <View style={styles.section}>
            <Words as="heading">{section.title}</Words>
            <Words as="small" color={colors.soft}>
              {section.data.length}
            </Words>
          </View>
        )}
        ListHeaderComponent={<ConnectionNote />}
        ListEmptyComponent={
          <Words color={colors.soft} style={{ padding: 20 }}>
            {search ? `Nothing matches "${search}".` : "There are no items yet."}
          </Words>
        }
        refreshControl={
          <RefreshControl
            refreshing={connection === "busy"}
            onRefresh={() => void kitroom.sync()}
          />
        }
        keyboardShouldPersistTaps="handled"
        initialNumToRender={12}
      />
    </View>
  );
}

function Row({ item }: { item: Item }) {
  const { now, kitroom } = useKitroom();
  const isLate = placeOf(item, now) === "late";
  return (
    <Pressable
      accessibilityRole="button"
      onPress={() => router.push({ pathname: "/item/[code]", params: { code: item.label_code } })}
      style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.bench }]}
    >
      <View style={styles.hook}>
        <Peg item={item} size={46} />
      </View>
      <View style={{ flex: 1 }}>
        <Words as="strong" numberOfLines={1}>
          {item.name}
        </Words>
        <Words as="small" color={isLate ? colors.lateInk : colors.soft} numberOfLines={1}>
          <Words as="tag" color={colors.ink} style={{ fontSize: 14 }}>
            {item.asset_tag}
          </Words>
          {`  ${stateText(item, now, kitroom.session.company.timezone, "short")}`}
        </Words>
      </View>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  header: { gap: 14, paddingHorizontal: 20, paddingBottom: 18 },
  title: { flexDirection: "row", alignItems: "center" },
  section: {
    flexDirection: "row",
    alignItems: "baseline",
    justifyContent: "space-between",
    paddingHorizontal: 20,
    paddingTop: 20,
    paddingBottom: 8,
    backgroundColor: colors.bench,
  },
  row: {
    flexDirection: "row",
    alignItems: "center",
    gap: 14,
    minHeight: 72,
    paddingHorizontal: 20,
    paddingVertical: 8,
    backgroundColor: colors.paper,
    borderTopWidth: 1,
    borderTopColor: colors.rule,
  },
  hook: { backgroundColor: colors.wall, borderRadius: 4, padding: 4 },
});
