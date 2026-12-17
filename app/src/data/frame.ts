// What every page has around it (see hearth's api.frame), and where hearth says
// it.

// Where hearth says what every page has around it.
export const FRAME_DATA = "/api/frame";

// A page in the menu: shown only while the menu is folded behind its button on a
// phone-sized screen, if `phone`; and only for someone logged in, if `loggedIn`.
export type MenuLink = {
  path: string;
  label: string;
  phone?: boolean;
  loggedIn?: boolean;
};
export type LanguageChoice = { code: string; label: string; name: string };

// The speaker's words, for the pages that show it (see sound/Speaker): its name; its
// title on, off, or on but waiting to be heard; and the name of its volume.
export type SpeakerWords = {
  label: string;
  on: string;
  off: string;
  waiting: string;
  volume: string;
};

// The words of the page shown when a page fails to draw (see frame/PageError).
export type ErrorWords = {
  title: string;
  failed: string;
  retry: string;
  home: string;
};

// What every page has around it, and the version of what hearth serves. On a
// phone-sized screen the menu folds behind a button, named `menuLabel`. `owner` is
// whether the viewer is the owner, who is shown why a page failed.
export type Frame = {
  version: string;
  lang: string;
  title: string;
  name: string;
  subtitle: string;
  owner: boolean;
  menu: MenuLink[];
  menuLabel: string;
  error: ErrorWords;
  languages: { label: string; choices: LanguageChoice[] };
  speaker: SpeakerWords;
};
