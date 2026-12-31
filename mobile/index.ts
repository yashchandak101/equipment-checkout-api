// The background task has to exist before anything else, because the phone can start the app
// just to run it, without showing a screen.
import "./src/phone/background";
import "expo-router/entry";
