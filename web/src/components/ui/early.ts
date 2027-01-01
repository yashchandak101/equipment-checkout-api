import { type RefObject, useEffect, useRef } from "react";

type Control = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;

/**
 * On a slow phone, someone can type before this program has arrived. React doesn't notice that, and
 * soon puts the old text back. So this tells it, as if they had typed it only now.
 */
export function useEarlyChanges<T extends Control>(): RefObject<T | null> {
  const control = useRef<T>(null);
  useEffect(() => {
    if (control.current && wasChanged(control.current)) {
      tellReact(control.current);
    }
  }, []);
  return control;
}

/** Pages say what was in a field when the server sent it. */
function wasChanged(control: Control): boolean {
  if (control instanceof HTMLSelectElement) {
    const first = Array.from(control.options).find((option) => option.defaultSelected);
    return first !== undefined && !first.selected;
  }
  return control.value !== control.defaultValue;
}

function tellReact(control: Control): void {
  if (control instanceof HTMLSelectElement) {
    control.dispatchEvent(new Event("change", { bubbles: true }));
    return;
  }
  // React compares the text with what it saw last, and it watches this property to know that. So
  // it sees the old text, and the new one goes in behind its back.
  const typed = control.value;
  control.value = control.defaultValue;
  const plain = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(control), "value");
  plain?.set?.call(control, typed);
  control.dispatchEvent(new Event("input", { bubbles: true }));
}
