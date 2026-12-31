import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import { type PerspectiveCamera, Vector3 } from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { Look } from "@/lib/storeroom";

const SECONDS = 0.8;

type Props = {
  /** Walks there whenever this changes. */
  look: Look;
  isStill: boolean;
};

/** Drag to look around, scroll or pinch to come closer, and move with the arrow keys. */
export function Walk({ look, isStill }: Props) {
  const camera = useThree((state) => state.camera as PerspectiveCamera);
  const canvas = useThree((state) => state.gl.domElement);
  const invalidate = useThree((state) => state.invalidate);
  const walk = useRef<{ from: Vector3; at: Vector3; toFrom: Vector3; toAt: Vector3; t: number }>(
    null,
  );
  const isFirst = useRef(true);

  const controls = useMemo(() => new OrbitControls(camera), [camera]);
  useEffect(() => {
    controls.connect(canvas);
    controls.listenToKeyEvents(canvas);
    controls.enableDamping = true;
    controls.dampingFactor = 0.12;
    controls.minDistance = 0.8;
    controls.maxDistance = 60;
    // Nobody looks up through the floor.
    controls.maxPolarAngle = Math.PI * 0.495;
    const redraw = () => invalidate();
    // Whoever takes the camera has it.
    const stop = () => {
      walk.current = null;
    };
    controls.addEventListener("change", redraw);
    controls.addEventListener("start", stop);
    return () => {
      controls.removeEventListener("change", redraw);
      controls.removeEventListener("start", stop);
      controls.dispose();
    };
  }, [controls, canvas, invalidate]);

  useEffect(() => {
    const [toFrom, toAt] = [toVector(look.from), toVector(look.at)];
    if (isFirst.current || isStill) {
      isFirst.current = false;
      camera.position.copy(toFrom);
      controls.target.copy(toAt);
      controls.update();
    } else {
      const [from, at] = [camera.position.clone(), controls.target.clone()];
      walk.current = { from, at, toFrom, toAt, t: 0 };
    }
    invalidate();
  }, [look, camera, controls, invalidate, isStill]);

  useFrame((_, seconds) => {
    const now = walk.current;
    if (now) {
      // The first frame after a pause can be very long.
      now.t = Math.min(now.t + Math.min(seconds, 0.05) / SECONDS, 1);
      const eased = 1 - (1 - now.t) ** 3;
      camera.position.lerpVectors(now.from, now.toFrom, eased);
      controls.target.lerpVectors(now.at, now.toAt, eased);
      if (now.t === 1) {
        walk.current = null;
      }
      invalidate();
    }
    controls.update();
  });
  return null;
}

const toVector = ({ x, y, z }: Look["at"]) => new Vector3(x, y, z);
