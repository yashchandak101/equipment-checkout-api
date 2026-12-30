import type { ComponentProps } from "react";

function Icon({ children, ...rest }: ComponentProps<"svg">) {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.75"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...rest}
    >
      {children}
    </svg>
  );
}

export const Cross = () => (
  <Icon>
    <path d="m5 5 10 10M15 5 5 15" />
  </Icon>
);
export const Chevron = () => (
  <Icon width="16" height="16">
    <path d="m6 8 4 4 4-4" />
  </Icon>
);
export const Check = () => (
  <Icon width="16" height="16">
    <path d="m4 10.5 4 4 8-9" />
  </Icon>
);
export const Magnifier = () => (
  <Icon width="18" height="18">
    <circle cx="9" cy="9" r="5.5" />
    <path d="m13.2 13.2 3.8 3.8" />
  </Icon>
);
export const Bars = () => (
  <Icon>
    <path d="M3.5 6h13M3.5 10h13M3.5 14h13" />
  </Icon>
);
export const Dots = () => (
  <Icon fill="currentColor" stroke="none">
    <circle cx="4.5" cy="10" r="1.6" />
    <circle cx="10" cy="10" r="1.6" />
    <circle cx="15.5" cy="10" r="1.6" />
  </Icon>
);

/** The mark: a label with a hole to hang it by. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={className}>
      <path
        fill="var(--color-tape)"
        fillRule="evenodd"
        d="M13 3h6l9 8v15a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3V11zm3 4.5a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"
      />
      <path fill="var(--color-ink)" d="M9 18h14v2.2H9zM9 22.5h9v2.2H9z" />
    </svg>
  );
}
