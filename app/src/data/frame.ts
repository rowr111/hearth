// What every page has around it (see hearth's api.frame), and where hearth says
// it.

// Where hearth says what every page has around it.
export const FRAME_DATA = "/api/frame";

export type MenuLink = { path: string; label: string };
export type LanguageChoice = { code: string; label: string; name: string };

// The speaker's words, for the pages that show it (see town/Speaker): its name; its
// title on, off, or on but waiting to be heard; and the name of its volume.
export type SpeakerWords = {
  label: string;
  on: string;
  off: string;
  waiting: string;
  volume: string;
};

// What every page has around it, and the version of what hearth serves. On a
// phone-sized screen the menu folds behind a button, named `menuLabel`.
export type Frame = {
  version: string;
  lang: string;
  title: string;
  name: string;
  subtitle: string;
  menu: MenuLink[];
  menuLabel: string;
  languages: { label: string; choices: LanguageChoice[] };
  speaker: SpeakerWords;
};
