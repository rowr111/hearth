// The pages the app shows itself. hearth serves the rest as before: the menu links
// to them as to any other page.
export const TOWN = "/";
export const DETAILS = "/details";
export const WHO_IT_IS = "/self";
export const DAYS = "/days";
export const MEMORIES = "/memories";
export const NOTE = "/note";
export const APP_PAGES: ReadonlySet<string> = new Set([
  TOWN,
  DETAILS,
  WHO_IT_IS,
  DAYS,
  MEMORIES,
  NOTE,
]);
