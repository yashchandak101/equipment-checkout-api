import { api } from "@/api/browser";
import { unwrap } from "@/api/problem";
import type { Schemas } from "@/api/queries";

type Input = Schemas["DocumentInputRequest"];

/** By the end of the name, because browsers don't know what a .md file is. */
const KINDS: Record<string, Input["content_type"]> = {
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  md: "text/markdown",
  txt: "text/plain",
};
export const ACCEPTED = Object.keys(KINDS).map((ending) => `.${ending}`);
const MOST_BYTES = 25 * 1024 * 1024;

/** Why we can't take a file, before anyone waits for it to be sent. */
export function problemWith(file: { name: string; size: number }): string | undefined {
  if (!kindOf(file.name)) {
    return "Only PDF, Word (.docx), Markdown and text files work.";
  }
  if (file.size === 0) {
    return "This file is empty.";
  }
  return file.size > MOST_BYTES
    ? `This file has ${sizeText(file.size)}. 25 MB is the most.`
    : undefined;
}

const kindOf = (name: string) => KINDS[name.split(".").at(-1)?.toLowerCase() ?? ""];

/** "sony_fx3-manual.pdf" as "sony fx3 manual". */
export const titleFrom = (name: string): string =>
  name
    .replace(/\.[^.]+$/, "")
    .replace(/[_-]+/g, " ")
    .trim();

export function sizeText(bytes: number): string {
  const megabytes = bytes / 1024 / 1024;
  return megabytes >= 1
    ? `${megabytes.toFixed(1)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

/** Sends the file straight to the storage, and says so. A worker reads it then. */
export async function addManual(file: File, title: string): Promise<Schemas["Document"]> {
  const content_type = kindOf(file.name);
  if (!content_type) {
    throw new Error("Nobody can read this kind of file.");
  }
  const body = { title, content_type, size: file.size };
  const { document, upload_url } = await unwrap(api.POST("/api/v1/documents/", { body }));
  const answer = await fetch(upload_url, {
    method: "PUT",
    body: file,
    headers: { "Content-Type": content_type },
  });
  if (!answer.ok) {
    throw new Error(`The storage answered ${answer.status}.`);
  }
  const params = { path: { id: document.id } };
  return unwrap(api.POST("/api/v1/documents/{id}/uploaded/", { params }));
}
