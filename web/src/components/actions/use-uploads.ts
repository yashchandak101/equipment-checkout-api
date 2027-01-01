"use client";

import { useRef } from "react";
import { uploadPhoto } from "@/lib/photos";

/** Trying again after a refusal doesn't send the same photos a second time. */
export function useUploads(): (file: File) => Promise<string> {
  const uploads = useRef(new Map<File, Promise<string>>());
  return (file) => {
    const running = uploads.current.get(file) ?? uploadPhoto(file);
    uploads.current.set(file, running);
    running.catch(() => uploads.current.delete(file));
    return running;
  };
}
