"use client";

import { type PointerEvent, useRef } from "react";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { BOX, extend, isSignature, pathOf, pointIn, type Stroke } from "@/lib/pen";

export type Signature = { name: string; strokes: Stroke[]; isTyped: boolean };

export const isComplete = ({ name, strokes, isTyped }: Signature) =>
  name.trim() !== "" && (isTyped || isSignature(strokes));

/** What the API wants. A typed one has no lines. */
export const forApi = ({ name, strokes, isTyped }: Signature, fingerprint: string) => ({
  name: name.trim(),
  strokes: isTyped ? [] : strokes,
  fingerprint,
});

type Props = { value: Signature; onChange: (value: Signature) => void };

/** For a finger, a pen or a mouse. And for a keyboard, because not everyone can draw. */
export function SignatureFields({ value, onChange }: Props) {
  return (
    <div className="flex flex-col gap-5">
      <Field label="Name of the person who signs">
        {(control) => (
          <Input
            {...control}
            required
            maxLength={120}
            autoComplete="off"
            value={value.name}
            onChange={(event) => onChange({ ...value, name: event.target.value })}
          />
        )}
      </Field>
      {!value.isTyped && (
        <Pad strokes={value.strokes} onChange={(strokes) => onChange({ ...value, strokes })} />
      )}
      <Checkbox
        checked={value.isTyped}
        onChange={(event) => onChange({ ...value, isTyped: event.target.checked })}
        label="Sign with the typed name instead of drawing"
      />
    </div>
  );
}

type PadProps = { strokes: Stroke[]; onChange: (strokes: Stroke[]) => void };

function Pad({ strokes, onChange }: PadProps) {
  // Movements arrive faster than React draws, so the newest lines are in here.
  const current = useRef(strokes);
  const isDrawing = useRef(false);

  function show(next: Stroke[]) {
    current.current = next;
    onChange(next);
  }
  function start(event: PointerEvent<SVGSVGElement>) {
    event.currentTarget.setPointerCapture(event.pointerId);
    isDrawing.current = true;
    const area = event.currentTarget.getBoundingClientRect();
    show([...current.current, pointIn(area, event.clientX, event.clientY)]);
  }
  function move(event: PointerEvent<SVGSVGElement>) {
    if (!isDrawing.current) {
      return;
    }
    const area = event.currentTarget.getBoundingClientRect();
    const before = current.current.at(-1) ?? [];
    let line = before;
    // A fast finger is in several places between two drawings of the screen.
    for (const point of event.nativeEvent.getCoalescedEvents?.() ?? [event.nativeEvent]) {
      line = extend(line, pointIn(area, point.clientX, point.clientY));
    }
    if (line !== before) {
      show([...current.current.slice(0, -1), line]);
    }
  }
  const stop = () => {
    isDrawing.current = false;
  };

  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-4">
        <span className="font-semibold" id="signature-pad">
          Signature
        </span>
        {strokes.length > 0 && (
          <button
            type="button"
            onClick={() => show([])}
            className="cursor-pointer text-xs font-semibold underline underline-offset-3"
          >
            Start again
          </button>
        )}
      </div>
      <div className="relative rounded-md bg-white ring-1 ring-[#8fa49d] ring-inset">
        <Lines
          strokes={strokes}
          label="Draw your signature here"
          className="block w-full cursor-crosshair touch-none"
          onPointerDown={start}
          onPointerMove={move}
          onPointerUp={stop}
          onPointerCancel={stop}
        />
        {strokes.length === 0 && (
          <p
            aria-hidden="true"
            className="pointer-events-none absolute inset-x-6 bottom-[22%] border-t border-[#c9d6d1] pt-1.5 text-xs text-soft"
          >
            Sign above this line, with a finger or the mouse
          </p>
        )}
      </div>
    </div>
  );
}

type LinesProps = React.ComponentProps<"svg"> & { strokes: Stroke[]; label: string };

/** A signature, as it was drawn. */
export function Lines({ strokes, label, ...rest }: LinesProps) {
  return (
    <svg viewBox={`0 0 ${BOX.width} ${BOX.height}`} role="img" aria-label={label} {...rest}>
      {strokes.map((stroke, index) => (
        <path
          // biome-ignore lint/suspicious/noArrayIndexKey: lines are only added at the end.
          key={index}
          d={pathOf(stroke)}
          fill="none"
          stroke="#14312d"
          strokeWidth="5"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      ))}
    </svg>
  );
}
