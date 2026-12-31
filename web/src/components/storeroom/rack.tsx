import type { ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { DoubleSide } from "three";
import {
  BOTTOM,
  type Hook,
  heightOf,
  hookAt,
  hookOnBoard,
  type Rack,
  SIGN,
  THICKNESS,
  widthOf,
} from "@/lib/storeroom";
import { COLORS, label, pegboard } from "./textures";

type Props = {
  rack: Rack;
  isChosen: boolean;
  onHook: (hook: Hook | null, event?: PointerEvent) => void;
  onPress: (hook: Hook) => void;
  onSign: (() => void) | undefined;
};

/** A click, and not the end of looking around. */
const isClick = (event: ThreeEvent<MouseEvent>) => event.delta < 6;

export function RackBoard({ rack, isChosen, onHook, onPress, onSign }: Props) {
  const { rows, columns, name } = rack;
  const [width, height] = [widthOf(rack), heightOf(rack)];
  const holes = useMemo(() => pegboard({ rows, columns }), [rows, columns]);
  const sign = useMemo(() => label(name), [name]);
  useEffect(() => () => holes.dispose(), [holes]);
  useEffect(() => () => sign.texture.dispose(), [sign]);

  function hookUnder(event: ThreeEvent<PointerEvent | MouseEvent>): Hook | null {
    event.stopPropagation();
    const { x, y, z } = event.object.worldToLocal(event.point.clone());
    // Nothing hangs on the back.
    return z > 0 ? hookAt(rack, x, y + BOTTOM + height / 2) : null;
  }
  const signWidth = SIGN * sign.shape;

  return (
    <group position={[rack.x, 0, rack.z]} rotation-y={(rack.turned * Math.PI) / 180}>
      {/* biome-ignore lint/a11y/noStaticElementInteractions: not HTML. The list has it for keyboards. */}
      <mesh
        position={[0, BOTTOM + height / 2, 0]}
        castShadow
        receiveShadow
        onPointerMove={(event) => onHook(hookUnder(event), event.nativeEvent)}
        onPointerOut={() => onHook(null)}
        onClick={(event) => {
          const hook = hookUnder(event);
          if (hook && isClick(event)) {
            onPress(hook);
          }
        }}
      >
        <boxGeometry args={[width, height, THICKNESS]} />
        {["right", "left", "top", "bottom", "front", "back"].map((side, index) => (
          <meshStandardMaterial
            key={side}
            attach={`material-${index}`}
            color={index < 4 ? COLORS.shadow : "white"}
            map={index < 4 ? null : holes}
            roughness={0.75}
          />
        ))}
      </mesh>
      {[-1, 1].map((side) => (
        <group key={side} position={[side * (width / 2 + 0.03), 0, 0]}>
          <mesh position={[0, (BOTTOM + height) / 2, 0]} castShadow>
            <boxGeometry args={[0.06, BOTTOM + height, 0.07]} />
            <meshStandardMaterial color={COLORS.shadow} roughness={0.6} />
          </mesh>
          <mesh position={[0, 0.03, 0]} castShadow>
            <boxGeometry args={[0.07, 0.06, 0.62]} />
            <meshStandardMaterial color={COLORS.shadow} roughness={0.6} />
          </mesh>
        </group>
      ))}
      {[0, Math.PI].map((turn) => (
        // biome-ignore lint/a11y/noStaticElementInteractions: the same, see above.
        <mesh
          key={turn}
          position={[
            (signWidth - width) / 2,
            BOTTOM + height + SIGN / 2 + 0.03,
            turn ? -0.004 : 0.004,
          ]}
          rotation-y={turn}
          onClick={(event) => {
            if (onSign && isClick(event)) {
              event.stopPropagation();
              onSign();
            }
          }}
        >
          <planeGeometry args={[signWidth, SIGN]} />
          <meshBasicMaterial map={sign.texture} />
        </mesh>
      ))}
      {isChosen && (
        <mesh position={[0, 0.012, 0]} rotation-x={-Math.PI / 2}>
          <planeGeometry args={[width + 0.5, 1]} />
          <meshBasicMaterial color={COLORS.tape} />
        </mesh>
      )}
    </group>
  );
}

/** A yellow frame around one hook. */
export function Mark({ rack, hook }: { rack: Rack; hook: Hook }) {
  const { x, y } = hookOnBoard(rack, hook);
  return (
    <group position={[rack.x, 0, rack.z]} rotation-y={(rack.turned * Math.PI) / 180}>
      {/* A ring with four corners is a frame. */}
      <mesh position={[x, y, THICKNESS / 2 + 0.006]} raycast={() => null}>
        <ringGeometry args={[0.374, 0.416, 4, 1, Math.PI / 4]} />
        <meshBasicMaterial color={COLORS.tape} side={DoubleSide} />
      </mesh>
    </group>
  );
}
