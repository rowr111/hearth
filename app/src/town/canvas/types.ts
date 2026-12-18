// The town as hearth sends it (see hearth's site/art.py, site/townmap.py and
// site/api/town_state.py): its art and its map, with its rooms, once; and how the
// resident is, every second or so.

import type { TownCards } from "../../data/town";

// The canvas's 2D context, which every drawing function draws with.
export type Pen = CanvasRenderingContext2D;

// A picture in the art: so many tiles wide and high, with a row of palette
// characters for each row of its pixels.
export type Drawn = { width: number; height: number; rows: string[] };

export type Art = {
  // How many pixels a tile is across and down.
  tile: number;
  // Each palette character's color, as "#rrggbb".
  palette: Record<string, string>;
  tiles: Record<string, string[]>;
  objects: Record<string, Drawn>;
  sprites: Record<string, Drawn>;
};

// A tile's place, as [across, down], counted in tiles.
export type Tile = [number, number];

// Something placed on the map or in a room: which picture, where its top left is,
// and, if it says, which place it is (a building), what lights it (a chore), and
// which card it shows when clicked.
export type Placed = {
  name: string;
  x: number;
  y: number;
  place?: string;
  lit_by?: string;
  card?: keyof TownCards;
};

// The town's map, or one of its rooms (maps of their own): its tiles, each cell's
// worked out by hearth in drawing order, its objects, the resident's spots and
// walks ("from>to"), the indoor places' rooms; in a room, its bed and what is done
// in it, seats and Animated objects; outdoor activities' spots, and the poses.
export type TownMap = {
  width: number;
  height: number;
  rows: string[];
  legend: Record<string, string>;
  cells: string[][][];
  objects: Placed[];
  spots: Record<string, Tile>;
  routes: Record<string, Tile[]>;
  rooms: Record<string, TownMap>;
  in_bed: string[];
  bed: string;
  seats: Animated[];
  animated: Animated[];
  activity_spots: Record<string, Tile>;
  poses: Record<string, string>;
};

// Furniture shown in frames that take turns during some of the place's activities:
// a seat the resident does them in (the den's beanbag, as it reads), or an object
// that comes to life (the gallery's jukebox, as it listens).
export type Animated = {
  object: string;
  activities: string[];
  frames: string[];
};

export type Weather = { kind: string; wind: string | null };

// How a chore stands (see hearth's chores): tended lately, wearing off, or let go.
export type ChoreState = "going" | "low" | "out";

// How the resident is, as the Town page draws it (see town_state): where it is and
// what it does, its walk in real time (ms), mail, chores, finds, the hollow's gift,
// the pins, when it last chose (real time), the hour, the weather and its tune.
export type TownState = {
  place: string;
  asleep: boolean;
  walk: { from: string; to: string; start: number; end: number } | null;
  inside: string | null;
  activity: string | null;
  mail: boolean;
  chores: Record<string, ChoreState>;
  finds: number;
  gift: boolean;
  // The picture hanging in each of the gallery's frames, left to right, by its
  // address, or null for an empty frame.
  frames: (string | null)[];
  pins: number[];
  thought: number | null;
  hour: number;
  weather: Weather | null;
  // The tune by its number (a jukebox card's tune's), and when it sat down to listen
  // (real time), which tells one sitting from the next; or null.
  jukebox: { tune: number; from: number } | null;
};
