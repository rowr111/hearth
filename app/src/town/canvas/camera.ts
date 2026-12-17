// The town's camera, on a phone-sized screen: rather than the whole town shrunk to
// fit, a window onto it as wide as the page, with the town drawn closer inside it.
// It follows the resident, gliding as it goes (see glide), until the town is
// dragged (panBy); from then it stays where it was left until it is asked to follow
// again. A pinch zooms it a level at a time (see pinched), about the point between
// the fingers, or, while it follows, about the resident. Its zoom levels are whole
// numbers of the screen's own pixels to each of the town's, so the town's pixels
// stay crisp squares (see zooms), and the part shown never goes past the town's
// edges (see shownPart).

export type Point = { x: number; y: number };
export type Size = { width: number; height: number };

// A phone-sized screen, as the stylesheet has it (see its end): there, the town is
// seen through the camera.
export const NARROW = "(max-width: 40rem)";
// The camera's window onto the town is at most this much of the window's height.
export const WINDOW_DOWN = 0.55;
// The closest the camera comes, and where it starts, in the page's pixels to each of
// the town's (as near as whole screen pixels allow).
const CLOSEST = 2;
const STARTS = 4 / 3;
// How long the camera takes to glide most of the way to what it follows, in
// milliseconds; nearer than THERE (in the town's pixels), it is there.
const GLIDE_MS = 250;
const THERE = 0.25;
// What it follows moving less than this, in the town's pixels, does not move it, so
// a sleeper's bobbing z's leave it still.
const STIRS = 1.5;

// The zoom levels for a screen with `ratio` of its pixels to each of the page's, for
// a view `wide` town pixels across, in a window `across` page pixels wide: from the
// largest at which all of the view's width shows (at least 1), up to about CLOSEST;
// and the level it starts at, about STARTS.
export function zooms(
  ratio: number,
  wide: number,
  across: number,
): { levels: number[]; start: number } {
  const whole = Math.max(1, Math.floor((across * ratio) / wide));
  const closest = Math.max(whole, Math.round(CLOSEST * ratio));
  const levels = Array.from(
    { length: closest - whole + 1 },
    (_, i) => whole + i,
  );
  const start = Math.min(closest, Math.max(whole, Math.round(STARTS * ratio)));
  return { levels, start };
}

// The level in `levels` nearest to `wanted`, in proportion: twice as close is as
// far from it as half as close.
export function nearest(levels: readonly number[], wanted: number): number {
  const off = (level: number) => Math.abs(Math.log(level / wanted));
  return levels.reduce((best, level) =>
    off(level) < off(best) ? level : best,
  );
}

// The zoom a pinch reaches: begun at zoom `from` with the fingers `began` apart, and
// now `apart`, the level nearest to `from` grown as much as the gap between them.
export function pinched(
  levels: readonly number[],
  from: number,
  began: number,
  apart: number,
): number {
  return nearest(levels, (from * apart) / began);
}

// Where the camera's window starts on the view drawn at `zoom`, in the screen's
// pixels, for a window `shown` big (in the screen's pixels) around `center` (in the
// town's pixels) on a view `view` big (in the town's pixels): centered on it as
// nearly as the view's edges allow, never past them, in whole screen pixels.
export function shownPart(
  center: Point,
  zoom: number,
  view: Size,
  shown: Size,
): Point {
  return {
    x: along(center.x, zoom, view.width, shown.width),
    y: along(center.y, zoom, view.height, shown.height),
  };
}

function along(center: number, zoom: number, length: number, shown: number) {
  const most = Math.max(0, length * zoom - shown);
  return Math.min(most, Math.max(0, Math.round(center * zoom - shown / 2)));
}

// Where the camera is after gliding `elapsed` milliseconds from `from` toward `to`:
// most of the way in about GLIDE_MS, easing in rather than jumping, and there once
// it is nearly there.
export function glide(from: Point, to: Point, elapsed: number): Point {
  if (Math.abs(to.x - from.x) < THERE && Math.abs(to.y - from.y) < THERE) {
    return to;
  }
  const part = 1 - Math.exp(-elapsed / GLIDE_MS);
  return {
    x: from.x + (to.x - from.x) * part,
    y: from.y + (to.y - from.y) * part,
  };
}

export class Camera {
  // The zoom, in the screen's pixels to each of the town's: 0 until it is first
  // fitted to a screen (see fit).
  zoom = 0;
  // Whether it follows the resident; and whether it holds still meanwhile, as it
  // does while a card is open beside something.
  following = true;
  held = false;
  // Where it looks, in the town's pixels: null until it is first shown something.
  private center: Point | null = null;
  // What it follows, as it last moved enough to count (see STIRS).
  private aim: Point | null = null;
  // Whether it goes straight to what it follows, not gliding: at first, and when
  // it is asked to follow again.
  private jump = true;
  private levels: number[] = [];
  private ratio = 1;
  // The window, and where it started last (see look), in the screen's pixels.
  private shown: Size = { width: 0, height: 0 };
  private offset: Point = { x: 0, y: 0 };
  private last: number | null = null;

  // The zoom levels it has.
  get zoomLevels(): readonly number[] {
    return this.levels;
  }

  // Fit it to the screen and the view (see zooms): it keeps its zoom while that is
  // still one of the levels, the nearest one if not, and starts at the usual one.
  fit(ratio: number, wide: number, across: number) {
    const { levels, start } = zooms(ratio, wide, across);
    this.levels = levels;
    if (this.zoom === 0 || ratio !== this.ratio) {
      this.zoom = start;
    } else if (!levels.includes(this.zoom)) {
      this.zoom = nearest(levels, this.zoom);
    }
    this.ratio = ratio;
  }

  // Where its window, `shown` big in the screen's pixels, starts at `time` on a view
  // `view` big in the town's pixels: while it follows, and is not held, it glides
  // toward `target`, in the town's pixels (or goes straight there; see jump).
  look(time: number, target: Point, view: Size, shown: Size): Point {
    const elapsed = this.last === null ? 0 : time - this.last;
    this.last = time;
    const aim = this.aim;
    if (
      aim === null ||
      Math.abs(target.x - aim.x) > STIRS ||
      Math.abs(target.y - aim.y) > STIRS
    ) {
      this.aim = target;
    }
    const to = this.aim ?? target;
    if (this.center === null || (this.following && this.jump)) {
      this.center = to;
      this.jump = false;
    } else if (this.following && !this.held) {
      this.center = glide(this.center, to, elapsed);
    }
    this.center = this.kept(this.center, view, shown);
    this.shown = shown;
    this.offset = shownPart(this.center, this.zoom, view, shown);
    return this.offset;
  }

  // Dragged `dx` and `dy` in the page's pixels: the town moves with the finger, and
  // the camera stops following.
  panBy(dx: number, dy: number) {
    if (this.center === null || this.zoom === 0) {
      return;
    }
    this.following = false;
    const step = this.zoom / this.ratio;
    this.center = {
      x: this.center.x - dx / step,
      y: this.center.y - dy / step,
    };
  }

  // Zoomed to `level`, keeping what is at `point` (in the page's pixels, in the
  // window) where it is; or, while it follows, still on what it follows.
  zoomAbout(level: number, point: Point) {
    const center = this.center;
    if (center === null || this.zoom === 0 || level === this.zoom) {
      return;
    }
    if (!this.following) {
      // The town's pixel under the point stays under it.
      const under = {
        x: (this.offset.x + point.x * this.ratio) / this.zoom,
        y: (this.offset.y + point.y * this.ratio) / this.zoom,
      };
      this.center = {
        x:
          (under.x * level - point.x * this.ratio + this.shown.width / 2) /
          level,
        y:
          (under.y * level - point.y * this.ratio + this.shown.height / 2) /
          level,
      };
    }
    this.zoom = level;
  }

  // Follow the resident again, going straight to it.
  follow() {
    this.following = true;
    this.jump = true;
    this.aim = null;
  }

  // `center`, kept where the window around it stays on the view: so dragged past an
  // edge, the town moves back at once when dragged the other way.
  private kept(center: Point, view: Size, shown: Size): Point {
    const keep = (at: number, length: number, window: number) => {
      const half = window / this.zoom / 2;
      return half * 2 >= length
        ? length / 2
        : Math.min(length - half, Math.max(half, at));
    };
    return {
      x: keep(center.x, view.width, shown.width),
      y: keep(center.y, view.height, shown.height),
    };
  }
}
