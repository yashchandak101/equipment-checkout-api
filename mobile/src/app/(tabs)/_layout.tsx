import { Tabs } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { LineIcon, type LineIconName } from "@/ui/icons";
import { useKitroom } from "@/ui/kitroom-context";
import { colors } from "@/ui/theme";

const ACTIVE = colors.ink;
const INACTIVE = "#5f7a75";

const icon =
  (name: LineIconName) =>
  ({ focused }: { focused: boolean }) => (
    <LineIcon name={name} color={focused ? ACTIVE : INACTIVE} />
  );

export default function TabsLayout() {
  const { changes } = useKitroom();
  const { bottom } = useSafeAreaInsets();
  return (
    <Tabs
      screenOptions={{
        headerShown: false,
        tabBarActiveTintColor: ACTIVE,
        tabBarInactiveTintColor: INACTIVE,
        sceneStyle: { backgroundColor: colors.bench },
        tabBarStyle: {
          height: 62 + bottom,
          paddingTop: 6,
          backgroundColor: colors.paper,
          borderTopColor: colors.rule,
        },
        tabBarLabelStyle: { fontFamily: "Archivo-Strong", fontSize: 12, lineHeight: 16 },
        tabBarBadgeStyle: {
          backgroundColor: changes.some(({ state }) => state === "refused")
            ? colors.late
            : colors.tape,
          color: colors.ink,
          fontFamily: "Archivo-Tag",
        },
      }}
    >
      <Tabs.Screen name="index" options={{ title: "Scan", tabBarIcon: icon("scan") }} />
      <Tabs.Screen name="items" options={{ title: "Items", tabBarIcon: icon("items") }} />
      <Tabs.Screen
        name="waiting"
        options={{
          title: "Waiting",
          tabBarIcon: icon("waiting"),
          tabBarBadge: changes.length || undefined,
        }}
      />
    </Tabs>
  );
}
