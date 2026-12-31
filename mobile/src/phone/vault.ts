import * as SecureStore from "expo-secure-store";

// Changes are also sent while the phone is locked, so the tokens have to be readable then.
const OPTIONS = { keychainAccessible: SecureStore.AFTER_FIRST_UNLOCK_THIS_DEVICE_ONLY };

/** For what nobody else may read. The phone encrypts it. */
export const vault = {
  read: (name: string) => SecureStore.getItemAsync(name, OPTIONS),
  write: (name: string, value: string) => SecureStore.setItemAsync(name, value, OPTIONS),
  erase: (name: string) => SecureStore.deleteItemAsync(name, OPTIONS),
};
