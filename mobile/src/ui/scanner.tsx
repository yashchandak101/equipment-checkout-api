import { CameraView, useCameraPermissions } from "expo-camera";
import * as Haptics from "expo-haptics";
import { useIsFocused } from "expo-router";
import { useRef, useState } from "react";
import { Linking, Platform, StyleSheet, View } from "react-native";
import { Button } from "./button";
import { colors } from "./theme";
import { Words } from "./words";

/** The camera reports the same code many times a second. Once is enough for a while. */
const SAME_CODE_AFTER = 2500;

export function Scanner({ onScan }: { onScan: (text: string) => void }) {
  const [permission, askPermission] = useCameraPermissions();
  const isFocused = useIsFocused();
  const [isLightOn, setIsLightOn] = useState(false);
  const [isBroken, setIsBroken] = useState(false);
  const last = useRef({ text: "", at: 0 });

  if (!permission) {
    return <View style={styles.frame} />;
  }
  if (!permission.granted || isBroken) {
    return (
      <View style={[styles.frame, styles.message]}>
        <Words color={colors.enamel} style={{ textAlign: "center" }}>
          {isBroken
            ? "The camera doesn't start. You can type the code instead."
            : "Kitroom needs the camera to read labels. It doesn't record anything."}
        </Words>
        {!isBroken && (
          <Button
            look="main"
            onPress={() => void (permission.canAskAgain ? askPermission() : Linking.openSettings())}
          >
            {permission.canAskAgain ? "Allow the camera" : "Open the settings"}
          </Button>
        )}
      </View>
    );
  }
  return (
    <View style={styles.frame}>
      {isFocused && (
        <CameraView
          style={StyleSheet.absoluteFill}
          enableTorch={isLightOn}
          barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
          onMountError={() => setIsBroken(true)}
          onBarcodeScanned={({ data }) => {
            const { text, at } = last.current;
            if (data === text && Date.now() - at < SAME_CODE_AFTER) {
              return;
            }
            last.current = { text: data, at: Date.now() };
            void Haptics.selectionAsync();
            onScan(data);
          }}
        />
      )}
      <Corners />
      {Platform.OS !== "web" && (
        <Button
          look="on-wall"
          onPress={() => setIsLightOn(!isLightOn)}
          style={{ position: "absolute", right: 12, bottom: 12, backgroundColor: "#113c38cc" }}
        >
          {isLightOn ? "Light off" : "Light on"}
        </Button>
      )}
    </View>
  );
}

/** Shows where to hold the label. */
function Corners() {
  const line = { borderColor: colors.tape, width: 34, height: 34, position: "absolute" } as const;
  return (
    <View style={styles.corners} pointerEvents="none">
      <View style={[line, { top: 0, left: 0, borderTopWidth: 4, borderLeftWidth: 4 }]} />
      <View style={[line, { top: 0, right: 0, borderTopWidth: 4, borderRightWidth: 4 }]} />
      <View style={[line, { bottom: 0, left: 0, borderBottomWidth: 4, borderLeftWidth: 4 }]} />
      <View style={[line, { bottom: 0, right: 0, borderBottomWidth: 4, borderRightWidth: 4 }]} />
    </View>
  );
}

const styles = StyleSheet.create({
  frame: {
    width: "100%",
    aspectRatio: 1,
    maxHeight: 460,
    borderRadius: 6,
    overflow: "hidden",
    backgroundColor: colors.shadow,
    alignItems: "center",
    justifyContent: "center",
  },
  message: { gap: 16, padding: 28 },
  corners: { width: "62%", aspectRatio: 1 },
});
