import { openDatabaseAsync } from "expo-sqlite";
import { openStore } from "@/offline/sqlite-store";

export const openStoreNamed = async (fileName: string) =>
  openStore(await openDatabaseAsync(fileName));
