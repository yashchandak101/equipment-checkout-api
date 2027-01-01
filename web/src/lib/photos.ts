import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";

/** Plenty for a scratch on a lens cap, and a tenth of what a phone's camera makes. */
const LONGEST_SIDE = 2048;
export const MOST_PHOTOS = 5;

/** Makes a picture smaller before it's sent. That also drops where it was taken. */
async function shrink(file: File): Promise<Blob> {
  const picture = await createImageBitmap(file, { imageOrientation: "from-image" });
  const scale = Math.min(1, LONGEST_SIDE / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(picture.width * scale);
  canvas.height = Math.round(picture.height * scale);
  const paper = canvas.getContext("2d");
  if (paper) {
    // What's see-through in the picture would turn black.
    paper.fillStyle = "white";
    paper.fillRect(0, 0, canvas.width, canvas.height);
    paper.drawImage(picture, 0, 0, canvas.width, canvas.height);
  }
  picture.close();
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("The picture is empty."))),
      "image/jpeg",
      0.85,
    );
  });
}

/** Sends a photo straight to the file storage, and gives back the ID to send with a return. */
export async function uploadPhoto(file: File): Promise<string> {
  const blob = await shrink(file);
  const body = { content_type: "image/jpeg" as const, size: blob.size };
  const { id, upload_url } = await unwrap(api.POST("/api/v1/photos/", { body }));
  const answer = await fetch(upload_url, {
    method: "PUT",
    body: blob,
    headers: { "Content-Type": body.content_type },
  });
  if (!answer.ok) {
    throw new Error(`The storage answered ${answer.status}.`);
  }
  return id;
}
