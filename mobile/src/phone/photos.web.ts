import type { PhotoStore } from "@/kitroom";
import { type Picture, sizeFor } from "./picture";

/** In a browser, a photo's name is the photo itself, as a data address. */
export const photosOf = (_owner: string): PhotoStore => ({
  async keep(picture: Picture): Promise<string> {
    const image = await createImageBitmap(await (await fetch(picture.uri)).blob());
    const size = sizeFor({ ...picture, width: image.width, height: image.height });
    const canvas = document.createElement("canvas");
    canvas.width = size.width;
    canvas.height = size.height;
    canvas.getContext("2d")?.drawImage(image, 0, 0, size.width, size.height);
    return canvas.toDataURL("image/jpeg", 0.85);
  },

  address: (name: string) => name,

  size: (name: string): number | null => bytesOf(name).length,

  async put(name: string, address: string, type: string): Promise<number> {
    const body = new Blob([bytesOf(name)], { type });
    const answer = await fetch(address, { method: "PUT", headers: { "Content-Type": type }, body });
    return answer.status;
  },

  tidy(_needed: string[]): void {},
});

function bytesOf(dataAddress: string): Uint8Array<ArrayBuffer> {
  const text = atob(dataAddress.slice(dataAddress.indexOf(",") + 1));
  return Uint8Array.from(text, (letter) => letter.charCodeAt(0));
}
