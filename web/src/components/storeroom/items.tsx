import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { DoubleSide, type InstancedMesh, Object3D } from "three";
import { type Item, type PegState, tagText } from "@/components/board/board";
import type { Shape } from "@/components/board/shapes";
import { type Hook, hookOnBoard, inTheRoom, type Rack, THICKNESS } from "@/lib/storeroom";
import { shadowOf, thingOf } from "./shapes";
import { COLORS, tag } from "./textures";

export type Hung = { item: Item; state: PegState; shape: Shape; rack: Rack; hook: Hook };

/** How long it takes until something is on its hook, or gone. */
const SECONDS = 0.45;

/** Shared by everything that belongs to items, so a tag comes when its item goes. */
type Motion = {
  /** 1 on its hook, and 0 when it's gone. In between, it's on its way. */
  share: Map<number, number>;
  draw: Set<() => void>;
};

type Props = {
  hung: Hung[];
  /** The one that someone is about to hang somewhere else. */
  heldId: number | null;
  isStill: boolean;
};

/** The items don't notice the pointer. The boards behind them do that, see rack.tsx. */
export function Items({ hung, heldId, isStill }: Props) {
  const invalidate = useThree((state) => state.invalidate);
  const motion = useMemo<Motion>(() => ({ share: new Map(), draw: new Set() }), []);
  const shapes = useMemo(() => Map.groupBy(hung, ({ shape }) => shape), [hung]);
  const tags = useMemo(() => {
    const out = hung.filter(({ state }) => state !== "here");
    return Map.groupBy(out, ({ item, state }) => `${state} ${tagText(item, state)}`);
  }, [hung]);
  const goalOf = ({ state, item }: Hung) => (state === "here" && item.id !== heldId ? 1 : 0);

  useLayoutEffect(() => {
    for (const one of hung) {
      if (isStill || !motion.share.has(one.item.id)) {
        motion.share.set(one.item.id, goalOf(one));
      }
    }
    for (const draw of motion.draw) {
      draw();
    }
    invalidate();
  });

  useFrame((_, seconds) => {
    const step = Math.min(seconds, 0.05) / SECONDS;
    let isMoving = false;
    for (const one of hung) {
      const now = motion.share.get(one.item.id) ?? 1;
      const goal = goalOf(one);
      if (now !== goal) {
        const next = goal > now ? Math.min(now + step, 1) : Math.max(now - step, 0);
        motion.share.set(one.item.id, next);
        isMoving = true;
      }
    }
    if (isMoving) {
      for (const draw of motion.draw) {
        draw();
      }
      invalidate();
    }
  });

  return (
    <>
      {[...shapes].map(([shape, some]) => (
        <Things key={shape} shape={shape} hung={some} motion={motion} />
      ))}
      {[...tags].map(([key, some]) => (
        <Tags key={key} hung={some} motion={motion} />
      ))}
    </>
  );
}

type Where = { front: number; lower?: number; size: number };

/** Puts many copies of the same thing in front of their hooks. */
function useCopies(hung: Hung[], motion: Motion, where: (share: number) => Where) {
  const mesh = useRef<InstancedMesh>(null);
  useLayoutEffect(() => {
    const place = new Object3D();
    function draw() {
      if (!mesh.current) {
        return;
      }
      for (const [index, { item, rack, hook }] of hung.entries()) {
        const { front, lower = 0, size } = where(motion.share.get(item.id) ?? 1);
        const on = hookOnBoard(rack, hook);
        const at = inTheRoom(rack, { x: on.x, y: on.y - lower }, THICKNESS / 2 + front);
        place.position.set(at.x, at.y, at.z);
        place.rotation.set(0, (rack.turned * Math.PI) / 180, 0);
        // Without any size there'd be no way back for the numbers inside.
        place.scale.setScalar(Math.max(size, 0.0001));
        place.updateMatrix();
        mesh.current.setMatrixAt(index, place.matrix);
      }
      mesh.current.instanceMatrix.needsUpdate = true;
      // It isn't drawn if it seems to be outside of the picture.
      mesh.current.computeBoundingSphere();
    }
    motion.draw.add(draw);
    return () => {
      motion.draw.delete(draw);
    };
  });
  return mesh;
}

type ThingsProps = { shape: Shape; hung: Hung[]; motion: Motion };

/**
 * All items with the same shape. The graphics card draws them in one go, so a thousand cameras
 * cost about as much as one.
 */
function Things({ shape, hung, motion }: ThingsProps) {
  const thing = useMemo(() => thingOf(shape), [shape]);
  const shadow = useMemo(() => shadowOf(shape), [shape]);
  useEffect(() => () => thing.dispose(), [thing]);
  useEffect(() => () => shadow.dispose(), [shadow]);
  // It comes towards you while it leaves.
  const things = useCopies(hung, motion, (share) => ({
    front: 0.01 + (1 - share) * 0.5,
    size: share,
  }));
  const shadows = useCopies(hung, motion, () => ({ front: 0.002, size: 1 }));
  return (
    // A mesh can't grow, so a new number of items needs a new one.
    <group key={hung.length}>
      <instancedMesh
        ref={things}
        args={[thing, undefined, hung.length]}
        castShadow
        receiveShadow
        raycast={() => null}
      >
        <meshStandardMaterial color={COLORS.enamel} roughness={0.5} />
      </instancedMesh>
      <instancedMesh
        ref={shadows}
        args={[shadow, undefined, hung.length]}
        receiveShadow
        raycast={() => null}
      >
        <meshStandardMaterial color={COLORS.shadow} roughness={1} side={DoubleSide} />
      </instancedMesh>
    </group>
  );
}

/** Who has it. The same words are on the board, so there's one picture for each. */
function Tags({ hung, motion }: { hung: Hung[]; motion: Motion }) {
  const [first] = hung;
  const text = first ? tagText(first.item, first.state) : "";
  const state = first?.state ?? "out";
  const { texture, shape } = useMemo(() => tag(text, state), [text, state]);
  useEffect(() => () => texture.dispose(), [texture]);
  const mesh = useCopies(hung, motion, (share) => ({ front: 0.016, lower: 0.09, size: 1 - share }));
  return (
    <instancedMesh
      key={hung.length}
      ref={mesh}
      args={[undefined, undefined, hung.length]}
      castShadow
      raycast={() => null}
    >
      <planeGeometry args={[0.13 * shape, 0.13]} />
      <meshBasicMaterial map={texture} side={DoubleSide} />
    </instancedMesh>
  );
}
