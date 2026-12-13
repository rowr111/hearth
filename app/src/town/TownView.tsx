// The town, drawn on a canvas in its frame (see draw), as hearth says the resident
// is: every second it asks how the resident is; a walk's start and end come in real
// time, so it moves smoothly between askings. It stops asking while the tab is
// hidden, and tries its first load of the town's art and map again if hearth was not
// there.
//
// While the resident is in an indoor place, the view fades from the town to that
// place's room (see rooms.toml), and back when it leaves: the resident stands at the
// spot of what it is doing, by the door when nothing is under way, in the middle for
// anything without a spot of its own, or, sleeping or napping, lies in the bed with
// z's above it (the room's in_bed, in what the room names its bed: the den's bed, the
// workshop's old armchair; elsewhere, z's above its spot). The room
// shows what is true: the lamp lit while it has oil, glowing warm at night, and the
// shelf with finds on it once something is kept. Its windows show the sky's light,
// the weather and a storm's lightning, kept to their glass, and the hour's light
// reaches inside more softly. A click on a building opens its room, whether it is
// there or not (a room it is not in shows without it), and a button on the frame
// shows the town again ("Outside") or, from the town while it is indoors, the room
// it is in ("Inside"). The view goes in and out with it only while it shows where
// it is: one chosen elsewhere stays until the next choice. Shown the town while it
// is indoors, it is not drawn standing outside but as a face bobbing over the place
// it is in, as its z's do while it sleeps. Going in or out, the door can creak (see
// sound), whatever the view; and a tune it puts on from the gallery's jukebox can
// play, once for each time it sits down to listen, from the start even for a page
// opened partway through, or once the browser first lets the page play sound; with
// the sound off, it plays on unheard, heard from wherever it has got to once the
// sound is on (see sound's putOn).
//
// Some things are clickable (the mailbox, the noticeboard, the den's shelf and desk;
// see map.toml): the pointer becomes a hand over them, and a click shows a card
// beside one with what is in it, asked of hearth fresh. A click elsewhere, Escape,
// or a change of view closes it. The gallery's cabinet (what it has written), its
// frames, art storage, jukebox and record crate, and the den's bookshelf (what it
// reads) open in a popup instead, over the page. The
// noticeboard shows as many slips as there are
// things pinned on it, up to three, and while something pinned is new to this
// browser (not yet seen on the board's card, which it remembers), a "!" bobs over
// the board.
//
// For newcomers, until this browser has seen them (see hints), a "?" bobs over each
// clickable thing (held still on a device that asks for less motion), but over the
// noticeboard while its "!" shows. A click on a marked thing takes away its own "?"
// alone (going into a building too, so its room's things then show theirs), and
// this browser remembers which have gone; once every one has, or the "?" button on
// the frame turns them off, they are done, and this browser remembers it has seen
// them. That button shows them all again, too. On a computer, with the mouse over a
// clickable thing, its name shows by the pointer.
//
// On a phone-sized screen the town is seen through a camera (see camera), which
// follows the resident. A finger (or the mouse) dragged on the town moves it, and
// two pinched together or apart zoom it; neither counts as a click on what is under
// them, and either closes the card. Dragged, the camera stops following, and a
// button on the frame takes it back to the resident, to follow it again, as a
// change of view does. In a room the resident is not in, that button shows too, and
// goes to where it is: its room, or the town. While a card is open, the camera holds
// still, so the card stays beside its thing.

import {
  type MouseEvent,
  type PointerEvent,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import { useAsked, useLoaded } from "../data/asking";
import type { TownCards, TownWords } from "../data/town";
import {
  BookshelfPopup,
  CARDS_DATA,
  type CardName,
  CratePopup,
  FramePopup,
  JukeboxPopup,
  POPUPS,
  type PopupName,
  StoragePopup,
  TownCard,
  WritingPopup,
} from "./Cards";
import { NARROW, type Point, pinched } from "./camera";
import { BUBBLE_MS, type Drawn, TownDrawing } from "./draw";
import {
  clickedHints,
  hintsSeen,
  keepClickedHints,
  lessMotion,
  seeHints,
} from "./hints";
import { type Pictures, townPictures } from "./pictures";
import { newPins, seePins } from "./pins";
import {
  cardPlace,
  clickableAt,
  everyClickable,
  frameNumber,
  nameOf,
  roomOf,
  viewOf,
  withAsked,
} from "./scene";
import { door, playable, putOn } from "./sound";
import type { Art, Placed, TownMap, TownState } from "./types";

// How often to ask hearth how the resident is, in milliseconds; and, after a failed
// first load of the art and map (hearth restarting), how long to wait to try again.
export const STATE_EVERY_MS = 1000;
const RETRY_MS = 2000;
// How far below and to the right of the pointer a thing's name shows, in pixels,
// clear of the pointer itself.
const BY_POINTER = { left: 14, top: 20 };
// How far a finger (or the mouse) goes on the town, in the page's pixels, before it
// drags the town rather than clicking what is under it.
const DRAGS_FROM = 6;

type Card = { placed: Placed; name: CardName; cards: TownCards };

export function TownView({ words }: { words?: TownWords }) {
  const art = useLoaded<Art>("/api/town/art", RETRY_MS);
  const map = useLoaded<TownMap>("/api/town/map", RETRY_MS);
  const told = useAsked<TownState>("/api/town/state", STATE_EVERY_MS);
  const town = useMemo(
    () => (art && map ? townPictures(art, map) : null),
    [art, map],
  );
  // The state as hearth tells it, with the weather and hour the address asks for.
  const state = useMemo(
    () => told && withAsked(told, new URLSearchParams(window.location.search)),
    [told],
  );
  // The view shown: "town", or the place whose room is shown; null until hearth first
  // says where the resident is. A click on a building or the button chooses it, and it
  // goes in and out with the resident only while it shows where the resident is.
  const [chosen, setChosen] = useState<string | null>(null);
  const [card, setCard] = useState<Card | null>(null);
  // The popup open (the gallery's cabinet's, the den's bookshelf's, a gallery
  // frame's, the art storage's, the jukebox's, the record crate's), if one is, with
  // the cards hearth sent, and, for a frame, which it is (see frameNumber).
  const [popup, setPopup] = useState<{
    name: PopupName;
    cards: TownCards;
    frame: number;
  } | null>(null);
  // Whether the hints show: at first, until this browser has seen them; and whether
  // their marks hold still.
  const [hinting, setHinting] = useState(() => !hintsSeen());
  const [still] = useState(lessMotion);
  // The things found (clicked) while the hints show, whose "?" is gone, by name.
  const [found, setFound] = useState(clickedHints);
  // The clickable thing the mouse is over, if any.
  const [hovered, setHovered] = useState<Placed | null>(null);
  // Whether the town is seen through the camera (a phone-sized screen), and whether
  // the camera follows the resident.
  const narrow = useNarrow();
  const [following, setFollowing] = useState(true);
  // The fingers (or the mouse) down on the town, each where it last moved the town
  // from, in the page's pixels; whether they have dragged or pinched it since the
  // first went down; and, while two pinch, how far apart they began, and the zoom
  // then.
  const touches = useRef(new Map<number, Point>());
  const dragged = useRef(false);
  const pinch = useRef<{ apart: number; zoom: number } | null>(null);

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const nameRef = useRef<HTMLDivElement>(null);
  // Where the mouse last was over the frame, in its pixels, for the name by it.
  const pointer = useRef({ left: 0, top: 0 });
  const drawing = useRef<TownDrawing | null>(null);
  // What the drawing draws from, for each frame: how the resident is, the view,
  // until when the thought bubble shows (on the frames' clock), and whether the
  // hints show, held still or not; and, to tell what changed, the state before and
  // when the latest choice was made (real time).
  const stateNow = useRef<TownState | null>(null);
  const viewNow = useRef<string | null>(null);
  const bubbleUntil = useRef(0);
  const hintsNow = useRef(false);
  const foundNow = useRef<ReadonlySet<string>>(new Set());
  const stillNow = useRef(false);
  const before = useRef<TownState | null>(null);
  const lastThought = useRef<number | null>(null);
  // The sitting whose tune was last asked for: the tune it put on from the jukebox,
  // and when it sat down to listen (see TownState's jukebox).
  const sitting = useRef<string | null>(null);
  stateNow.current = state ?? null;
  viewNow.current = chosen;
  hintsNow.current = hinting;
  foundNow.current = found;
  stillNow.current = still;

  // A new state: the view goes in or out with it, and the door, and a choice just
  // made shows the thought bubble.
  useEffect(() => {
    if (!state || !town) {
      return;
    }
    const map = town.map;
    const was = before.current;
    before.current = state;
    const moved = was !== null && was.inside !== state.inside;
    setChosen((current) => {
      // At first, and when the room chosen is gone, the view that shows where it is.
      if (current === null || (current !== "town" && !map.rooms[current])) {
        return viewOf(map, state);
      }
      // Watched, the view goes in or out with it; looked away from, it stays.
      if (moved && was !== null && current === viewOf(map, was)) {
        return viewOf(map, state);
      }
      return current;
    });
    // Going in or out, not what was so when the page first looked, opens the door.
    if (moved) {
      door();
    }
    // A choice just made, not one from before the page or the tab was looked at,
    // shows the thought bubble.
    const thought = state.thought;
    if (
      thought !== null &&
      thought !== lastThought.current &&
      Date.now() - thought < BUBBLE_MS
    ) {
      bubbleUntil.current = performance.now() + BUBBLE_MS;
    }
    lastThought.current = thought;
  }, [state, town]);

  // A tune it put on from the jukebox, asked of hearth once it can play (heard or
  // not, see sound's putOn), once for each time it sits down to listen (asked again
  // if hearth was not there).
  useEffect(() => {
    const jukebox = state?.jukebox;
    if (!jukebox || !playable()) {
      return;
    }
    const now = `${jukebox.tune} ${jukebox.from}`;
    if (now === sitting.current) {
      return;
    }
    sitting.current = now;
    void askCards().then((cards) => {
      if (cards === null) {
        if (sitting.current === now) {
          sitting.current = null;
        }
        return;
      }
      const tune = cards.jukebox.items.find(
        (item) => item.number === jukebox.tune,
      );
      if (tune) {
        putOn(tune);
      }
    });
  }, [state]);

  // The town drawn, a frame at a time, the next frame always asked for first, so one
  // that goes wrong never stops it.
  useEffect(() => {
    const canvas = canvasRef.current;
    const frame = frameRef.current;
    const pen = canvas?.getContext("2d");
    if (!town || !canvas || !frame || !pen) {
      return;
    }
    const area = canvas.closest<HTMLElement>(".town") ?? frame;
    const drawer = new TownDrawing(canvas, pen, frame, area, town);
    drawing.current = drawer;
    let next = 0;
    function drawAt(time: number) {
      next = requestAnimationFrame(drawAt);
      const shownState = stateNow.current;
      const view = viewNow.current;
      if (shownState && view !== null) {
        drawer.draw(time, {
          state: shownState,
          view,
          news: newPins(shownState.pins),
          bubbleUntil: bubbleUntil.current,
          hints: hintsNow.current,
          clicked: foundNow.current,
          still: stillNow.current,
        });
      }
    }
    next = requestAnimationFrame(drawAt);
    return () => {
      cancelAnimationFrame(next);
      drawing.current = null;
    };
  }, [town]);

  // A change of view closes the card, forgets what the mouse was over, and has the
  // camera follow the resident again.
  // biome-ignore lint/correctness/useExhaustiveDependencies: on each change of view
  useEffect(() => {
    setCard(null);
    setHovered(null);
    drawing.current?.camera.follow();
    setFollowing(true);
  }, [chosen]);

  // While a card is open, the camera holds still, so the card stays by its thing.
  useEffect(() => {
    if (drawing.current) {
      drawing.current.camera.held = card !== null;
    }
  }, [card]);

  // A click anywhere else, or Escape, closes the card.
  useEffect(() => {
    if (!card) {
      return;
    }
    function away(event: globalThis.MouseEvent) {
      const target = event.target as Node;
      if (target !== canvasRef.current && !cardRef.current?.contains(target)) {
        setCard(null);
      }
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setCard(null);
      }
    }
    document.addEventListener("click", away);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("click", away);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [card]);

  // The card beside the thing clicked (to its right, or to its left where there is
  // no room).
  useLayoutEffect(() => {
    if (card && town) {
      placeBeside(
        cardRef.current,
        card.placed,
        town,
        canvasRef.current,
        frameRef.current,
        drawing.current?.drawn,
      );
    }
  }, [card, town]);

  // The name of the thing the mouse is over, by the pointer, as soon as it shows.
  useLayoutEffect(() => {
    if (hovered) {
      placeByPointer(nameRef.current, frameRef.current, pointer.current);
    }
  }, [hovered]);

  // The hints seen: hidden, and this browser remembers it.
  function hintsDone() {
    setHinting(false);
    seeHints();
  }

  // The things found, whose "?" is gone, kept so in this browser.
  function keepFound(next: Set<string>) {
    setFound(next);
    keepClickedHints(next);
  }

  // A marked thing clicked: its "?" goes, and once every one in the town and its
  // rooms has, the hints are done.
  function hintFound(placed: Placed) {
    if (!town || found.has(placed.name)) {
      return;
    }
    const next = new Set(found).add(placed.name);
    keepFound(next);
    if (everyClickable(town).every((name) => next.has(name))) {
      hintsDone();
    }
  }

  // The "?" on the frame: the hints hidden, or shown again, every one.
  function toggleHints() {
    if (hinting) {
      hintsDone();
    } else {
      keepFound(new Set());
      setHinting(true);
    }
  }

  // The clickable thing under the pointer, if any: where it is on the canvas, and
  // so on the view, from where the canvas starts on it.
  function hit(event: MouseEvent<HTMLCanvasElement>): Placed | null {
    const drawn = drawing.current?.drawn;
    if (!town || !drawn) {
      return null;
    }
    const { offsetX, offsetY } = event.nativeEvent;
    return clickableAt(
      town,
      drawn.view,
      drawn.scale,
      drawn.ratio,
      offsetX + drawn.offset.x / drawn.ratio,
      offsetY + drawn.offset.y / drawn.ratio,
    );
  }

  // A finger (or the mouse) down on the town, seen through the camera: it may go on
  // to drag the town, or, with another, pinch it.
  function pressed(event: PointerEvent<HTMLCanvasElement>) {
    const camera = drawing.current?.camera;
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

  // A finger (or the mouse) down on the town, moved: alone, once it has gone far
  // enough, it drags the town, and the camera stops following; with another, the
  // two zoom it, about the point between them.
  function dragging(event: PointerEvent<HTMLCanvasElement>) {
    const camera = drawing.current?.camera;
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
      setFollowing(false);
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
    setCard(null);
  }

  // A finger (or the mouse) let go of the town.
  function released(event: PointerEvent<HTMLCanvasElement>) {
    touches.current.delete(event.pointerId);
    if (touches.current.size < 2) {
      pinch.current = null;
    }
  }

  // Back to the resident, and following it again: from a room it is not in, to the
  // view that shows where it is.
  function followAgain() {
    if (away && state && town) {
      setChosen(viewOf(town.map, state));
    }
    drawing.current?.camera.follow();
    setFollowing(true);
  }

  // Ask hearth for the cards, fresh, and show the one a clicked thing shows.
  async function showCard(placed: Placed, name: string) {
    const cards = await askCards();
    if (cards === null || !(name in cards)) {
      return;
    }
    if (isPopup(name)) {
      setCard(null);
      const view = drawing.current?.drawn?.view;
      setPopup({ name, cards, frame: view ? frameNumber(view, placed) : 0 });
      return;
    }
    setCard({ placed, name: name as CardName, cards });
    // The noticeboard's card shows what is pinned: none of it is new any more.
    if (placed.name === "noticeboard" && stateNow.current) {
      seePins(stateNow.current.pins);
    }
  }

  function clicked(event: MouseEvent<HTMLCanvasElement>) {
    // The end of a drag or a pinch is not a click on what is under it.
    if (dragged.current) {
      dragged.current = false;
      return;
    }
    const placed = hit(event);
    // Something marked, clicked: its "?" goes, the rest stay.
    if (placed && hinting) {
      hintFound(placed);
    }
    if (placed?.card) {
      void showCard(placed, placed.card);
    } else if (placed?.place) {
      // A building: its room, whether the resident is there or not.
      setCard(null);
      setChosen(placed.place);
    } else {
      setCard(null);
    }
  }

  // From a room, the town; from the town, the room the resident is in.
  function toggleView() {
    if (!state || !town || chosen === null) {
      return;
    }
    if (chosen !== "town") {
      setChosen("town");
    } else if (viewOf(town.map, state) !== "town") {
      setChosen(viewOf(town.map, state));
    }
  }

  // The button shows while there is a room to go to or come out of: the one shown,
  // or the one it is in.
  const room = town && chosen !== null ? roomOf(town.map, chosen) : null;
  const inRoom =
    town && state?.inside ? (town.map.rooms[state.inside] ?? null) : null;
  // A room the resident is not in, shown: on a phone, the way back to it shows.
  const away = room !== null && chosen !== state?.inside;
  // The frame shows once there is a town to draw in it (its art, its map, and where
  // the resident is): until then, it would be a small empty square.
  const drawable = town !== null && chosen !== null;
  // The name shown beside what the mouse is over, but not beside its card.
  const name =
    hovered && words && card?.placed !== hovered
      ? nameOf(words.names, hovered)
      : undefined;
  return (
    <div className={drawable ? "frame" : "frame waiting"} ref={frameRef}>
      <canvas
        id="town"
        width={32}
        height={32}
        ref={canvasRef}
        onClick={clicked}
        onPointerDown={pressed}
        onPointerUp={released}
        onPointerCancel={released}
        onPointerMove={(event) => {
          dragging(event);
          const placed = hit(event);
          event.currentTarget.style.cursor = placed ? "pointer" : "";
          // Its name, for a mouse alone: a touch has nothing to hover with.
          setHovered(event.pointerType === "mouse" ? placed : null);
          const box = frameRef.current?.getBoundingClientRect();
          if (box) {
            pointer.current = {
              left: event.clientX - box.left,
              top: event.clientY - box.top,
            };
            placeByPointer(nameRef.current, frameRef.current, pointer.current);
          }
        }}
        onPointerLeave={() => setHovered(null)}
      >
        {words?.canvas}
      </canvas>
      <button
        type="button"
        className="hint-toggle"
        id="hint-toggle"
        hidden={!words || !drawable}
        aria-pressed={hinting}
        aria-label={words?.hints.show}
        title={words?.hints.show}
        onClick={toggleHints}
      >
        ?
      </button>
      <button
        type="button"
        className="view-toggle"
        id="view-toggle"
        hidden={!words || (!room && !inRoom)}
        title={room ? words?.showTown : words?.showInside}
        onClick={toggleView}
      >
        {room ? words?.outside : words?.inside}
      </button>
      <button
        type="button"
        className="follow-toggle"
        id="follow-toggle"
        hidden={!words || !drawable || !narrow || (following && !away)}
        onClick={followAgain}
      >
        {words?.follow}
      </button>
      {name && (
        <div className="town-name" aria-hidden="true" ref={nameRef}>
          {name}
        </div>
      )}
      <div
        className="town-card"
        id="town-card"
        aria-live="polite"
        hidden={!card}
        ref={cardRef}
      >
        {card && <TownCard name={card.name} cards={card.cards} />}
      </div>
      <WritingPopup
        card={popup?.name === "writing" ? popup.cards.writing : null}
        onClose={() => setPopup(null)}
      />
      <BookshelfPopup
        card={popup?.name === "books" ? popup.cards.books : null}
        onClose={() => setPopup(null)}
      />
      <FramePopup
        card={popup?.name === "frame" ? popup.cards.frame : null}
        frame={popup?.frame ?? 0}
        onClose={() => setPopup(null)}
      />
      <StoragePopup
        card={popup?.name === "storage" ? popup.cards.storage : null}
        onClose={() => setPopup(null)}
      />
      <JukeboxPopup
        card={popup?.name === "jukebox" ? popup.cards.jukebox : null}
        onClose={() => setPopup(null)}
      />
      <CratePopup
        card={popup?.name === "crate" ? popup.cards.crate : null}
        onClose={() => setPopup(null)}
      />
    </div>
  );
}

// Whether a card opens in a popup (see POPUPS), not beside what was clicked.
function isPopup(name: string): name is PopupName {
  return (POPUPS as readonly string[]).includes(name);
}

// The cards, asked of hearth fresh, or null if it was not there (it may be
// restarting).
async function askCards(): Promise<TownCards | null> {
  try {
    const response = await fetch(CARDS_DATA.path);
    return response.ok ? ((await response.json()) as TownCards) : null;
  } catch {
    return null;
  }
}

// Put `element` beside `placed` in the frame, as the town is `drawn` on `canvas`
// now: to its right, or to its left where there is no room (see cardPlace), as a
// card is.
function placeBeside(
  element: HTMLElement | null,
  placed: Placed,
  town: Pictures,
  canvas: HTMLCanvasElement | null,
  frame: HTMLElement | null,
  drawn: Drawn | null | undefined,
) {
  const image = town.objects[placed.name];
  if (!element || !canvas || !frame || !drawn || !image) {
    return;
  }
  const tile = (town.size * drawn.scale) / drawn.ratio;
  // Where the view would start in the frame: the canvas, less where it starts on
  // the view.
  const at = cardPlace(
    placed,
    image.width / town.size,
    tile,
    {
      left: canvas.offsetLeft - drawn.offset.x / drawn.ratio,
      top: canvas.offsetTop - drawn.offset.y / drawn.ratio,
    },
    element.offsetWidth,
    frame.clientWidth,
  );
  element.style.left = `${at.left}px`;
  element.style.top = `${at.top}px`;
}

// Put `element` (the name of what the mouse is over) just below and to the right of
// the pointer, at `pointer` in `frame`'s pixels, as a tooltip is, but never past the
// frame's right edge.
function placeByPointer(
  element: HTMLElement | null,
  frame: HTMLElement | null,
  pointer: { left: number; top: number },
) {
  if (!element || !frame) {
    return;
  }
  const most = frame.clientWidth - element.offsetWidth;
  const left = Math.max(0, Math.min(pointer.left + BY_POINTER.left, most));
  element.style.left = `${left}px`;
  element.style.top = `${pointer.top + BY_POINTER.top}px`;
}

// How far apart the first two fingers down are, in the page's pixels (none with
// fewer).
function apart(touches: Map<number, Point>): number {
  const [one, two] = [...touches.values()];
  return one && two ? Math.hypot(two.x - one.x, two.y - one.y) : 0;
}

// Whether the screen is phone-sized (see camera's NARROW), kept up to date as the
// window changes; never, where the browser cannot say.
function useNarrow(): boolean {
  return useSyncExternalStore(watchNarrow, () =>
    Boolean(window.matchMedia?.(NARROW).matches),
  );
}

function watchNarrow(changed: () => void): () => void {
  const query = window.matchMedia?.(NARROW);
  query?.addEventListener("change", changed);
  return () => query?.removeEventListener("change", changed);
}
