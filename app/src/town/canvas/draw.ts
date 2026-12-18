// Drawing the town on its canvas, a frame at a time, as scene works out what shows:
// the tiles, the bigger things over them and the paintings in the gallery's frames;
// the resident, with a thought bubble for a moment after it chooses; the hints' "?"
// marks; then the weather and the hour's light, which reach a room only through its
// windows, softer, a lit lamp glowing there when it is low.
//
// Pixels are drawn crisp, at the largest whole-number scale (in the screen's own
// pixels) at which the town and what goes around it fit the window, and only when
// something shown has changed. On a phone-sized screen the town is seen through a
// camera instead (see camera), all of it shifted by where the camera's window
// starts, so it moves together as the town is dragged.

import { Camera, NARROW, type Point, type Size, WINDOW_DOWN } from "./camera";
import { drawGlow, drawLight, drawLitWindows, INSIDE_LIGHT } from "./light";
import { type Pictures, SHADE_ALPHA, SHADE_COLOR } from "./pictures";
import { frameContents, framesOf, roomOf, type Shown, shownAs } from "./scene";
import type { Pen, Placed, TownMap, TownState } from "./types";
import { block, drawFlash, drawWeather, WEATHER_STEP_MS } from "./weather";

// How much room the frame takes around the town, across, in the page's pixels.
const FRAME_ROOM = 24;
// The size of one of the town's pixels in the page's pixels, as the town was last
// fitted to the window, set on its stage for what grows and shrinks with it (its
// needs along the top; see the stylesheet).
const TOWN_PIXEL = "--town-pixel";
// How long the thought bubble shows after a choice, and how far right of the
// resident it sits, in the town's pixels (it sits a tile above it).
export const BUBBLE_MS = 3000;
const BUBBLE_SHIFT = 8;
// How long the view takes to fade from the town into a room, or back.
const FADE_MS = 300;
// The glass of a window, in the window tile's own pixels: from [left, top] to
// [right, bottom], inclusive.
const GLASS = [6, 5, 25, 23] as const;
// The resident casts a shadow, drawn under its feet while it stands, walks or sits:
// an oval so many town pixels from its frame's left and top, so wide and so high.
const FOOT_SHADOW = { x: 18, y: 29, wide: 11, high: 2 };
// Where a gallery frame's canvas is in its picture, in the town's pixels: its top
// left, and how far it is across and down (see art/objects.txt).
const PAINTING = { left: 12, top: 14, size: 40 };
// How long a painting that failed to load waits to be asked for again, in ms.
const PAINTING_RETRY_MS = 5000;

// The view last drawn, its scale and the screen's ratio, and where the canvas starts
// on it, in the screen's pixels (none but through the camera), so a click can be
// found on it (see clickableAt).
export type DrawnView = {
  view: TownMap;
  scale: number;
  ratio: number;
  offset: Point;
};

// The largest whole-number scale, at least 1, at which a picture `width` by `height`
// of its pixels fits `room`, in the page's pixels (`ratio` of the screen's to each
// of them, the scale counted in the screen's): across, it alone; down, with what
// goes `around` it at that scale, in the page's pixels, as that may grow with it.
export function largestFit(
  width: number,
  height: number,
  ratio: number,
  room: { across: number; down: number },
  around: (scale: number) => number,
): number {
  const widest = Math.floor((room.across * ratio) / width);
  for (let scale = widest; scale > 1; scale--) {
    if ((height * scale) / ratio + around(scale) <= room.down) {
      return scale;
    }
  }
  return 1;
}

export class TownDrawing {
  private readonly pen: Pen;
  // The view drawn without the resident; what it was drawn for (the view, scale,
  // ratio and paintings hung); and the pictures standing in for its objects then.
  private ground: HTMLCanvasElement | null = null;
  private groundKey = "";
  private groundShown: Record<string, string> = {};
  // The pictures hanging in the gallery's frames, by address, each loaded once (one
  // that failed, again after a while).
  private readonly paintings = new Map<string, HTMLImageElement>();
  // The canvas's size and the screen's ratio it was last shown at (see sizeCanvas).
  private sizedFor = "";
  // What the last frame drawn showed, so one that would show the same is not drawn.
  private drawnKey = "";
  // Which view was drawn last, and, while the view fades from one to the other, the
  // last frame of the one before and when the fade ends.
  private shownView: string | null = null;
  private fadeFrom: HTMLCanvasElement | null = null;
  private fadeUntil = 0;
  private facing = 1;
  drawn: DrawnView | null = null;
  // The scale the town was last fitted at, with the view's size and the screen's
  // ratio then (`fixed`) and where the page put the town (`page`); and whether,
  // since, the page or what goes around the town on its stage changed size.
  private fitted = { fixed: "", page: "", scale: 1 };
  private pageChanged = true;
  private stageChanged = true;
  private readonly sizes: ResizeObserver;
  private readonly onResize = () => {
    this.pageChanged = true;
  };
  // What the frame stands in, with what goes around the town above and under it:
  // the stage, on the Town page; the frame itself, anywhere else.
  private readonly stage: HTMLElement;
  // The camera the town is seen through on a phone-sized screen, and whether the
  // screen is one.
  readonly camera = new Camera();
  private readonly phone: MediaQueryList | null;

  // `canvas` is drawn on; `frame` is the frame it sits in, and `area` the town's
  // part of the page, which the frame sits in.
  constructor(
    private readonly canvas: HTMLCanvasElement,
    pen: Pen,
    private readonly frame: HTMLElement,
    private readonly area: HTMLElement,
    private readonly town: Pictures,
  ) {
    this.pen = pen;
    this.stage = frame.closest<HTMLElement>(".stage") ?? frame;
    this.phone = window.matchMedia?.(NARROW) ?? null;
    // What goes around the town on its stage (its needs, the line under it), and
    // what holds it on the page.
    const around = [...this.stage.children].filter(
      (part) => !part.contains(frame),
    );
    this.sizes = new ResizeObserver((changed) => {
      for (const { target } of changed) {
        if (around.includes(target)) {
          this.stageChanged = true;
        } else {
          this.pageChanged = true;
        }
      }
    });
    for (const part of [...around, area, area.closest("main")]) {
      if (part) {
        this.sizes.observe(part);
      }
    }
    window.addEventListener("resize", this.onResize);
  }

  // Stop watching the page's sizes, once the town is no longer drawn.
  stop() {
    this.sizes.disconnect();
    window.removeEventListener("resize", this.onResize);
  }

  // The largest whole-number scale, at least 1, in the screen's own pixels (`ratio`
  // of them to each of the page's), at which the town in its frame fits its place
  // on the page and the window under everything above it (the header, the day and
  // the weather), with what goes around it on its stage (its needs, which grow with
  // it, and the line under it). Trying a scale makes the browser lay the page out,
  // so it is tried again only after something changed size, and the page is
  // measured only then.
  private scaleToFit(width: number, height: number, ratio: number): number {
    const { area, canvas, frame, stage } = this;
    const fixed = `${width} ${height} ${ratio}`;
    const changed = this.pageChanged || this.stageChanged;
    if (fixed === this.fitted.fixed && !changed) {
      return this.fitted.scale;
    }
    this.pageChanged = false;
    const top = stage.getBoundingClientRect().top + window.scrollY;
    // The town ends where the page's main part does, above its foot, when the page
    // is no taller than the window, as on a wide one; or else at the window's end.
    const main = area.closest("main");
    const ends = main
      ? main.getBoundingClientRect().bottom +
        window.scrollY -
        Number.parseFloat(getComputedStyle(main).paddingBottom)
      : window.innerHeight;
    const bottom = Math.min(window.innerHeight, ends);
    const page = [
      window.innerWidth,
      window.innerHeight,
      area.clientWidth,
      top,
      bottom,
    ].join(" ");
    const { fitted } = this;
    if (fixed === fitted.fixed && page === fitted.page && !this.stageChanged) {
      return fitted.scale;
    }
    this.stageChanged = false;
    const framing = frame.offsetWidth - canvas.offsetWidth;
    const room = {
      across: area.clientWidth - FRAME_ROOM,
      down: bottom - top,
    };
    const scale = largestFit(width, height, ratio, room, (tried) => {
      stage.style.width = `${(width * tried) / ratio + framing}px`;
      stage.style.setProperty(TOWN_PIXEL, `${tried / ratio}px`);
      return stage.offsetHeight - canvas.offsetHeight;
    });
    stage.style.width = "";
    stage.style.setProperty(TOWN_PIXEL, `${scale / ratio}px`);
    this.fitted = { fixed, page, scale };
    return scale;
  }

  // The scale through the camera: its zoom, fitted to the screen, the view `wide`
  // town pixels across, and the town's place on the page (see camera's zooms).
  private zoomed(wide: number, ratio: number): number {
    this.camera.fit(ratio, wide, this.area.clientWidth - FRAME_ROOM);
    return this.camera.zoom;
  }

  // The camera's window onto the view drawn as `ground`, in the screen's pixels: as
  // wide as the town's place on the page, in its frame, and at most WINDOW_DOWN of
  // the window's height, but never bigger than the view.
  private lens(ground: HTMLCanvasElement, ratio: number): Size {
    const across = Math.floor((this.area.clientWidth - FRAME_ROOM) * ratio);
    const down = Math.floor(
      document.documentElement.clientHeight * WINDOW_DOWN * ratio,
    );
    return {
      width: Math.min(ground.width, across),
      height: Math.min(ground.height, down),
    };
  }

  // The town, or one of its rooms (`view`), without the resident, drawn at `scale`
  // onto a canvas of its own (see paintGround).
  private background(
    view: TownMap,
    scale: number,
    shown: Record<string, string>,
    hung: (HTMLImageElement | null)[],
  ): HTMLCanvasElement {
    const step = this.town.size * scale;
    const ground = document.createElement("canvas");
    ground.width = view.width * step;
    ground.height = view.height * step;
    const brush = ground.getContext("2d");
    if (brush) {
      this.paintGround(brush, view, scale, shown, hung);
    }
    return ground;
  }

  // The ground drawn again only where a picture standing in for an object changed
  // since it was drawn (a seat's or the jukebox's next frame): cleared there, and
  // everything drawn again over it in order, so what stands in front still does.
  private touchUp(
    ground: HTMLCanvasElement,
    view: TownMap,
    scale: number,
    shown: Record<string, string>,
    hung: (HTMLImageElement | null)[],
  ) {
    const was = this.groundShown;
    const changed = view.objects.filter(
      (placed) => shown[placed.name] !== was[placed.name],
    );
    const brush = ground.getContext("2d");
    if (changed.length === 0 || brush === null) {
      return;
    }
    brush.save();
    brush.beginPath();
    for (const placed of changed) {
      for (const name of [was[placed.name], shown[placed.name]]) {
        const at = this.placedAt(placed, name, scale);
        if (at) {
          brush.rect(at.x, at.y, at.width, at.height);
        }
      }
    }
    brush.clip();
    brush.clearRect(0, 0, ground.width, ground.height);
    this.paintGround(brush, view, scale, shown, hung);
    brush.restore();
  }

  // The view drawn with `brush` at `scale`: tiles (each cell's worked out by the
  // server, its ground then any edges over it), then objects, some with another
  // picture standing in (`shown`, see shownAs), then the paintings hung.
  private paintGround(
    brush: Pen,
    view: TownMap,
    scale: number,
    shown: Record<string, string>,
    hung: (HTMLImageElement | null)[],
  ) {
    const town = this.town;
    const step = town.size * scale;
    brush.imageSmoothingEnabled = false;
    view.cells.forEach((row, y) => {
      row.forEach((drawn, x) => {
        for (const name of drawn) {
          const tile = town.tiles[name];
          if (tile) {
            brush.drawImage(tile, x * step, y * step, step, step);
          }
        }
      });
    });
    for (const placed of view.objects) {
      const at = this.placedAt(placed, shown[placed.name], scale);
      if (at) {
        brush.drawImage(at.image, at.x, at.y, at.width, at.height);
      }
    }
    // The paintings hanging in the gallery's frames, each on its canvas: smoothed,
    // as they are not pixel art.
    brush.imageSmoothingEnabled = true;
    brush.imageSmoothingQuality = "high";
    framesOf(view).forEach((frame, i) => {
      const picture = hung[i];
      if (picture) {
        brush.drawImage(
          picture,
          (frame.x * town.size + PAINTING.left) * scale,
          (frame.y * town.size + PAINTING.top) * scale,
          PAINTING.size * scale,
          PAINTING.size * scale,
        );
      }
    });
    brush.imageSmoothingEnabled = false;
  }

  // Where `placed` is drawn at `scale`, as the picture `instead` or as itself.
  // One taller than the object stands on its bottom edge, as the gallery's bench
  // with the resident sitting up on it.
  private placedAt(placed: Placed, instead: string | undefined, scale: number) {
    const town = this.town;
    const own = town.objects[placed.name];
    const image =
      (instead !== undefined ? town.objects[instead] : undefined) ?? own;
    if (!image) {
      return null;
    }
    const bottom = placed.y * town.size + (own ?? image).height;
    return {
      image,
      x: placed.x * town.size * scale,
      y: (bottom - image.height) * scale,
      width: image.width * scale,
      height: image.height * scale,
    };
  }

  // The picture at `address`, once it has loaded; asked for the first time, it
  // starts loading, and the town is drawn again with it once it has (see draw).
  private painting(address: string): HTMLImageElement | null {
    let picture = this.paintings.get(address);
    if (!picture) {
      picture = new Image();
      // Not there yet (a painting just hung, at the front door) or a dropped
      // request: forgotten after a while, so the next frame asks again.
      picture.onerror = () =>
        setTimeout(() => this.paintings.delete(address), PAINTING_RETRY_MS);
      picture.src = address;
      this.paintings.set(address, picture);
    }
    return picture.complete && picture.naturalWidth > 0 ? picture : null;
  }

  // The canvas `seen` big in the screen's pixels, shown at the page's size: `ratio`
  // of the screen's pixels to each of its own. Set again when the ratio alone
  // changes (a browser zoom, or a move to another monitor), as the same pixels then
  // take another size on the page.
  private sizeCanvas(seen: Size, ratio: number) {
    const canvas = this.canvas;
    const key = `${seen.width} ${seen.height} ${ratio}`;
    if (key === this.sizedFor) {
      return;
    }
    this.sizedFor = key;
    // Setting the canvas's size clears it, so only when it changes.
    if (canvas.width !== seen.width || canvas.height !== seen.height) {
      canvas.width = seen.width;
      canvas.height = seen.height;
    }
    canvas.style.width = `${seen.width / ratio}px`;
    canvas.style.height = `${seen.height / ratio}px`;
  }

  // The resident's shadow under its feet, its frame's top left at (x, y) in the
  // town's pixels: an oval of shade, snapped to the town's pixels like the art.
  private drawFootShadow(x: number, y: number, scale: number) {
    const { x: across, y: down, wide, high } = FOOT_SHADOW;
    const pen = this.pen;
    pen.fillStyle = `rgba(${SHADE_COLOR.join(", ")}, ${SHADE_ALPHA})`;
    for (let dy = -high; dy <= high; dy += 1) {
      const half = Math.round(wide * Math.sqrt(1 - (dy / (high + 1)) ** 2));
      block(
        pen,
        (x + across - half) * scale,
        (y + down + dy) * scale,
        2 * half * scale,
        scale,
        scale,
      );
    }
  }

  // The sky through a room's windows: the hour's light, the weather and a storm's
  // lightning, each kept to the windows' glass. `width` and `height` are the whole
  // room's, as drawn.
  private drawWindows(
    room: TownMap,
    state: TownState,
    time: number,
    scale: number,
    width: number,
    height: number,
  ) {
    const pen = this.pen;
    const size = this.town.size;
    const [left, top, right, bottom] = GLASS;
    pen.save();
    pen.beginPath();
    room.rows.forEach((row, y) => {
      [...row].forEach((char, x) => {
        if (room.legend[char] === "window") {
          pen.rect(
            (x * size + left) * scale,
            (y * size + top) * scale,
            (right - left + 1) * scale,
            (bottom - top + 1) * scale,
          );
        }
      });
    });
    pen.clip();
    drawWeather(pen, state.weather, time, width, height, scale);
    drawLight(pen, state.hour, width, height);
    drawFlash(pen, state.weather, time, width, height);
    pen.restore();
  }

  // Draw the frame at `time` on the frames' clock, if it shows anything new.
  draw(time: number, shown: Shown) {
    const { state, view: viewName } = shown;
    const town = this.town;
    const pen = this.pen;
    const canvas = this.canvas;
    const size = town.size;
    const room = roomOf(town.map, viewName);
    const view = room ?? town.map;
    if (this.shownView !== null && viewName !== this.shownView) {
      // The view changes: the last frame of the old one is kept to fade out over
      // the new.
      const fadeFrom = document.createElement("canvas");
      fadeFrom.width = canvas.width;
      fadeFrom.height = canvas.height;
      fadeFrom.getContext("2d")?.drawImage(canvas, 0, 0);
      this.fadeFrom = fadeFrom;
      this.fadeUntil = time + FADE_MS;
    }
    this.shownView = viewName;
    const ratio = window.devicePixelRatio || 1;
    const wide = view.width * size;
    const high = view.height * size;
    // Seen through the camera on a phone-sized screen; fitted to the window
    // anywhere else.
    const through = this.phone?.matches ?? false;
    const scale = through
      ? this.zoomed(wide, ratio)
      : this.scaleToFit(wide, high, ratio);
    const standsIn = shownAs(town, state, room, view, time);
    const hung = framesOf(view).map((_, i) => {
      const address = state.frames[i];
      return address ? this.painting(address) : null;
    });
    const key = `${viewName} ${scale} ${ratio} ${hung
      .map((picture) => picture?.src ?? "-")
      .join(" ")}`;
    if (key !== this.groundKey || this.ground === null) {
      this.ground = this.background(view, scale, standsIn, hung);
      this.groundKey = key;
    } else {
      this.touchUp(this.ground, view, scale, standsIn, hung);
    }
    this.groundShown = standsIn;
    const ground = this.ground;
    // The canvas: all of the view, or, through the camera, its window onto it.
    const seen = through
      ? this.lens(ground, ratio)
      : { width: ground.width, height: ground.height };
    this.sizeCanvas(seen, ratio);
    const contents = frameContents(
      town,
      shown,
      room,
      time,
      Date.now(),
      this.facing,
    );
    this.facing = contents.facing;
    const { figure, marker, news, hints, hintBob, bubble, focus } = contents;
    // Where the canvas starts on the view: nowhere but through the camera.
    const offset = through
      ? this.camera.look(time, focus, { width: wide, height: high }, seen)
      : { x: 0, y: 0 };
    this.drawn = { view, scale, ratio, offset };
    const weather = state.weather;
    const weatherTime = Math.floor(time / WEATHER_STEP_MS) * WEATHER_STEP_MS;
    const moving = weather && weather.kind !== "clear";
    const fading = this.fadeFrom !== null && time < this.fadeUntil;
    if (!fading) {
      this.fadeFrom = null;
    }
    const shows = [
      this.groundKey,
      JSON.stringify(standsIn),
      figure ? `${figure.frame} ${figure.x} ${figure.y} ${figure.facing}` : "",
      marker ? `inside ${marker.y}` : "",
      news ? `new ${news.y}` : "",
      hints.length
        ? `hints ${hintBob} ${hints.map((mark) => `${mark.x},${mark.y}`)}`
        : "",
      bubble ? "thinking" : "",
      state.hour.toFixed(2),
      moving ? weatherTime : "",
      fading ? time : "",
      `${canvas.width}x${canvas.height} at ${offset.x},${offset.y}`,
    ].join("|");
    if (shows === this.drawnKey) {
      return;
    }
    this.drawnKey = shows;
    pen.imageSmoothingEnabled = false;
    // All of it shifted by where the canvas starts on the view.
    pen.save();
    pen.translate(-offset.x, -offset.y);
    pen.drawImage(ground, 0, 0);
    const step = size * scale;
    if (figure?.image) {
      if (figure.grounded) {
        this.drawFootShadow(figure.x, figure.y, scale);
      }
      pen.save();
      if (figure.facing < 0) {
        pen.translate((figure.x + size) * scale, figure.y * scale);
        pen.scale(-1, 1);
      } else {
        pen.translate(figure.x * scale, figure.y * scale);
      }
      pen.drawImage(figure.image, 0, 0, step, step);
      pen.restore();
      if (bubble && town.thinking) {
        const x = (figure.x + BUBBLE_SHIFT) * scale;
        pen.drawImage(town.thinking, x, (figure.y - size) * scale, step, step);
      }
    }
    if (marker && town.inside) {
      pen.drawImage(
        town.inside,
        marker.x * scale,
        marker.y * scale,
        step,
        step,
      );
    }
    if (news && town.newMark) {
      pen.drawImage(town.newMark, news.x * scale, news.y * scale, step, step);
    }
    for (const mark of hints) {
      if (town.hintMark) {
        const y = (mark.y - hintBob) * scale;
        pen.drawImage(town.hintMark, mark.x * scale, y, step, step);
      }
    }
    if (room) {
      // Inside, the weather shows only through the windows, the hour's light is
      // softer, and a lit lamp glows when it is low.
      this.drawWindows(
        room,
        state,
        weatherTime,
        scale,
        ground.width,
        ground.height,
      );
      drawLight(pen, state.hour, ground.width, ground.height, INSIDE_LIGHT);
      drawGlow(pen, town, room, state, scale);
    } else {
      drawWeather(
        pen,
        weather,
        weatherTime,
        ground.width,
        ground.height,
        scale,
      );
      drawLight(pen, state.hour, ground.width, ground.height);
      drawLitWindows(pen, town, view, standsIn, scale);
      drawFlash(pen, weather, weatherTime, ground.width, ground.height);
    }
    pen.restore();
    if (fading && this.fadeFrom) {
      pen.globalAlpha = (this.fadeUntil - time) / FADE_MS;
      pen.drawImage(this.fadeFrom, 0, 0, canvas.width, canvas.height);
      pen.globalAlpha = 1;
    }
  }
}
