import type { ExpoConfig } from "expo/config";

// For trying the app with a server on your own Wi-Fi, which doesn't have HTTPS.
const allowsHttp = process.env.KITROOM_ALLOW_HTTP === "1";

const config: ExpoConfig = {
  name: "Kitroom",
  slug: "kitroom",
  version: "1.0.0",
  scheme: "kitroom",
  orientation: "portrait",
  icon: "./assets/icon.png",
  userInterfaceStyle: "light",
  backgroundColor: "#f2f6f4",
  ios: {
    bundleIdentifier: "io.github.yashchandak101.kitroom",
    supportsTablet: true,
  },
  android: {
    package: "io.github.yashchandak101.kitroom",
    // Everything on the phone is a copy, and the tokens belong to this phone only.
    allowBackup: false,
    adaptiveIcon: {
      backgroundColor: "#174b46",
      foregroundImage: "./assets/icon-android.png",
      monochromeImage: "./assets/icon-one-color.png",
    },
    blockedPermissions: ["android.permission.RECORD_AUDIO"],
  },
  web: { output: "single", favicon: "./assets/favicon.png" },
  plugins: [
    // Every screen has to be there from the start. Without internet, it can't be loaded later.
    ["expo-router", { asyncRoutes: false }],
    "expo-sqlite",
    "expo-background-task",
    ["expo-secure-store", { faceIDPermission: false }],
    [
      "expo-camera",
      {
        cameraPermission: "Kitroom uses the camera to scan labels and to add photos to a return.",
        microphonePermission: false,
        recordAudioAndroid: false,
      },
    ],
    [
      "expo-splash-screen",
      { image: "./assets/splash.png", imageWidth: 120, backgroundColor: "#174b46" },
    ],
    ["expo-build-properties", { android: { usesCleartextTraffic: allowsHttp } }],
  ],
  experiments: { reactCompiler: true },
};

export default config;
