// Every address of hearth's the app asks for or sends a form to, as hearth's
// site/routes.py has them (a test keeps the two the same), and the few served
// elsewhere: the town's art and map, and at the front door, pairing a device and
// an answer queued for hearth.

import type { PageData } from "./asking";

// Each page's data, with what of the page's own address it passes on: today's
// thoughts open, a month of earlier letters open, the search, or the question
// whether to take a letter down or revoke an invite. The pin a note answers is the
// form's alone, never passed on.
export const TOWN_DATA: PageData = { path: "/api/town", passes: [] };
export const DETAILS_DATA: PageData = { path: "/api/details", passes: [] };
export const WHO_IT_IS_DATA: PageData = { path: "/api/self", passes: [] };
export const DAYS_DATA: PageData = { path: "/api/days", passes: ["thoughts"] };
export const MEMORIES_DATA: PageData = { path: "/api/memories", passes: [] };
export const NOTE_DATA: PageData = {
  path: "/api/note",
  passes: ["hide", "month"],
};
export const FRIENDS_DATA: PageData = {
  path: "/api/friends",
  passes: ["q", "revoke"],
};
export const LETTERS_DATA: PageData = {
  path: "/api/letters",
  passes: ["month"],
};
export const ABOUT_DATA: PageData = { path: "/api/about", passes: [] };

// What every page has around it, and who is logged in.
export const FRAME_DATA = "/api/frame";
export const ME_DATA = "/api/me";

// The town: how it is drawn and laid out, how the resident is now, and what its
// things show when clicked.
export const TOWN_ART = "/api/town/art";
export const TOWN_MAP = "/api/town/map";
export const TOWN_STATE = "/api/town/state";
export const TOWN_CARDS = "/api/town/cards";

// A piece of writing whole, by its number.
export function writingPath(number: number): string {
  return `/api/writing?work=${number}`;
}

// A tune's notes, by its number.
export function tunePath(number: number): string {
  return `/tunes/${number}.json`;
}

// The forms.
export const LEAVE_NOTE = "/api/note";
export const ANSWER_CRAFT = "/api/craft";
export const HIDE_LETTER = "/api/hide";
export const REVOKE_INVITE = "/api/revoke";
export const LEAVE_GIFT = "/api/gift";
export const INVITE = "/api/invite";
export const NEW_LINK = "/api/link";
export const PAIR = "/api/pair";

// The front door's address for hearth's answer to a request it queued.
export const ANSWER = "/api/answer";
