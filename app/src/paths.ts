// The pages the app shows itself: every one of hearth's. Any other address (the
// language picker's, say) is hearth's own, and a link to it loads as a page.
export const TOWN = "/";
export const DETAILS = "/details";
export const WHO_IT_IS = "/self";
export const DAYS = "/days";
export const MEMORIES = "/memories";
export const NOTE = "/note";
export const FRIENDS = "/friends";
export const LETTERS = "/letters";
export const ABOUT = "/about";
export const APP_PAGES: ReadonlySet<string> = new Set([
  TOWN,
  DETAILS,
  WHO_IT_IS,
  DAYS,
  MEMORIES,
  NOTE,
  FRIENDS,
  LETTERS,
  ABOUT,
]);
