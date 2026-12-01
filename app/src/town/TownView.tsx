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
// sound), whatever the view.
//
// Some things are clickable (the mailbox, the noticeboard, the den's shelf and desk;
// see map.toml): the pointer becomes a hand over them, and a click shows a card
// beside one with what is in it, asked of hearth fresh. A click elsewhere, Escape,
// or a change of view closes it. The noticeboard shows as many slips as there are
// things pinned on it, up to three, and while something pinned is new to this
// browser (not yet seen on the board's card, which it remembers), a "!" bobs over
// the board.

import {
  type MouseEvent,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useAsked, useLoaded } from "../data/asking";
import type { TownCards, TownWords } from "../data/town";
import { type CardName, TownCard } from "./Cards";
import { BUBBLE_MS, TownDrawing } from "./draw";
import { townPictures } from "./pictures";
import { newPins, seePins } from "./pins";
import { cardPlace, clickableAt, roomOf, viewOf, withAsked } from "./scene";
import { door } from "./sound";
import type { Art, Placed, TownMap, TownState } from "./types";

// How often to ask hearth how the resident is, in milliseconds; and, after a failed
// first load of the art and map (hearth restarting), how long to wait to try again.
export const STATE_EVERY_MS = 1000;
const RETRY_MS = 2000;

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

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const drawing = useRef<TownDrawing | null>(null);
  // What the drawing draws from, for each frame: how the resident is, the view, and
  // until when the thought bubble shows (on the frames' clock); and, to tell what
  // changed, the state before and when the latest choice was made (real time).
  const stateNow = useRef<TownState | null>(null);
  const viewNow = useRef<string | null>(null);
  const bubbleUntil = useRef(0);
  const before = useRef<TownState | null>(null);
  const lastThought = useRef<number | null>(null);
  stateNow.current = state ?? null;
  viewNow.current = chosen;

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
        });
      }
    }
    next = requestAnimationFrame(drawAt);
    return () => {
      cancelAnimationFrame(next);
      drawing.current = null;
    };
  }, [town]);

  // A change of view closes the card.
  // biome-ignore lint/correctness/useExhaustiveDependencies: on each change of view
  useEffect(() => {
    setCard(null);
  }, [chosen]);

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
    const element = cardRef.current;
    const canvas = canvasRef.current;
    const frame = frameRef.current;
    const drawn = drawing.current?.drawn;
    const image = card && town?.objects[card.placed.name];
    if (!card || !town || !element || !canvas || !frame || !drawn || !image) {
      return;
    }
    const tile = (town.size * drawn.scale) / drawn.ratio;
    const at = cardPlace(
      card.placed,
      image.width / town.size,
      tile,
      { left: canvas.offsetLeft, top: canvas.offsetTop },
      element.offsetWidth,
      frame.clientWidth,
    );
    element.style.left = `${at.left}px`;
    element.style.top = `${at.top}px`;
  }, [card, town]);

  // The clickable thing under the pointer, if any.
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
      offsetX,
      offsetY,
    );
  }

  // Ask hearth for the cards, fresh, and show the one a clicked thing shows.
  async function showCard(placed: Placed, name: string) {
    let cards: TownCards;
    try {
      const response = await fetch("/api/town/cards");
      if (!response.ok) {
        return;
      }
      cards = (await response.json()) as TownCards;
    } catch {
      return; // hearth may be restarting: nothing to show
    }
    if (!(name in cards)) {
      return;
    }
    setCard({ placed, name: name as CardName, cards });
    // The noticeboard's card shows what is pinned: none of it is new any more.
    if (placed.name === "noticeboard" && stateNow.current) {
      seePins(stateNow.current.pins);
    }
  }

  function clicked(event: MouseEvent<HTMLCanvasElement>) {
    const placed = hit(event);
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
  // The frame shows once there is a town to draw in it (its art, its map, and where
  // the resident is): until then, it would be a small empty square.
  const drawable = town !== null && chosen !== null;
  return (
    <div className={drawable ? "frame" : "frame waiting"} ref={frameRef}>
      <canvas
        id="town"
        width={32}
        height={32}
        ref={canvasRef}
        onClick={clicked}
        onMouseMove={(event) => {
          event.currentTarget.style.cursor = hit(event) ? "pointer" : "";
        }}
      >
        {words?.canvas}
      </canvas>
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
      <div
        className="town-card"
        id="town-card"
        aria-live="polite"
        hidden={!card}
        ref={cardRef}
      >
        {card && <TownCard name={card.name} cards={card.cards} />}
      </div>
    </div>
  );
}
