/** Hands a file to the browser, as if someone had clicked on a link to it. */
export function saveFile(file: Blob, name: string): void {
  const address = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = address;
  link.download = name;
  link.click();
  // Some browsers start to read it a moment later.
  setTimeout(() => URL.revokeObjectURL(address), 60_000);
}
