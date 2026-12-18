// The town as hearth sends it (see hearth's site/art.py, site/townmap.py and
// site/api/town_state.py): its art and its map, with its rooms, once; and how the
// resident is, every second or so.

import type { TownCards } from "../../data/town";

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

// The town's map, or one of its rooms, which are maps of their own: its tiles, each
// cell's tiles worked out by hearth in the order they are drawn (its ground, then
// any edges over it), the objects on it, where the resident stands at each place
// (in a room, at each of its activities, by the door and in the middle), the walk
// along each path ("from>to"), and the indoor places' rooms; in a room, what is done
// in its bed and which object that is, its seats, and the objects that come to life
// as it does something (see Animated); where it is while doing an outdoor activity
// with a spot of its own; and the pose of each activity with one.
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

// A piece of a room's furniture shown in frames that take turns while some of the
// place's activities are under way: a seat the resident does them in, as it reads
// in the den's beanbag, its frames the pictures of it with the resident in it; or
// an object that comes to life as it does them, as the gallery's jukebox lights up
// while it listens to a tune. The object, those activities, and its frames.
export type Animated = {
  object: string;
  activities: string[];
  frames: string[];
};

export type Weather = { kind: string; wind: string | null };

// How a chore stands (see hearth's chores): tended lately, wearing off, or let go.
export type ChoreState = "going" | "low" | "out";

// How the resident is, as the Town page draws it (see town_state): where it is,
// whether it is asleep, the walk under way with its start and end in real time
// (milliseconds), the indoor place it is in, if any, the activity under way, if
// any, whether mail is waiting, how the chores stand, how many finds it has kept,
// whether a gift waits in the old willow's hollow, what is pinned on the
// noticeboard, when it last chose what to do (real time), the
// town's hour, with its fraction, the weather it last heard, and the tune it put on
// from the gallery's jukebox, while it listens.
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
