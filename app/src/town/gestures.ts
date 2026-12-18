// Dragging and pinching the town on a phone, through its camera: one finger (or the
// mouse) drags it, and two zoom it about the point between them.

import { type PointerEvent, useRef } from "react";
import { type Camera, type Point, pinched } from "./canvas/camera";

// How far a press moves, in pixels, before it drags rather than clicks.
const DRAGS_FROM = 6;

// The canvas's pointer handlers, moving the camera `getCamera` gives while
// `narrow` and calling `onDrag` as a drag or pinch moves it; and `wasDrag`, which
// says, once, whether a click ended a drag or pinch, and so is no click.
export function useGestures(
  getCamera: () => Camera | undefined,
  narrow: boolean,
  onDrag: () => void,
) {
  // The fingers down, each where it last moved from; whether they dragged or
  // pinched; and where a pinch began.
  const touches = useRef(new Map<number, Point>());
  const dragged = useRef(false);
  const pinch = useRef<{ apart: number; zoom: number } | null>(null);

  function pressed(event: PointerEvent<HTMLCanvasElement>) {
    const camera = getCamera();
    if (!narrow || !camera) {
      return;
    }
    if (touches.current.size === 0) {
      dragged.current = false;
    }
    event.currentTarget.setPointerCapture?.(event.pointerId);
    touches.current.set(event.pointerId, {
      x: event.clientX,
      y: event.clientY,
    });
    if (touches.current.size === 2) {
      pinch.current = { apart: apart(touches.current), zoom: camera.zoom };
    }
  }

  function dragging(event: PointerEvent<HTMLCanvasElement>) {
    const camera = getCamera();
    const from = touches.current.get(event.pointerId);
    if (!camera || !from) {
      return;
    }
    const to = { x: event.clientX, y: event.clientY };
    if (touches.current.size === 1) {
      if (
        !dragged.current &&
        Math.hypot(to.x - from.x, to.y - from.y) < DRAGS_FROM
      ) {
        return;
      }
      touches.current.set(event.pointerId, to);
      camera.panBy(to.x - from.x, to.y - from.y);
    } else {
      touches.current.set(event.pointerId, to);
      const began = pinch.current;
      const [one, two] = [...touches.current.values()];
      if (!began?.apart || !one || !two) {
        return;
      }
      const box = event.currentTarget.getBoundingClientRect();
      const level = pinched(
        camera.zoomLevels,
        began.zoom,
        began.apart,
        apart(touches.current),
      );
      camera.zoomAbout(level, {
        x: (one.x + two.x) / 2 - box.left,
        y: (one.y + two.y) / 2 - box.top,
      });
    }
    dragged.current = true;
    onDrag();
  }

  function released(event: PointerEvent<HTMLCanvasElement>) {
    touches.current.delete(event.pointerId);
    if (touches.current.size < 2) {
      pinch.current = null;
    }
  }

  function wasDrag(): boolean {
    const was = dragged.current;
    dragged.current = false;
    return was;
  }

  return { pressed, dragging, released, wasDrag };
}

// How far apart the first two fingers down are (0 with fewer).
function apart(touches: Map<number, Point>): number {
  const [one, two] = [...touches.values()];
  return one && two ? Math.hypot(two.x - one.x, two.y - one.y) : 0;
}
