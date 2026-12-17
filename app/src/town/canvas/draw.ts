// Drawing the town on its canvas, a frame at a time: the town map, each tile in its
// place, then the bigger things (the den, the shed, the bench) over them, and in the
// gallery's frames the paintings hanging there, smoothed; then the
// resident, idling at its place's spot, walking the route between places, asleep
// with z's above it, or drawn in a seat (see shownAs); for a moment after it
// chooses what to do next, a thought bubble
// shows over it. While the hints show, a "?" bobs just above each thing that can be
// clicked, until it is. Over it all go the weather and the light of the town's
// hour. In a
// room, the weather shows only through its windows, the hour's light reaches inside
// more softly, and a lit lamp glows when it is low.
//
// Pixels are drawn at the largest whole-number scale that fits the town's place on
// the page, inside its frame, and lets all of it, from the top of the page through
// its needs along the top of the town (which grow and shrink with it) to the bar
// under the town, fit in the window, with smoothing off, so they stay crisp squares.
// The scale is counted in the screen's own pixels, so on a screen that scales the
// page (125%, 150%) every town pixel is still the same size. The town is drawn again
// only when something it shows has changed (the resident's frame or spot, the
// light, the weather's next step).
//
// On a phone-sized screen the town is seen through a camera instead (see camera):
// drawn at the camera's zoom, the canvas is its window onto the town, and all of
// it, the weather and light too, is drawn shifted by where that window starts, so
// it all moves together as the town is dragged.

import { Camera, NARROW, type Point, type Size, WINDOW_DOWN } from "./camera";
import { drawGlow, drawLight, drawLitWindows, INSIDE_LIGHT } from "./light";
import { type Pictures, SHADE_ALPHA, SHADE_COLOR } from "./pictures";
import {
  figureAt,
  framesOf,
  hintMarks,
  inBed,
  roomOf,
  SLEEP_BOB_MS,
  shownAs,
} from "./scene";
import type { TownMap, TownState } from "./types";
import { block, drawFlash, drawWeather } from "./weather";

type Pen = CanvasRenderingContext2D;

// How much room the frame takes around the town, across, in the page's pixels.
const FRAME_ROOM = 24;
// The size of one of the town's pixels in the page's pixels, as the town was last
// fitted to the window, set on its stage for what grows and shrinks with it (its
// needs along the top; see the stylesheet).
const TOWN_PIXEL = "--town-pixel";
// The weather moves on in steps this long, as blocky in time as it is in space.
const WEATHER_STEP_MS = 100;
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

// What is drawn this frame: how the resident is, the view chosen ("town", or a
// room's place), whether something pinned is new to this browser, until when the
// thought bubble shows (on the frames' clock), and whether the hints' "?" marks show
// over what can be clicked (but those clicked since, by their objects' names), and
// hold still (for a device that asks for less motion) rather than bob.
export type Shown = {
  state: TownState;
  view: string;
  news: boolean;
  bubbleUntil: number;
  hints: boolean;
  clicked: ReadonlySet<string>;
  still: boolean;
};

// The view last drawn, its scale and the screen's ratio, and where the canvas starts
// on it, in the screen's pixels (none but through the camera), so a click can be
// found on it (see clickableAt).
export type Drawn = {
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
  private ground: HTMLCanvasElement | null = null;
  private groundKey = "";
  // The pictures hanging in the gallery's frames, by address, loaded once.
  private readonly paintings = new Map<string, HTMLImageElement>();
  // What the last frame drawn showed, so one that would show the same is not drawn.
  private drawnKey = "";
  // Which view was drawn last, and, while the view fades from one to the other, the
  // last frame of the one before and when the fade ends.
  private shownView: string | null = null;
  private fadeFrom: HTMLCanvasElement | null = null;
  private fadeUntil = 0;
  private facing = 1;
  drawn: Drawn | null = null;
  // The scale the town was last fitted at, and what it was fitted to (see
  // scaleToFit).
  private fitted = { key: "", scale: 1 };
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
  }

  // The largest whole-number scale at which the town, in its frame, fits its place
  // on the page, and fits in the window with everything above it on the page (the
  // header, the day and the weather) and around it on its stage (its needs along
  // the top, which grow and shrink with it, and the line under it saying what the
  // resident is doing); at least 1. It is counted in the screen's own pixels
  // (`ratio` of them to each of the page's). The stage is measured at each scale
  // tried, at its width at that scale, which makes the browser lay the page out, so
  // it is fitted again only once the window, the page or what the stage says has
  // changed.
  private scaleToFit(width: number, height: number, ratio: number): number {
    const { area, canvas, frame, stage } = this;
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
    const key = [
      window.innerWidth,
      window.innerHeight,
      ratio,
      area.clientWidth,
      top,
      bottom,
      width,
      height,
      stage.textContent,
    ].join(" ");
    if (key !== this.fitted.key) {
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
      this.fitted = { key, scale };
    }
    return this.fitted.scale;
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

  // The town, or one of its rooms (`view`), without the resident, drawn once at
  // `scale` onto a canvas of its own: tiles, then objects, another picture of an
  // object standing in for it while something is true (`shown`, see shownAs), as the
  // mailbox with its flag up while mail is waiting; one taller than the object stands
  // on its bottom edge, as the gallery's bench with it sitting up on it. Each cell's
  // tiles come worked out by the server, in the order they are drawn: its ground,
  // then any edges over it.
  private background(
    view: TownMap,
    scale: number,
    shown: Record<string, string>,
    hung: (HTMLImageElement | null)[],
  ): HTMLCanvasElement {
    const town = this.town;
    const step = town.size * scale;
    const ground = document.createElement("canvas");
    ground.width = view.width * step;
    ground.height = view.height * step;
    const brush = ground.getContext("2d");
    if (brush === null) {
      return ground;
    }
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
      const instead = shown[placed.name];
      const own = town.objects[placed.name];
      const image =
        (instead !== undefined ? town.objects[instead] : undefined) ?? own;
      if (image) {
        const bottom = placed.y * town.size + (own ?? image).height;
        brush.drawImage(
          image,
          placed.x * step,
          (bottom - image.height) * scale,
          image.width * scale,
          image.height * scale,
        );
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
    return ground;
  }

  // The picture at `address`, once it has loaded; asked for the first time, it
  // starts loading, and the town is drawn again with it once it has (see draw).
  private painting(address: string): HTMLImageElement | null {
    let picture = this.paintings.get(address);
    if (!picture) {
      picture = new Image();
      picture.src = address;
      this.paintings.set(address, picture);
    }
    return picture.complete && picture.naturalWidth > 0 ? picture : null;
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
    const rooms = town.map.rooms;
    // The room it is in, if it is inside and the map has one for that place; and the
    // room shown, if a room is.
    const inRoom = (state.inside && rooms[state.inside]) || null;
    const room = roomOf(town.map, viewName);
    // A room it is not in shows without it.
    const away = Boolean(room) && room !== inRoom;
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
      const address = state.frames?.[i];
      return address ? this.painting(address) : null;
    });
    const key = `${viewName} ${scale} ${ratio} ${JSON.stringify(standsIn)} ${hung
      .map((picture) => picture?.src ?? "-")
      .join(" ")}`;
    if (key !== this.groundKey || this.ground === null) {
      this.ground = this.background(view, scale, standsIn, hung);
      this.groundKey = key;
    }
    const ground = this.ground;
    // The canvas: all of the view, or, through the camera, its window onto it.
    const seen = through
      ? this.lens(ground, ratio)
      : { width: ground.width, height: ground.height };
    if (canvas.width !== seen.width || canvas.height !== seen.height) {
      canvas.width = seen.width;
      canvas.height = seen.height;
      // Shown at the page's size: `ratio` of the screen's pixels to each of its own.
      canvas.style.width = `${seen.width / ratio}px`;
      canvas.style.height = `${seen.height / ratio}px`;
    }
    // Shown the town while it is inside, it is not drawn standing out there; asleep,
    // its z's still show over its place. Shown a room it is not in, it is not drawn.
    const indoors = Boolean(inRoom) && !room && !state.asleep;
    let figure = null;
    if (!indoors && !away) {
      const at = figureAt(town, state, room, time, Date.now(), this.facing);
      figure = at.figure;
      this.facing = at.facing;
    }
    const bob = Math.floor(time / SLEEP_BOB_MS) % 2;
    // Instead, a face bobs over the place it is in, where its z's show while it
    // sleeps.
    const spot = town.map.spots[state.place];
    const marker =
      indoors && town.inside && spot
        ? { x: spot[0] * size, y: (spot[1] - 2) * size - bob }
        : null;
    // What the camera follows: the resident, or the face over the place it is in,
    // or, in a room it is not in, the room's middle. Where the canvas starts on the
    // view follows from it: nowhere but through the camera.
    const target =
      figure !== null
        ? { x: figure.x + size / 2, y: figure.y + size / 2 }
        : marker !== null
          ? { x: marker.x + size / 2, y: marker.y + size / 2 }
          : { x: wide / 2, y: high / 2 };
    const offset = through
      ? this.camera.look(time, target, { width: wide, height: high }, seen)
      : { x: 0, y: 0 };
    this.drawn = { view, scale, ratio, offset };
    // On the town, a "!" bobs over the noticeboard while something pinned is new.
    const board = room
      ? undefined
      : view.objects.find((placed) => placed.name === "noticeboard");
    const news =
      board && town.newMark && shown.news
        ? { x: board.x * size, y: (board.y - 1) * size - bob }
        : null;
    // While the hints show, a "?" over each thing that can be clicked, but those
    // clicked since, and the noticeboard while its "!" shows.
    const hintBob = shown.still ? 0 : bob;
    const skip =
      news && board ? new Set([...shown.clicked, board.name]) : shown.clicked;
    const hints =
      shown.hints && town.hintMark ? hintMarks(town, view, skip) : [];
    const bubble = Boolean(
      figure &&
        town.thinking &&
        !state.asleep &&
        !inBed(town.map, state, room) &&
        time < shown.bubbleUntil,
    );
    const weather = state.weather;
    const weatherTime = Math.floor(time / WEATHER_STEP_MS) * WEATHER_STEP_MS;
    const moving = weather && weather.kind !== "clear";
    const fading = this.fadeFrom !== null && time < this.fadeUntil;
    const shows = [
      this.groundKey,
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
