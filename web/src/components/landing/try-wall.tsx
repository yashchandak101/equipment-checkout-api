"use client";

import { useState } from "react";
import { Peg, type PegState } from "@/components/board/board";
import type { Shape } from "@/components/board/shapes";

type Hook = { id: string; shape: Shape; name: string; away?: { tag: string; isLate?: boolean } };

const WALL: Hook[] = [
  { id: "CAM-001", shape: "camera", name: "camera" },
  { id: "CAM-002", shape: "camera", name: "camera", away: { tag: "AM" } },
  { id: "CAM-003", shape: "camera", name: "camera" },
  { id: "LEN-001", shape: "lens", name: "lens" },
  { id: "LEN-002", shape: "lens", name: "lens" },
  { id: "LEN-003", shape: "lens", name: "lens", away: { tag: "RG" } },
  { id: "LIG-001", shape: "light", name: "light" },
  { id: "LIG-002", shape: "light", name: "light" },
  { id: "AUD-001", shape: "microphone", name: "microphone" },
  { id: "AUD-002", shape: "microphone", name: "microphone", away: { tag: "PN", isLate: true } },
  { id: "TRI-001", shape: "tripod", name: "tripod" },
  { id: "TRI-002", shape: "tripod", name: "tripod" },
  { id: "LAP-001", shape: "laptop", name: "laptop" },
  { id: "LAP-002", shape: "laptop", name: "laptop", away: { tag: "KS" } },
  { id: "LAP-003", shape: "laptop", name: "laptop" },
  { id: "DRO-001", shape: "drone", name: "drone" },
  { id: "DRO-002", shape: "drone", name: "drone" },
  { id: "SEN-001", shape: "sensor", name: "survey receiver" },
  { id: "TOO-001", shape: "tool", name: "wrench" },
  { id: "TOO-002", shape: "tool", name: "wrench", away: { tag: "DS" } },
  { id: "CAS-001", shape: "case", name: "flight case" },
  { id: "CAS-002", shape: "case", name: "flight case" },
  { id: "VEH-001", shape: "vehicle", name: "van" },
  { id: "VEH-002", shape: "vehicle", name: "van", away: { tag: "FA" } },
];

/** The product in one gesture: take something, and everyone can see that you have it. */
export function TryWall() {
  const [mine, setMine] = useState<ReadonlySet<string>>(new Set());
  const [said, setSaid] = useState("Take something off the wall.");

  function toggle({ id, name }: Hook) {
    const next = new Set(mine);
    if (next.delete(id)) {
      setSaid(`The ${name} is back, and anyone can take it.`);
    } else {
      next.add(id);
      setSaid(`You have the ${name}. Now everyone knows where it is.`);
    }
    setMine(next);
  }

  return (
    <div style={{ "--peg": "clamp(3.25rem, 7vw, 5.25rem)" } as React.CSSProperties}>
      <div className="grid grid-cols-[repeat(auto-fill,var(--peg))] justify-center gap-x-1.5 gap-y-2 lg:justify-start">
        {WALL.map((hook) => (
          <button
            key={hook.id}
            type="button"
            disabled={Boolean(hook.away)}
            aria-pressed={mine.has(hook.id)}
            aria-label={hook.away ? `${hook.name}, out` : `Take the ${hook.name}`}
            onClick={() => toggle(hook)}
            className="cursor-pointer disabled:cursor-default"
          >
            <Peg shape={hook.shape} state={stateOf(hook, mine)}>
              {hook.away?.tag ?? "You"}
            </Peg>
          </button>
        ))}
      </div>
      <p aria-live="polite" className="mt-5 text-center text-enamel/85 lg:text-left">
        {said}
      </p>
    </div>
  );
}

function stateOf({ id, away }: Hook, mine: ReadonlySet<string>): PegState {
  if (away) {
    return away.isLate ? "late" : "out";
  }
  return mine.has(id) ? "mine" : "here";
}
