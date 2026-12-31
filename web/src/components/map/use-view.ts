"use client";

import { type RefObject, useCallback, useEffect, useRef, useState } from "react";
import { moveBy, type Point, type Size, type View, zoomAt } from "@/lib/map";

/** How far a finger can slip and still mean a click. */
const SLIP = 5;
const STILL_AFTER = 150;
const STEP = 80;

/** The size of an element, also after the window changes. Nothing before the first measurement. */
export function useSize(box: RefObject<HTMLElement | null>): Size {
  const [size, setSize] = useState<Size>({ width: 0, height: 0 });
  useEffect(() => {
    const element = box.current;
    if (!element) {
      return;
    }
    const measure = () => setSize({ width: element.clientWidth, height: element.clientHeight });
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    measure();
    return () => observer.disconnect();
  }, [box]);
  return size;
}

/**
 * Which part of the world is on the screen. While someone moves it, `isMoving` is true, and then
 * the things on the map have to follow at once instead of gliding there.
 */
export function useView() {
  const [view, setView] = useState<View | null>(null);
  const [isMoving, setIsMoving] = useState(false);
  /** Until someone moves the map, it follows what's on it. */
  const [isTouched, setIsTouched] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);

  const change = useCallback((next: (view: View) => View) => {
    setView((view) => view && next(view));
    setIsTouched(true);
    setIsMoving(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setIsMoving(false), STILL_AFTER);
  }, []);
  return { view, isMoving, isTouched, follow: setView, change };
}

type Change = (next: (view: View) => View) => void;

/** One finger moves the map, two fingers zoom, and so does a mouse wheel. */
export function useHands(box: RefObject<HTMLElement | null>, size: Size, change: Change) {
  useEffect(() => {
    const element = box.current;
    if (!element || size.width === 0) {
      return;
    }
    const fingers = new Map<number, Point>();
    let started: Point | null = null;

    const pointOf = (event: MouseEvent): Point => {
      const { left, top } = element.getBoundingClientRect();
      return { x: event.clientX - left, y: event.clientY - top };
    };
    /** The middle of all fingers, and how far apart they are. */
    const grip = () => {
      const [a, b] = [...fingers.values()];
      if (!a || !b) {
        return { middle: a ?? { x: 0, y: 0 }, spread: 0 };
      }
      const middle = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      return { middle, spread: Math.hypot(a.x - b.x, a.y - b.y) };
    };

    const down = (event: PointerEvent) => {
      if (event.button !== 0) {
        return;
      }
      fingers.set(event.pointerId, pointOf(event));
      started ??= pointOf(event);
    };
    const move = (event: PointerEvent) => {
      const point = pointOf(event);
      if (!fingers.has(event.pointerId) || !started) {
        return;
      }
      if (Math.hypot(point.x - started.x, point.y - started.y) < SLIP && fingers.size === 1) {
        return;
      }
      // From here on it's no click any more, so the map gets every event, also outside of it.
      element.setPointerCapture(event.pointerId);
      const before = grip();
      fingers.set(event.pointerId, point);
      const after = grip();
      const moved = { x: after.middle.x - before.middle.x, y: after.middle.y - before.middle.y };
      const steps = before.spread > 0 ? Math.log2(after.spread / before.spread) : 0;
      change((view) => zoomAt(moveBy(view, moved), steps, after.middle, size));
    };
    const up = (event: PointerEvent) => {
      fingers.delete(event.pointerId);
      if (fingers.size === 0) {
        started = null;
      }
    };
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      // A wheel says lines, a trackpad says pixels.
      const pixels = event.deltaMode === 1 ? event.deltaY * 30 : event.deltaY;
      const steps = Math.min(Math.max(-pixels / (event.ctrlKey ? 60 : 300), -1), 1);
      change((view) => zoomAt(view, steps, pointOf(event), size));
    };
    const key = (event: KeyboardEvent) => {
      const next = event.target === element && KEYS[event.key];
      if (next) {
        event.preventDefault();
        change((view) => next(view, size));
      }
    };
    element.addEventListener("pointerdown", down);
    element.addEventListener("pointermove", move);
    element.addEventListener("pointerup", up);
    element.addEventListener("pointercancel", up);
    element.addEventListener("wheel", wheel, { passive: false });
    element.addEventListener("keydown", key);
    return () => {
      element.removeEventListener("pointerdown", down);
      element.removeEventListener("pointermove", move);
      element.removeEventListener("pointerup", up);
      element.removeEventListener("pointercancel", up);
      element.removeEventListener("wheel", wheel);
      element.removeEventListener("keydown", key);
    };
  }, [box, size, change]);
}

export function zoomBy(steps: number) {
  return (view: View, size: Size) =>
    zoomAt(view, steps, { x: size.width / 2, y: size.height / 2 }, size);
}

const KEYS: Record<string, (view: View, size: Size) => View> = {
  ArrowUp: (view) => moveBy(view, { x: 0, y: STEP }),
  ArrowDown: (view) => moveBy(view, { x: 0, y: -STEP }),
  ArrowLeft: (view) => moveBy(view, { x: STEP, y: 0 }),
  ArrowRight: (view) => moveBy(view, { x: -STEP, y: 0 }),
  "+": zoomBy(1),
  "=": zoomBy(1),
  "-": zoomBy(-1),
};
