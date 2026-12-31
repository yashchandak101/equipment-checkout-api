import { CameraView, useCameraPermissions } from "expo-camera";
import { Image } from "expo-image";
import { useRef, useState } from "react";
import { Modal, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Button } from "./button";
import { LineIcon } from "./icons";
import { useKitroom } from "./kitroom-context";
import { colors } from "./theme";
import { Words } from "./words";

const MOST_PHOTOS = 5;

type Props = { names: string[]; onChange: (names: string[]) => void };

/** Photos of what an item looks like now. They're optional, so this stays small. */
export function PhotoStrip({ names, onChange }: Props) {
  const { kitroom } = useKitroom();
  const [permission, askPermission] = useCameraPermissions();
  const [isOpen, setIsOpen] = useState(false);

  const open = async () => {
    const { granted } = permission?.granted ? permission : await askPermission();
    setIsOpen(granted);
  };

  return (
    <View style={{ gap: 10 }}>
      {names.length > 0 && (
        <ScrollView horizontal contentContainerStyle={{ gap: 10 }}>
          {names.map((name, index) => (
            <View key={name}>
              <Image
                source={{ uri: kitroom.photos.address(name) }}
                style={styles.photo}
                accessibilityLabel={`Photo ${index + 1}`}
              />
              <Pressable
                accessibilityRole="button"
                accessibilityLabel={`Remove photo ${index + 1}`}
                hitSlop={8}
                onPress={() => onChange(names.filter((other) => other !== name))}
                style={styles.remove}
              >
                <LineIcon name="close" size={18} />
              </Pressable>
            </View>
          ))}
        </ScrollView>
      )}
      {names.length < MOST_PHOTOS && (
        <Button
          icon={<LineIcon name="camera" />}
          onPress={() => void open()}
          style={{ alignSelf: "flex-start" }}
        >
          {names.length === 0 ? "Add a photo" : "Add another"}
        </Button>
      )}
      <Modal visible={isOpen} animationType="slide" onRequestClose={() => setIsOpen(false)}>
        <Shutter
          onClose={() => setIsOpen(false)}
          onPhoto={(name) => {
            onChange([...names, name]);
            setIsOpen(false);
          }}
        />
      </Modal>
    </View>
  );
}

function Shutter({ onClose, onPhoto }: { onClose: () => void; onPhoto: (name: string) => void }) {
  const { kitroom } = useKitroom();
  const { bottom } = useSafeAreaInsets();
  const camera = useRef<CameraView>(null);
  const [state, setState] = useState<"starting" | "ready" | "saving" | "broken">("starting");

  const shoot = async () => {
    setState("saving");
    try {
      const picture = await camera.current?.takePictureAsync({ quality: 0.9 });
      if (picture) {
        onPhoto(await kitroom.photos.keep(picture));
      }
    } catch {
      setState("broken");
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: colors.shadow }}>
      <CameraView
        ref={camera}
        style={{ flex: 1 }}
        onCameraReady={() => setState("ready")}
        onMountError={() => setState("broken")}
      />
      <View style={[styles.controls, { paddingBottom: bottom + 20 }]}>
        {state === "broken" && (
          <Words color={colors.enamel}>
            That photo didn't work. You can return it without one.
          </Words>
        )}
        <Button look="main" disabled={state !== "ready"} onPress={() => void shoot()}>
          {state === "saving" ? "Saving…" : "Take the photo"}
        </Button>
        <Button look="on-wall" onPress={onClose}>
          Cancel
        </Button>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  photo: { width: 96, height: 96, borderRadius: 4, backgroundColor: colors.rule },
  remove: {
    position: "absolute",
    top: 4,
    right: 4,
    width: 28,
    height: 28,
    alignItems: "center",
    justifyContent: "center",
    borderRadius: 4,
    backgroundColor: colors.paper,
  },
  controls: { gap: 10, padding: 20, backgroundColor: colors.wall },
});
