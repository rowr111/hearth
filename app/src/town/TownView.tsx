// The town on a canvas, as hearth says the resident is (asked every second while
// the tab shows). The view follows it into a room and out; a building clicked shows
// its room, a thing its card, and a list of buttons does the same by keyboard. On a
// phone a camera follows the resident, dragged and pinched.

import {
  type MouseEvent,
  type RefObject,
  useEffect,
  useEffectEvent,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { TOWN_ART, TOWN_CARDS, TOWN_MAP, TOWN_STATE } from "../asking/api";
import { useAsked, useLoaded } from "../asking/asking";
import { askOnce } from "../asking/fetching";
import { useDismiss } from "../browser/dismiss";
import { LESS_MOTION, useMedia } from "../browser/media";
import type { TownCards, TownWords } from "../data/town";
import { door, playable, putOn } from "../sound/town";
import { askTune } from "../sound/tunes";
import { NARROW } from "./canvas/camera";
import { BUBBLE_MS, type DrawnView, TownDrawing } from "./canvas/draw";
import { type Pictures, townPictures } from "./canvas/pictures";
import {
  cardPlace,
  clickableAt,
  clickables,
  frameNumber,
  middleOf,
  nameOf,
  roomIn,
  roomOf,
  viewOf,
  withAsked,
} from "./canvas/scene";
import type { Art, Placed, TownMap, TownState } from "./canvas/types";
import { type CardName, TownCard } from "./cards/Cards";
import { isPopup, type OpenPopup, TownPopup } from "./cards/Popups";
import { useGestures } from "./gestures";
import { useHints } from "./hints";
import { newPins, seePins } from "./pins";

// How often to ask how the resident is, and to retry a failed first load, in ms.
export const STATE_EVERY_MS = 1000;
const RETRY_MS = 2000;
// Where a thing's name shows from the pointer, in pixels.
const BY_POINTER = { left: 14, top: 20 };

// An open card, and the button in the list of things it was chosen by, if any.
type Card = {
  placed: Placed;
  name: CardName;
  cards: TownCards;
  from: HTMLElement | null;
};

export function TownView({ words }: { words?: TownWords }) {
  const art = useLoaded<Art>(TOWN_ART, RETRY_MS);
  const map = useLoaded<TownMap>(TOWN_MAP, RETRY_MS);
  const told = useAsked<TownState>(TOWN_STATE, STATE_EVERY_MS);
  const town = useMemo(
    () => (art && map ? townPictures(art, map) : null),
    [art, map],
  );
  // The state as hearth tells it, with the weather and hour the address asks for.
  const state = useMemo(
    () => told && withAsked(told, new URLSearchParams(window.location.search)),
    [told],
  );
  // The view shown: "town" or a place's room; null until hearth first answers.
  const [chosen, setChosen] = useState<string | null>(null);
  const [card, setCard] = useState<Card | null>(null);
  const [popup, setPopup] = useState<OpenPopup | null>(null);
  const { hinting, found, hintFound, toggleHints } = useHints(town);
  // Whether the hint marks hold still, as prefers-reduced-motion asks.
  const still = useMedia(LESS_MOTION);
  // The clickable thing the mouse is over, if any.
  const [hovered, setHovered] = useState<Placed | null>(null);
  // Whether the camera is on (on a phone), and whether it follows the resident.
  const narrow = useMedia(NARROW);
  const [following, setFollowing] = useState(true);

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLDivElement>(null);
  const nameRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  // Where the mouse last was over the frame, for the name by it.
  const pointer = useRef({ left: 0, top: 0 });
  const drawing = useRef<TownDrawing | null>(null);
  // Until when the thought bubble shows; and, to tell what changed, the state
  // before and when the latest choice was made.
  const bubbleUntil = useRef(0);
  const before = useRef<TownState | null>(null);
  const lastThought = useRef<number | null>(null);
  // The sitting whose tune was last asked for (its tune and when it sat down).
  const sitting = useRef<string | null>(null);
  // Whether the town is on the page, for a tune whose notes come after it is left.
  const onPage = useRef(false);
  // Set while the tab is hidden, until the next state: a move made meanwhile is
  // long over, so no door plays for it.
  const missed = useRef(false);
  // Clicks on things with cards, counted, so only the latest one's card opens, and
  // none once the visitor has moved on (see closeCard).
  const clicks = useRef(0);
  // The town's fit the open card was placed for (see fitOf).
  const cardFit = useRef("");

  // The card closed, and one still being asked for never opened.
  function closeCard() {
    clicks.current += 1;
    setCard(null);
  }

  // Dragged or pinched: `following` goes by the camera, which a drag (not a pinch)
  // stops following, and the card closes.
  function dragged() {
    setFollowing(drawing.current?.camera.following ?? true);
    closeCard();
  }
  const gestures = useGestures(() => drawing.current?.camera, narrow, dragged);

  useEffect(() => {
    onPage.current = true;
    function hidden() {
      if (document.hidden) {
        missed.current = true;
      }
    }
    document.addEventListener("visibilitychange", hidden);
    return () => {
      onPage.current = false;
      document.removeEventListener("visibilitychange", hidden);
    };
  }, []);

  // A new state: the view and the door go in or out with it, and a new choice
  // shows the thought bubble.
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
    // Going in or out, not what was so when the page first looked or the tab was
    // shown again, opens the door.
    if (moved && !missed.current) {
      door();
    }
    if (!document.hidden) {
      missed.current = false;
    }
    // A choice made just now, not before the page was looked at, shows the bubble.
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

  // The tune it put on at the jukebox, played once each sitting; asked again if
  // hearth was not there.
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
    void askTune(jukebox.tune).then((tune) => {
      if (tune === null) {
        if (sitting.current === now) {
          sitting.current = null;
        }
        return;
      }
      if (onPage.current && sitting.current === now) {
        putOn(jukebox.tune);
      }
    });
  }, [state]);

  // The open card beside its thing, as the town is fitted in `drawn`.
  const placeCard = useEffectEvent((drawn: DrawnView) => {
    if (card && town) {
      cardFit.current = fitOf(drawn);
      placeBeside(
        cardRef.current,
        card.placed,
        town,
        canvasRef.current,
        frameRef.current,
        drawn,
      );
    }
  });

  // One frame of the town at `time`, as the latest render has it; an open card
  // moves with its thing when the town is fitted anew (a resized window).
  const drawFrame = useEffectEvent((drawer: TownDrawing, time: number) => {
    if (state && chosen !== null) {
      drawer.draw(time, {
        state,
        view: chosen,
        news: newPins(state.pins),
        bubbleUntil: bubbleUntil.current,
        hints: hinting,
        clicked: found,
        still,
      });
    }
    const drawn = drawer.drawn;
    if (card && drawn && fitOf(drawn) !== cardFit.current) {
      placeCard(drawn);
    }
  });

  // The town drawn a frame at a time, the next asked for first, so one that goes
  // wrong never stops it.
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
      drawFrame(drawer, time);
    }
    next = requestAnimationFrame(drawAt);
    return () => {
      cancelAnimationFrame(next);
      drawer.stop();
      drawing.current = null;
    };
  }, [town]);

  // A change of view closes the card, forgets what the mouse was over, and has the
  // camera follow the resident again.
  // biome-ignore lint/correctness/useExhaustiveDependencies: on each change of view
  useEffect(() => {
    closeCard();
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

  // A click anywhere but the town, the card and the list of things, or Escape,
  // closes the card.
  useDismiss(card !== null, [canvasRef, cardRef, listRef], closeCard);

  // The card beside the thing clicked, as soon as it shows.
  useLayoutEffect(() => {
    const drawn = drawing.current?.drawn;
    if (card && town && drawn) {
      placeCard(drawn);
    }
  }, [card, town]);

  // The name of the thing the mouse is over, by the pointer, as soon as it shows.
  useLayoutEffect(() => {
    if (hovered) {
      placeByPointer(nameRef.current, frameRef.current, pointer.current);
    }
  }, [hovered]);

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
      offsetX + drawn.offset.x / drawn.ratio,
      offsetY + drawn.offset.y / drawn.ratio,
    );
  }

  // Back to the resident, following it again.
  function followAgain() {
    if (away && state && town) {
      setChosen(viewOf(town.map, state));
    }
    drawing.current?.camera.follow();
    setFollowing(true);
  }

  // Ask hearth for the cards, fresh, and show the one a thing shows, unless the
  // visitor has clicked again or moved on meanwhile.
  async function showCard(
    placed: Placed,
    name: keyof TownCards,
    from: HTMLElement | null,
  ) {
    clicks.current += 1;
    const click = clicks.current;
    // A gallery frame's number, in the view clicked.
    const view = drawing.current?.drawn?.view;
    const frame = view ? frameNumber(view, placed) : 0;
    const cards = await askOnce<TownCards>(TOWN_CARDS);
    if (cards === null || click !== clicks.current) {
      return;
    }
    if (isPopup(name)) {
      setCard(null);
      setPopup({ name, cards, frame });
      return;
    }
    setCard({ placed, name, cards, from });
    // The noticeboard's card shows its pins: none of them is new any more.
    if (name === "board") {
      seePins(cards.board.items.map((pin) => pin.id));
    }
  }

  // A thing clicked, or chosen by its button in the list (`from`): its "?" goes, a
  // thing shows its card and a building its room; nothing chosen closes the card.
  // On a phone the camera turns to a thing chosen in the list.
  function choose(placed: Placed | null, from: HTMLElement | null = null) {
    if (placed && hinting) {
      hintFound(placed);
    }
    if (placed?.card) {
      const middle = town && middleOf(town, placed);
      if (from && narrow && middle) {
        drawing.current?.camera.lookAt(middle);
        setFollowing(false);
      }
      void showCard(placed, placed.card, from);
    } else if (placed?.place) {
      closeCard();
      setChosen(placed.place);
    } else {
      closeCard();
    }
  }

  function clicked(event: MouseEvent<HTMLCanvasElement>) {
    // The end of a drag or a pinch is not a click on what is under it.
    if (!gestures.wasDrag()) {
      choose(hit(event));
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

  // The button shows while there is a room to go to or come out of.
  const room = town && chosen !== null ? roomOf(town.map, chosen) : null;
  const inRoom = town && state ? roomIn(town.map, state) : null;
  // A room the resident is not in, shown: on a phone, the way back to it shows.
  const away = room !== null && chosen !== state?.inside;
  // The frame shows once there is a town to draw, not as an empty square before.
  const drawable = town !== null && chosen !== null;
  const view = town && chosen !== null ? (room ?? town.map) : null;
  // The name shown beside what the mouse is over, but not beside its card.
  const name =
    hovered && words && view && card?.placed !== hovered
      ? nameOf(words.names, view, hovered)
      : undefined;
  // The things to choose in the view shown, top to bottom, by name.
  const things =
    town && view && words
      ? clickables(town, view)
          .map(({ placed }) => placed)
          .sort((a, b) => a.y - b.y || a.x - b.x)
          .flatMap((placed) => {
            const said = nameOf(words.names, view, placed);
            return said ? [{ placed, name: said }] : [];
          })
      : [];
  return (
    <div className={drawable ? "frame" : "frame waiting"} ref={frameRef}>
      <canvas
        id="town"
        width={32}
        height={32}
        ref={canvasRef}
        onClick={clicked}
        onPointerDown={gestures.pressed}
        onPointerUp={gestures.released}
        onPointerCancel={gestures.released}
        onPointerMove={(event) => {
          gestures.dragging(event);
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
      {words && view && (
        <TownThings
          label={(room && chosen && words.names.places[chosen]) || words.canvas}
          things={things}
          choose={choose}
          ref={listRef}
        />
      )}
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
      <div className="town-card" id="town-card" hidden={!card} ref={cardRef}>
        {card && <OpenCard card={card} box={cardRef} />}
      </div>
      {popup && <TownPopup popup={popup} onClose={() => setPopup(null)} />}
    </div>
  );
}

// The things to choose in the view shown, as buttons for a keyboard or a screen
// reader, unseen until one has the focus. A button gone with the focus (its view
// changed) leaves the focus on the first of the new view's.
function TownThings({
  label,
  things,
  choose,
  ref,
}: {
  label: string;
  things: { placed: Placed; name: string }[];
  choose: (placed: Placed, from: HTMLElement) => void;
  ref: RefObject<HTMLUListElement | null>;
}) {
  const lost = useRef(false);
  useLayoutEffect(() => {
    if (lost.current) {
      lost.current = false;
      ref.current?.querySelector("button")?.focus();
    }
  });
  return (
    <ul className="town-things visually-hidden" aria-label={label} ref={ref}>
      {things.map(({ placed, name }) => (
        <Thing
          key={`${placed.name} ${placed.x} ${placed.y}`}
          name={name}
          lost={lost}
          chosen={(from) => choose(placed, from)}
        />
      ))}
    </ul>
  );
}

// One thing's button; gone while it has the focus, it sets `lost`.
function Thing({
  name,
  lost,
  chosen,
}: {
  name: string;
  lost: RefObject<boolean>;
  chosen: (from: HTMLElement) => void;
}) {
  const button = useRef<HTMLButtonElement>(null);
  useLayoutEffect(() => {
    const shown = button.current;
    return () => {
      if (shown !== null && shown === document.activeElement) {
        lost.current = true;
      }
    };
  }, [lost]);
  return (
    <li>
      <button
        type="button"
        ref={button}
        onClick={(event) => chosen(event.currentTarget)}
      >
        {name}
      </button>
    </li>
  );
}

// An open card. Chosen in the list of things, it takes the focus, and gives it back
// to that thing's button as it closes with the focus in it (Escape, say).
function OpenCard({
  card,
  box,
}: {
  card: Card;
  box: RefObject<HTMLDivElement | null>;
}) {
  useLayoutEffect(() => {
    const shown = box.current;
    const from = card.from;
    const heading = shown?.querySelector("h3");
    if (!shown || !from || !heading) {
      return;
    }
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    return () => {
      if (shown.contains(document.activeElement) && from.isConnected) {
        from.focus();
      }
    };
  }, [card, box]);
  return <TownCard name={card.name} cards={card.cards} />;
}

// Put `element` beside `placed`, as a card is: to its right, or else its left.
function placeBeside(
  element: HTMLElement | null,
  placed: Placed,
  town: Pictures,
  canvas: HTMLCanvasElement | null,
  frame: HTMLElement | null,
  drawn: DrawnView | null | undefined,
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

// What a card's place depends on as the town is fitted: its scale, the screen's
// ratio, and where the canvas starts on the view.
function fitOf(drawn: DrawnView): string {
  return `${drawn.scale} ${drawn.ratio} ${drawn.offset.x} ${drawn.offset.y}`;
}

// Put `element` (a thing's name) just below and right of the pointer, never past
// the frame's right edge.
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
