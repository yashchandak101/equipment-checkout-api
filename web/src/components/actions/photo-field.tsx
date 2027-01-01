"use client";

import { useEffect, useState } from "react";
import { Cross } from "@/components/ui/icons";
import { MOST_PHOTOS } from "@/lib/photos";

type Props = {
  label?: string;
  hint?: string;
  files: File[];
  onChange: (files: File[]) => void;
};

export function PhotoField({ label = "Photos", hint, files, onChange }: Props) {
  return (
    <div>
      <p className="font-semibold">{label}</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {files.map((file) => (
          <Preview
            key={`${file.name} ${file.lastModified}`}
            file={file}
            onRemove={() => onChange(files.filter((other) => other !== file))}
          />
        ))}
        {files.length < MOST_PHOTOS && (
          <label className="grid size-18 cursor-pointer place-items-center rounded-md text-center text-xs font-semibold ring-1 ring-[#8fa49d] ring-inset focus-within:outline-2 focus-within:outline-offset-2 hover:bg-bench">
            Add
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              aria-label="Add photos"
              className="sr-only"
              onChange={(event) => {
                onChange([...files, ...(event.target.files ?? [])].slice(0, MOST_PHOTOS));
                event.target.value = "";
              }}
            />
          </label>
        )}
      </div>
      {hint && <p className="mt-1.5 text-xs text-soft">{hint}</p>}
    </div>
  );
}

/** An address for a picture that's still only on this computer. */
export function useFileAddress(file: File | null): string | undefined {
  const [address, setAddress] = useState<string>();
  useEffect(() => {
    if (!file) {
      return;
    }
    const made = URL.createObjectURL(file);
    setAddress(made);
    return () => URL.revokeObjectURL(made);
  }, [file]);
  return address;
}

function Preview({ file, onRemove }: { file: File; onRemove: () => void }) {
  const address = useFileAddress(file);
  return (
    <span className="relative">
      {address && (
        // biome-ignore lint/performance/noImgElement: it's a file on this computer.
        <img src={address} alt={file.name} className="size-18 rounded-md object-cover" />
      )}
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${file.name}`}
        className="absolute -top-1.5 -right-1.5 grid size-6 cursor-pointer place-items-center rounded-full bg-ink text-white [&_svg]:size-3.5"
      >
        <Cross />
      </button>
    </span>
  );
}
