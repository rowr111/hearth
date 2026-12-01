// What every page has around it (see hearth's api.frame), and where hearth says
// it.

// Where hearth says what every page has around it.
export const FRAME_DATA = "/api/frame";

export type MenuLink = { path: string; label: string };
export type LanguageChoice = { code: string; label: string; name: string };

// What every page has around it, and the version of what hearth serves.
export type Frame = {
  version: string;
  lang: string;
  title: string;
  name: string;
  subtitle: string;
  menu: MenuLink[];
  languages: { label: string; choices: LanguageChoice[] };
};
