/** The same colours as the web app. A tool wall: enamel shapes, painted shadows, yellow tape. */
export const colors = {
  wall: "#174b46",
  wallHole: "#113c38",
  shadow: "#0e3532",
  enamel: "#e4f0e9",
  tape: "#ffd23f",
  tapeDeep: "#f3bf17",
  late: "#ff7a4d",
  lateInk: "#a93415",
  lateWash: "#fdeae3",
  ink: "#14312d",
  soft: "#4a645f",
  rule: "#d3deda",
  bench: "#f2f6f4",
  paper: "#ffffff",
} as const;

/** One typeface, cut in four ways: titles are wide, and tags are narrow like printed labels. */
export const fontFiles = {
  "Archivo-Text": require("../../assets/fonts/Archivo-Text.ttf"),
  "Archivo-Strong": require("../../assets/fonts/Archivo-Strong.ttf"),
  "Archivo-Title": require("../../assets/fonts/Archivo-Title.ttf"),
  "Archivo-Tag": require("../../assets/fonts/Archivo-Tag.ttf"),
} as const;
