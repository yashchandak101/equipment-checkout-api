import { randomUUID } from "expo-crypto";
import { Directory, File, Paths } from "expo-file-system";
import { ImageManipulator, SaveFormat } from "expo-image-manipulator";
import type { PhotoStore } from "@/kitroom";
import { type Picture, sizeFor } from "./picture";

/**
 * One person's photos that wait for internet. The camera's own files are in a cache, and phones
 * clear that whenever they like.
 */
export function photosOf(owner: string): PhotoStore {
  const folder = new Directory(Paths.document, "photos", owner);
  return {
    /** Makes a picture smaller and keeps it. Gives back its name. */
    async keep(picture: Picture): Promise<string> {
      const image = await ImageManipulator.manipulate(picture.uri)
        .resize(sizeFor(picture))
        .renderAsync();
      // Drawing the picture again also drops where it was taken.
      const { uri } = await image.saveAsync({ format: SaveFormat.JPEG, compress: 0.85 });
      const name = `${randomUUID()}.jpg`;
      folder.create({ intermediates: true, idempotent: true });
      await new File(uri).move(new File(folder, name));
      return name;
    },

    address: (name: string) => new File(folder, name).uri,

    size(name: string): number | null {
      const file = new File(folder, name);
      return file.exists ? file.size : null;
    },

    async put(name: string, address: string, type: string): Promise<number> {
      const answer = await new File(folder, name).upload(address, {
        httpMethod: "PUT",
        headers: { "Content-Type": type },
      });
      return answer.status;
    },

    /** Deletes the photos that were sent. */
    tidy(needed: string[]): void {
      if (!folder.exists) {
        return;
      }
      for (const file of folder.list()) {
        if (!needed.includes(file.name)) {
          file.delete();
        }
      }
    },
  };
}
