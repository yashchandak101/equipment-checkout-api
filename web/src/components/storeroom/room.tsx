"use client";

import { Canvas } from "@react-three/fiber";
import type { Hook, Look, Rack } from "@/lib/storeroom";
import { Walk } from "./camera";
import { type Hung, Items } from "./items";
import { Mark, RackBoard } from "./rack";
import { COLORS } from "./textures";

/** From the top to the bottom of the picture, in degrees. */
export const VIEW_ANGLE = 38;

type Props = {
  label: string;
  racks: Rack[];
  hung: Hung[];
  look: Look;
  /** For people who asked for less movement. */
  isStill: boolean;
  heldId: number | null;
  marked: Hook | null;
  chosenRack: number | null;
  onHook: (hook: Hook | null, event?: PointerEvent) => void;
  onPress: (hook: Hook) => void;
  onSign?: (rack: Rack) => void;
  onLost: () => void;
};

/** This file and what it needs is as large as the rest of the app, so it's only loaded here. */
export default function Room(props: Props) {
  const { racks, hung, marked, look, isStill, heldId } = props;
  const reach = Math.max(6, ...racks.map(({ x, z }) => Math.hypot(x, z) + 4));
  const markedRack = racks.find(({ id }) => id === marked?.rack);
  return (
    <Canvas
      // It only draws when something has changed. A page that's just open costs no battery.
      frameloop="demand"
      shadows="percentage"
      // Colors stay what they are, instead of looking like a photo.
      flat
      dpr={[1, 2]}
      camera={{ fov: VIEW_ANGLE, near: 0.1, far: 250 }}
      onCreated={({ gl }) => {
        const canvas = gl.domElement;
        canvas.tabIndex = 0;
        canvas.setAttribute("role", "img");
        canvas.setAttribute("aria-label", props.label);
        canvas.addEventListener("webglcontextlost", props.onLost, { once: true });
      }}
    >
      <color attach="background" args={[COLORS.air]} />
      <fog attach="fog" args={[COLORS.air, reach * 2.5, reach * 8]} />
      <hemisphereLight args={["#ffffff", "#c3d3cc", 2.1]} />
      <directionalLight
        // From the door, so the walls on both sides get as much of it.
        position={[reach * 0.08, reach * 0.7 + 3, reach * 1.3]}
        intensity={1.6}
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0004}
        shadow-camera-left={-reach}
        shadow-camera-right={reach}
        shadow-camera-top={reach}
        shadow-camera-bottom={-reach}
        shadow-camera-far={reach * 4 + 10}
      />
      <mesh rotation-x={-Math.PI / 2} receiveShadow raycast={() => null}>
        <planeGeometry args={[600, 600]} />
        <meshStandardMaterial color={COLORS.floor} roughness={0.95} />
      </mesh>
      {racks.map((rack) => (
        <RackBoard
          key={rack.id}
          rack={rack}
          isChosen={rack.id === props.chosenRack}
          onHook={props.onHook}
          onPress={props.onPress}
          onSign={props.onSign && (() => props.onSign?.(rack))}
        />
      ))}
      <Items hung={hung} heldId={heldId} isStill={isStill} />
      {marked && markedRack && <Mark rack={markedRack} hook={marked} />}
      <Walk look={look} isStill={isStill} />
    </Canvas>
  );
}
